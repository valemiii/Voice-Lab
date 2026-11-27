import { app, BrowserWindow, ipcMain } from 'electron';
import { spawn, type ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync } from 'node:fs';
import { delimiter, join, resolve } from 'node:path';
import type { AiServiceStatus } from '../shared/voice-lab-api';

const SERVICE_HOST = '127.0.0.1';
const SERVICE_PORT = Number(process.env.VOICELAB_AI_PORT ?? 47831);
const STARTUP_TIMEOUT_MS = 20_000;
const HEALTH_POLL_MS = 300;
let serviceProcess: ChildProcess | undefined;
let serviceStatus: AiServiceStatus = { state: 'starting', message: 'Iniciando servicio local…' };
let shutdownStarted = false;
let startupTask: Promise<void> | undefined;

function publishServiceStatus(status: AiServiceStatus): void {
  serviceStatus = status;
  for (const window of BrowserWindow.getAllWindows()) {
    window.webContents.send('ai-service:status', status);
  }
}

function servicePaths(): { serviceDir: string; python: string } {
  const projectDir = app.isPackaged ? process.resourcesPath : resolve(app.getAppPath(), '..');
  const serviceDir = join(projectDir, 'ai-service');
  const configuredPython = process.env.VOICELAB_PYTHON;
  const virtualEnvPython = join(
    serviceDir,
    '.venv',
    process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python',
  );
  return {
    serviceDir,
    python: configuredPython || (existsSync(virtualEnvPython) ? virtualEnvPython : ''),
  };
}

function wait(milliseconds: number): Promise<void> {
  return new Promise((resolveWait) => setTimeout(resolveWait, milliseconds));
}

async function startAiService(): Promise<void> {
  if (startupTask) return startupTask;
  startupTask = startAiServiceOnce();
  return startupTask;
}

async function startAiServiceOnce(): Promise<void> {
  const { serviceDir, python } = servicePaths();
  const entryPoint = join(serviceDir, 'app', 'main.py');
  if (!existsSync(entryPoint)) {
    publishServiceStatus({
      state: 'unavailable',
      message: 'No se encontró ai-service/app/main.py.',
    });
    return;
  }
  if (!python) {
    publishServiceStatus({
      state: 'unavailable',
      message:
        'Falta el entorno Python de Voice Lab. Crea ai-service/.venv o configura VOICELAB_PYTHON.',
    });
    return;
  }

  publishServiceStatus({ state: 'starting', message: 'Iniciando servicio local…' });
  const token = randomBytes(32).toString('hex');
  const baseUrl = `http://${SERVICE_HOST}:${SERVICE_PORT}`;
  const child = spawn(
    python,
    ['-m', 'uvicorn', 'app.main:app', '--host', SERVICE_HOST, '--port', String(SERVICE_PORT)],
    {
      cwd: serviceDir,
      env: {
        ...process.env,
        VOICELAB_HOST: SERVICE_HOST,
        VOICELAB_PORT: String(SERVICE_PORT),
        VOICELAB_SESSION_TOKEN: token,
        PYTHONPATH: [serviceDir, process.env.PYTHONPATH].filter(Boolean).join(delimiter),
      },
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    },
  );
  serviceProcess = child;

  let spawnError = '';
  child.stdout?.on('data', (chunk: Buffer) =>
    console.info('[ai-service]', chunk.toString().trimEnd()),
  );
  child.stderr?.on('data', (chunk: Buffer) =>
    console.error('[ai-service]', chunk.toString().trimEnd()),
  );
  child.once('error', (error) => {
    spawnError = error.message;
  });
  child.once('exit', (code, signal) => {
    if (serviceProcess !== child) return;
    serviceProcess = undefined;
    if (!shutdownStarted) {
      publishServiceStatus({
        state: 'unavailable',
        message: `El servicio Python terminó${code === null ? ` (${signal ?? 'sin señal'})` : ` con código ${code}`}. Revisa que ai-service/.venv tenga sus dependencias.`,
      });
    }
  });

  const deadline = Date.now() + STARTUP_TIMEOUT_MS;
  while (Date.now() < deadline && !shutdownStarted) {
    if (spawnError) {
      publishServiceStatus({
        state: 'unavailable',
        message: `No se pudo iniciar Python: ${spawnError}`,
      });
      await stopAiService();
      return;
    }
    if (child.exitCode !== null) {
      publishServiceStatus({
        state: 'unavailable',
        message:
          'Python no pudo iniciar el servicio. Comprueba las dependencias de ai-service/.venv.',
      });
      return;
    }
    try {
      const response = await fetch(`${baseUrl}/health`, { signal: AbortSignal.timeout(800) });
      if (response.ok) {
        const health: unknown = await response.json();
        if (
          typeof health === 'object' &&
          health !== null &&
          'service' in health &&
          health.service === 'voice-lab-ai' &&
          'pid' in health &&
          health.pid === child.pid
        ) {
          publishServiceStatus({ state: 'available', message: 'Servicio de IA disponible' });
          return;
        }
      }
    } catch {
      // El servicio aún puede estar cargando; se vuelve a consultar hasta el límite.
    }
    await wait(HEALTH_POLL_MS);
  }

  if (!shutdownStarted) {
    publishServiceStatus({
      state: 'unavailable',
      message: `El servicio local no respondió en ${STARTUP_TIMEOUT_MS / 1000} segundos. Revisa las dependencias de Python.`,
    });
    await stopAiService();
  }
}

async function stopAiService(): Promise<void> {
  const child = serviceProcess;
  if (!child || child.exitCode !== null) return;
  child.kill();
  await Promise.race([
    new Promise<void>((resolveExit) => child.once('exit', () => resolveExit())),
    wait(3_000),
  ]);
  if (child.exitCode === null) child.kill('SIGKILL');
  if (serviceProcess === child) serviceProcess = undefined;
}

function createWindow(): void {
  const mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 960,
    minHeight: 640,
    show: true,
    autoHideMenuBar: true,
    backgroundColor: '#f5f6fa',
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.webContents.on('will-navigate', (event, targetUrl) => {
    const rendererUrl = process.env.ELECTRON_RENDERER_URL;
    const isLocalFile = targetUrl.startsWith('file://');
    const isCurrentDevServer = rendererUrl !== undefined && targetUrl.startsWith(rendererUrl);
    if (!isLocalFile && !isCurrentDevServer) event.preventDefault();
  });

  if (process.env.ELECTRON_RENDERER_URL) {
    void mainWindow.loadURL(process.env.ELECTRON_RENDERER_URL).catch((error: unknown) => {
      console.error('No se pudo cargar la interfaz de Voice Lab:', error);
    });
  } else {
    void mainWindow.loadFile(join(__dirname, '../renderer/index.html')).catch((error: unknown) => {
      console.error('No se pudo cargar la interfaz de Voice Lab:', error);
    });
  }
}

ipcMain.handle('app:get-version', () => app.getVersion());
ipcMain.handle('ai-service:get-status', () => serviceStatus);

const hasSingleInstance = app.requestSingleInstanceLock();
if (!hasSingleInstance) {
  app.quit();
} else {
  app.on('second-instance', () => {
    const [window] = BrowserWindow.getAllWindows();
    if (window) {
      if (window.isMinimized()) window.restore();
      window.focus();
    }
  });

  app.whenReady().then(() => {
    createWindow();
    void startAiService();
    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow();
    });
  });
}

app.on('before-quit', (event) => {
  if (shutdownStarted) return;
  event.preventDefault();
  shutdownStarted = true;
  void stopAiService().finally(() => app.quit());
});
