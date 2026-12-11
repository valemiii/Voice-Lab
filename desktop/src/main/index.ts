import { app, BrowserWindow, dialog, ipcMain, protocol, shell } from 'electron';
import { spawn, type ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync } from 'node:fs';
import {
  basename,
  delimiter,
  dirname,
  isAbsolute,
  join,
  parse,
  relative,
  resolve,
} from 'node:path';
import type {
  AiServiceStatus,
  ApiResult,
  ComputeInfo,
  Conversion,
  ConversionCapabilities,
  ConversionPreset,
  Dataset,
  DatasetFile,
  Experiment,
  ExportResult,
  ImportOutcome,
  Job,
  Project,
  StorageSettings,
  SystemComponent,
  Training,
  TrainingPlan,
  TtsSynthesis,
  TtsVoices,
  VoiceModel,
} from '../shared/voice-lab-api';
import { fileResponse } from './media-file';
import { readDataDirConfig, validateDataDir, writeDataDirConfig } from './data-dir';
import {
  callService,
  EXPORT_TIMEOUT_MS,
  guardIpc,
  isAudioPath,
  requireId,
  requireSeconds,
  toAbsolutePaths,
  toBackendChoice,
  toConversionInput,
  toDatasetInput,
  toExportFormat,
  toExportTarget,
  toExtractInput,
  toModelExportInput,
  toTrainingInput,
  trainingPlanQuery,
  toPrepareInput,
  toPresetInput,
  toProjectInput,
  toConversionRepeatInput,
  toTtsInput,
  type ServiceConnection,
} from './service-api';

const MEDIA_SCHEME = 'voicelab-media';
// Debe registrarse antes de que la app esté lista. stream permite al <audio> pedir rangos.
protocol.registerSchemesAsPrivileged([
  { scheme: MEDIA_SCHEME, privileges: { standard: true, secure: true, stream: true } },
]);

const SERVICE_HOST = '127.0.0.1';
const SERVICE_PORT = Number(process.env.VOICELAB_AI_PORT ?? 47831);
const STARTUP_TIMEOUT_MS = 20_000;
const HEALTH_POLL_MS = 300;
let serviceProcess: ChildProcess | undefined;
let serviceStatus: AiServiceStatus = { state: 'starting', message: 'Iniciando servicio local…' };
let shutdownStarted = false;
let startupTask: Promise<void> | undefined;
let serviceConnection: ServiceConnection | undefined;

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

function defaultDataDir(): string {
  // Fuera del código: %APPDATA%/VoiceLab/storage instalada; ./storage-dev en desarrollo.
  return app.isPackaged
    ? join(app.getPath('appData'), 'VoiceLab', 'storage')
    : resolve(app.getAppPath(), '..', 'storage-dev');
}

/** Carpetas del programa donde nunca deben guardarse datos de la usuaria. */
function programRoots(): string[] {
  if (app.isPackaged) return [process.resourcesPath, dirname(app.getPath('exe'))];
  const projectDir = resolve(app.getAppPath(), '..');
  return [app.getAppPath(), join(projectDir, 'ai-service'), join(projectDir, 'engines')];
}

function userDataDir(): string {
  if (process.env.VOICELAB_DATA_DIR) return process.env.VOICELAB_DATA_DIR;
  return readDataDirConfig(app.getPath('userData')).dataDir ?? defaultDataDir();
}

async function storageSettings(): Promise<StorageSettings> {
  const dataDir = userDataDir();
  const info = await callService<{ temp_bytes: number; free_bytes: number; low_space: boolean }>(
    serviceConnection,
    'GET',
    '/v1/storage',
  );
  return {
    dataDir,
    isDefault: resolve(dataDir) === resolve(defaultDataDir()),
    locked: Boolean(process.env.VOICELAB_DATA_DIR),
    tempBytes: info.ok ? info.data.temp_bytes : null,
    freeBytes: info.ok ? info.data.free_bytes : null,
    lowSpace: info.ok && info.data.low_space,
  };
}

async function applyDataDir(dataDir: string | undefined): Promise<ApiResult<StorageSettings>> {
  if (process.env.VOICELAB_DATA_DIR) {
    return { ok: false, status: 409, message: 'La carpeta está fijada por VOICELAB_DATA_DIR.' };
  }
  if (dataDir !== undefined) {
    const problem = validateDataDir(dataDir, programRoots());
    if (problem) return { ok: false, status: 400, message: problem };
  }
  // Los datos existentes no se mueven: solo cambia dónde trabaja Voice Lab.
  writeDataDirConfig(app.getPath('userData'), dataDir === undefined ? {} : { dataDir });
  await restartAiService();
  return { ok: true, data: await storageSettings() };
}

async function importPaths(datasetId: string, paths: string[]): Promise<ImportOutcome[]> {
  const outcomes: ImportOutcome[] = [];
  // Uno por uno: el servicio analiza y copia cada archivo; así un fallo no detiene el resto.
  for (const path of paths) {
    const name = basename(path);
    const result: ImportOutcome['result'] = isAudioPath(path)
      ? await callService<DatasetFile>(
          serviceConnection,
          'POST',
          `/v1/datasets/${datasetId}/files`,
          { path },
        )
      : { ok: false, status: 415, message: 'Formato no admitido. Usa WAV, MP3, FLAC o M4A.' };
    outcomes.push({ name, result });
  }
  return outcomes;
}

function isInsideDir(child: string, parent: string): boolean {
  const rel = relative(resolve(parent), resolve(child));
  return rel !== '' && !rel.startsWith('..') && !isAbsolute(rel);
}

/** Ruta del archivo que pide una URL voicelab-media, preguntando al servicio (que valida ids). */
function mediaLocation(url: URL): string | null {
  const parts = url.pathname.split('/').filter(Boolean).map(decodeURIComponent);
  if (url.hostname === 'dataset-file' && parts.length === 2) {
    return `/v1/datasets/${requireId(parts[0])}/files/${requireId(parts[1])}/location`;
  }
  if (url.hostname === 'conversion' && parts.length === 2) {
    if (parts[1] !== 'input' && parts[1] !== 'output') return null;
    return `/v1/conversions/${requireId(parts[0])}/files/${parts[1]}`;
  }
  if (url.hostname === 'tts' && parts.length === 1) {
    return `/v1/tts/${requireId(parts[0])}/file`;
  }
  if (url.hostname === 'tts' && parts.length === 2 && parts[1] === 'base') {
    return `/v1/tts/${requireId(parts[0])}/file?which=base`;
  }
  return null;
}

/**
 * voicelab-media://dataset-file/<datasetId>/<fileId> -> copia interna de una grabación.
 * voicelab-media://conversion/<id>/input|output -> copia de entrada o resultado de una conversión.
 * voicelab-media://tts/<id> -> audio generado por texto a voz (/base: voz base antes de convertir).
 */
async function serveMedia(request: Request): Promise<Response> {
  try {
    const servicePath = mediaLocation(new URL(request.url));
    if (!servicePath) return new Response(null, { status: 404 });
    const location = await callService<{ path: string }>(serviceConnection, 'GET', servicePath);
    if (!location.ok) return new Response(null, { status: location.status });
    // Defensa extra: solo se sirven archivos dentro de la carpeta de datos actual.
    if (!isInsideDir(location.data.path, userDataDir())) return new Response(null, { status: 403 });
    // Respuesta propia con Range/206: con net.fetch a file:// la barra no podía saltar.
    return await fileResponse(location.data.path, request.headers.get('Range'));
  } catch {
    return new Response(null, { status: 400 });
  }
}

function wait(milliseconds: number): Promise<void> {
  return new Promise((resolveWait) => setTimeout(resolveWait, milliseconds));
}

async function serviceAcceptsToken(baseUrl: string, token: string): Promise<boolean> {
  try {
    const response = await fetch(`${baseUrl}/diagnostics`, {
      headers: { 'X-VoiceLab-Token': token },
      signal: AbortSignal.timeout(800),
    });
    return response.ok;
  } catch {
    return false;
  }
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
        VOICELAB_DATA_DIR: userDataDir(),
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
    serviceConnection = undefined;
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
        // En Windows el python.exe del venv es un lanzador que crea otro proceso, así que
        // el PID de /health no coincide con child.pid. Solo nuestro hijo conoce el token.
        if (
          typeof health === 'object' &&
          health !== null &&
          'service' in health &&
          health.service === 'voice-lab-ai' &&
          (await serviceAcceptsToken(baseUrl, token))
        ) {
          serviceConnection = { baseUrl, token };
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

async function restartAiService(): Promise<void> {
  await startupTask;
  const child = serviceProcess;
  // Se suelta el hijo antes de pararlo para que su salida no se anuncie como una caída.
  serviceProcess = undefined;
  serviceConnection = undefined;
  if (child && child.exitCode === null) {
    child.kill();
    await Promise.race([
      new Promise<void>((resolveExit) => child.once('exit', () => resolveExit())),
      wait(3_000),
    ]);
    if (child.exitCode === null) child.kill('SIGKILL');
  }
  startupTask = undefined;
  await startAiService();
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
  serviceConnection = undefined;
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

ipcMain.handle('settings:get-storage', () => storageSettings());
ipcMain.handle(
  'settings:choose-data-dir',
  async (event): Promise<ApiResult<StorageSettings> | null> => {
    const window = BrowserWindow.fromWebContents(event.sender);
    const options: Electron.OpenDialogOptions = {
      title: 'Carpeta de datos de Voice Lab',
      defaultPath: userDataDir(),
      properties: ['openDirectory', 'createDirectory'],
    };
    const choice = window
      ? await dialog.showOpenDialog(window, options)
      : await dialog.showOpenDialog(options);
    const [selected] = choice.filePaths;
    if (choice.canceled || !selected) return null;
    return applyDataDir(selected);
  },
);
ipcMain.handle('settings:reset-data-dir', () => applyDataDir(undefined));
ipcMain.handle('storage:cleanup-temp', () =>
  guardIpc(() =>
    callService<{ removed: number }>(serviceConnection, 'POST', '/v1/storage/temp/cleanup'),
  ),
);

ipcMain.handle('system:status', () =>
  guardIpc(() =>
    callService<{ components: SystemComponent[] }>(serviceConnection, 'GET', '/v1/system'),
  ),
);
ipcMain.handle('presets:list', () =>
  guardIpc(() => callService<ConversionPreset[]>(serviceConnection, 'GET', '/v1/presets')),
);
ipcMain.handle('presets:save', (_event, input: unknown) =>
  guardIpc(() =>
    callService<ConversionPreset>(serviceConnection, 'POST', '/v1/presets', toPresetInput(input)),
  ),
);
ipcMain.handle('presets:delete', (_event, id: unknown) =>
  guardIpc(() => callService<null>(serviceConnection, 'DELETE', `/v1/presets/${requireId(id)}`)),
);

ipcMain.handle('jobs:list', () =>
  guardIpc(() => callService<Job[]>(serviceConnection, 'GET', '/v1/jobs')),
);
ipcMain.handle('jobs:get', (_event, id: unknown) =>
  guardIpc(() => callService<Job>(serviceConnection, 'GET', `/v1/jobs/${requireId(id)}`)),
);
ipcMain.handle('jobs:cancel', (_event, id: unknown) =>
  guardIpc(() => callService<Job>(serviceConnection, 'POST', `/v1/jobs/${requireId(id)}/cancel`)),
);
ipcMain.handle('jobs:start-test', (_event, seconds: unknown) =>
  guardIpc(() =>
    callService<Job>(serviceConnection, 'POST', '/v1/jobs/sleep', {
      seconds: requireSeconds(seconds),
    }),
  ),
);

ipcMain.handle('projects:list', () =>
  guardIpc(() => callService<Project[]>(serviceConnection, 'GET', '/v1/projects')),
);
ipcMain.handle('projects:get', (_event, id: unknown) =>
  guardIpc(() => callService<Project>(serviceConnection, 'GET', `/v1/projects/${requireId(id)}`)),
);
ipcMain.handle('projects:create', (_event, input: unknown) =>
  guardIpc(() =>
    callService<Project>(serviceConnection, 'POST', '/v1/projects', toProjectInput(input)),
  ),
);
ipcMain.handle('projects:delete', (_event, id: unknown) =>
  guardIpc(() => callService<null>(serviceConnection, 'DELETE', `/v1/projects/${requireId(id)}`)),
);
ipcMain.handle('datasets:list', (_event, projectId: unknown) =>
  guardIpc(() => {
    const query = projectId === undefined ? '' : `?project_id=${requireId(projectId)}`;
    return callService<Dataset[]>(serviceConnection, 'GET', `/v1/datasets${query}`);
  }),
);
ipcMain.handle('datasets:get', (_event, id: unknown) =>
  guardIpc(() => callService<Dataset>(serviceConnection, 'GET', `/v1/datasets/${requireId(id)}`)),
);
ipcMain.handle('datasets:create', (_event, input: unknown) =>
  guardIpc(() =>
    callService<Dataset>(serviceConnection, 'POST', '/v1/datasets', toDatasetInput(input)),
  ),
);
ipcMain.handle('datasets:files', (_event, datasetId: unknown) =>
  guardIpc(() =>
    callService<DatasetFile[]>(
      serviceConnection,
      'GET',
      `/v1/datasets/${requireId(datasetId)}/files`,
    ),
  ),
);
ipcMain.handle('datasets:choose-and-import', async (event, datasetId: unknown) => {
  const id = requireId(datasetId);
  const window = BrowserWindow.fromWebContents(event.sender);
  const options: Electron.OpenDialogOptions = {
    title: 'Elegir grabaciones',
    properties: ['openFile', 'multiSelections'],
    filters: [{ name: 'Audio', extensions: ['wav', 'mp3', 'flac', 'm4a'] }],
  };
  const choice = window
    ? await dialog.showOpenDialog(window, options)
    : await dialog.showOpenDialog(options);
  if (choice.canceled || choice.filePaths.length === 0) return null;
  return importPaths(id, choice.filePaths);
});
ipcMain.handle('datasets:import-dropped', (_event, datasetId: unknown, paths: unknown) =>
  importPaths(requireId(datasetId), toAbsolutePaths(paths)),
);
ipcMain.handle('datasets:remove-file', (_event, datasetId: unknown, fileId: unknown) =>
  guardIpc(() =>
    callService<null>(
      serviceConnection,
      'DELETE',
      `/v1/datasets/${requireId(datasetId)}/files/${requireId(fileId)}`,
    ),
  ),
);
ipcMain.handle('datasets:prepare', (_event, datasetId: unknown, input: unknown) =>
  guardIpc(() =>
    callService<Experiment>(
      serviceConnection,
      'POST',
      `/v1/datasets/${requireId(datasetId)}/experiments`,
      toPrepareInput(input),
    ),
  ),
);
ipcMain.handle('datasets:experiments', (_event, datasetId: unknown) =>
  guardIpc(() =>
    callService<Experiment[]>(
      serviceConnection,
      'GET',
      `/v1/datasets/${requireId(datasetId)}/experiments`,
    ),
  ),
);
ipcMain.handle('experiments:extract', (_event, experimentId: unknown, input: unknown) =>
  guardIpc(() =>
    callService<Experiment>(
      serviceConnection,
      'POST',
      `/v1/experiments/${requireId(experimentId)}/extract`,
      toExtractInput(input),
    ),
  ),
);
ipcMain.handle(
  'experiments:training-plan',
  (_event, experimentId: unknown, totalEpoch: unknown, saveEveryEpoch: unknown) =>
    guardIpc(() =>
      callService<TrainingPlan>(
        serviceConnection,
        'GET',
        `/v1/experiments/${requireId(experimentId)}/training-plan?${trainingPlanQuery(totalEpoch, saveEveryEpoch)}`,
      ),
    ),
);
ipcMain.handle('experiments:train', (_event, experimentId: unknown, input: unknown) =>
  guardIpc(() =>
    callService<Training>(
      serviceConnection,
      'POST',
      `/v1/experiments/${requireId(experimentId)}/trainings`,
      toTrainingInput(input),
    ),
  ),
);
ipcMain.handle('experiments:trainings', (_event, experimentId: unknown) =>
  guardIpc(() =>
    callService<Training[]>(
      serviceConnection,
      'GET',
      `/v1/experiments/${requireId(experimentId)}/trainings`,
    ),
  ),
);
ipcMain.handle('trainings:export-model', (_event, trainingId: unknown, input: unknown) =>
  guardIpc(() =>
    callService<VoiceModel>(
      serviceConnection,
      'POST',
      `/v1/trainings/${requireId(trainingId)}/export`,
      toModelExportInput(input),
    ),
  ),
);
ipcMain.handle('models:list', () =>
  guardIpc(() => callService<VoiceModel[]>(serviceConnection, 'GET', '/v1/models')),
);
ipcMain.handle('models:get', (_event, id: unknown) =>
  guardIpc(() => callService<VoiceModel>(serviceConnection, 'GET', `/v1/models/${requireId(id)}`)),
);
ipcMain.handle('models:verify', (_event, id: unknown) =>
  guardIpc(() =>
    callService<VoiceModel>(serviceConnection, 'POST', `/v1/models/${requireId(id)}/verify`),
  ),
);
ipcMain.handle('models:delete', (_event, id: unknown) =>
  guardIpc(() => callService<null>(serviceConnection, 'DELETE', `/v1/models/${requireId(id)}`)),
);
ipcMain.handle('compute:info', () =>
  guardIpc(() => callService<ComputeInfo>(serviceConnection, 'GET', '/v1/compute')),
);
ipcMain.handle('compute:choose', (_event, backend: unknown) =>
  guardIpc(() =>
    callService<ComputeInfo>(
      serviceConnection,
      'POST',
      '/v1/compute/backend',
      toBackendChoice(backend),
    ),
  ),
);
ipcMain.handle('compute:diagnostics', () =>
  guardIpc(() => callService<ComputeInfo>(serviceConnection, 'POST', '/v1/compute/diagnostics')),
);
ipcMain.handle('conversions:capabilities', () =>
  guardIpc(() =>
    callService<ConversionCapabilities>(serviceConnection, 'GET', '/v1/conversion/capabilities'),
  ),
);
ipcMain.handle('conversions:choose-audio', async (event): Promise<string | null> => {
  const window = BrowserWindow.fromWebContents(event.sender);
  const options: Electron.OpenDialogOptions = {
    title: 'Elegir el audio que quieres convertir',
    properties: ['openFile'],
    filters: [{ name: 'Audio', extensions: ['wav', 'mp3', 'flac', 'm4a'] }],
  };
  const choice = window
    ? await dialog.showOpenDialog(window, options)
    : await dialog.showOpenDialog(options);
  const [selected] = choice.filePaths;
  return choice.canceled || !selected ? null : selected;
});
ipcMain.handle('conversions:start', (_event, input: unknown) =>
  guardIpc(() =>
    callService<Conversion>(serviceConnection, 'POST', '/v1/conversions', toConversionInput(input)),
  ),
);
ipcMain.handle('conversions:repeat', (_event, id: unknown, input: unknown) =>
  guardIpc(() =>
    callService<Conversion>(
      serviceConnection,
      'POST',
      `/v1/conversions/${requireId(id)}/repeat`,
      toConversionRepeatInput(input),
    ),
  ),
);
ipcMain.handle('conversions:delete', (_event, id: unknown) =>
  guardIpc(() =>
    callService<null>(serviceConnection, 'DELETE', `/v1/conversions/${requireId(id)}`),
  ),
);
ipcMain.handle('conversions:list', () =>
  guardIpc(() => callService<Conversion[]>(serviceConnection, 'GET', '/v1/conversions')),
);
ipcMain.handle('conversions:get', (_event, id: unknown) =>
  guardIpc(() =>
    callService<Conversion>(serviceConnection, 'GET', `/v1/conversions/${requireId(id)}`),
  ),
);
/** Abre en el Explorador el archivo que indica el servicio, solo si está en la carpeta de datos. */
async function showServiceFile(servicePath: string): Promise<ApiResult<null>> {
  const location = await callService<{ path: string }>(serviceConnection, 'GET', servicePath);
  if (!location.ok) return location;
  if (!isInsideDir(location.data.path, userDataDir())) {
    return { ok: false, status: 403, message: 'El resultado está fuera de la carpeta de datos.' };
  }
  shell.showItemInFolder(location.data.path);
  return { ok: true, data: null };
}
/**
 * Paso 21: «Guardar como». La ruta sale siempre del diálogo nativo, nunca del renderer.
 * null si la usuaria cancela.
 */
async function exportServiceFile(
  event: Electron.IpcMainInvokeEvent,
  filePath: string,
  exportPath: string,
  formatValue: unknown,
): Promise<ApiResult<ExportResult> | null> {
  const format = toExportFormat(formatValue);
  const location = await callService<{ path: string }>(serviceConnection, 'GET', filePath);
  if (!location.ok) return location;
  const options: Electron.SaveDialogOptions = {
    title: 'Guardar una copia del audio',
    // Solo el nombre: Windows abre la última carpeta usada.
    defaultPath: `${parse(location.data.path).name}.${format}`,
    filters: [{ name: format.toUpperCase(), extensions: [format] }],
    properties: ['showOverwriteConfirmation'],
  };
  const window = BrowserWindow.fromWebContents(event.sender);
  const choice = window
    ? await dialog.showSaveDialog(window, options)
    : await dialog.showSaveDialog(options);
  if (choice.canceled || !choice.filePath) return null;
  return callService<ExportResult>(
    serviceConnection,
    'POST',
    exportPath,
    toExportTarget(choice.filePath, format),
    EXPORT_TIMEOUT_MS,
  );
}
ipcMain.handle('conversions:export', (event, id: unknown, format: unknown) =>
  guardIpc(() => {
    const base = `/v1/conversions/${requireId(id)}`;
    return exportServiceFile(event, `${base}/files/output`, `${base}/export`, format);
  }),
);
ipcMain.handle('tts:export', (event, id: unknown, format: unknown) =>
  guardIpc(() => {
    const base = `/v1/tts/${requireId(id)}`;
    return exportServiceFile(event, `${base}/file`, `${base}/export`, format);
  }),
);
ipcMain.handle('conversions:show-result', (_event, id: unknown) =>
  guardIpc(() => showServiceFile(`/v1/conversions/${requireId(id)}/files/output`)),
);
ipcMain.handle('tts:voices', () =>
  guardIpc(() => callService<TtsVoices>(serviceConnection, 'GET', '/v1/tts/voices')),
);
ipcMain.handle('tts:start', (_event, input: unknown) =>
  guardIpc(() =>
    callService<TtsSynthesis>(serviceConnection, 'POST', '/v1/tts', toTtsInput(input)),
  ),
);
ipcMain.handle('tts:list', () =>
  guardIpc(() => callService<TtsSynthesis[]>(serviceConnection, 'GET', '/v1/tts?limit=200')),
);
ipcMain.handle('tts:get', (_event, id: unknown) =>
  guardIpc(() => callService<TtsSynthesis>(serviceConnection, 'GET', `/v1/tts/${requireId(id)}`)),
);
ipcMain.handle('tts:delete', (_event, id: unknown) =>
  guardIpc(() => callService<null>(serviceConnection, 'DELETE', `/v1/tts/${requireId(id)}`)),
);
ipcMain.handle('tts:show-result', (_event, id: unknown) =>
  guardIpc(() => showServiceFile(`/v1/tts/${requireId(id)}/file`)),
);
ipcMain.handle('datasets:delete', (_event, id: unknown) =>
  guardIpc(() => callService<null>(serviceConnection, 'DELETE', `/v1/datasets/${requireId(id)}`)),
);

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
    protocol.handle(MEDIA_SCHEME, serveMedia);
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
