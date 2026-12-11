import { contextBridge, ipcRenderer, webUtils } from 'electron';
import type { AiServiceStatus, VoiceLabApi } from '../shared/voice-lab-api';

const voiceLabApi: VoiceLabApi = Object.freeze({
  getAppVersion: (): Promise<string> => ipcRenderer.invoke('app:get-version'),
  getAiServiceStatus: () => ipcRenderer.invoke('ai-service:get-status'),
  onAiServiceStatus: (callback: (status: AiServiceStatus) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, status: AiServiceStatus) => {
      callback(status);
    };
    ipcRenderer.on('ai-service:status', listener);
    return () => ipcRenderer.removeListener('ai-service:status', listener);
  },
  settings: Object.freeze({
    getStorage: () => ipcRenderer.invoke('settings:get-storage'),
    chooseDataDir: () => ipcRenderer.invoke('settings:choose-data-dir'),
    resetDataDir: () => ipcRenderer.invoke('settings:reset-data-dir'),
    cleanupTemp: () => ipcRenderer.invoke('storage:cleanup-temp'),
    getSystemStatus: () => ipcRenderer.invoke('system:status'),
  }),
  presets: Object.freeze({
    list: () => ipcRenderer.invoke('presets:list'),
    save: (input) => ipcRenderer.invoke('presets:save', input),
    remove: (id) => ipcRenderer.invoke('presets:delete', id),
  }),
  jobs: Object.freeze({
    list: () => ipcRenderer.invoke('jobs:list'),
    get: (id) => ipcRenderer.invoke('jobs:get', id),
    cancel: (id) => ipcRenderer.invoke('jobs:cancel', id),
    startTest: (seconds) => ipcRenderer.invoke('jobs:start-test', seconds),
  }),
  projects: Object.freeze({
    list: () => ipcRenderer.invoke('projects:list'),
    get: (id) => ipcRenderer.invoke('projects:get', id),
    create: (input) => ipcRenderer.invoke('projects:create', input),
    remove: (id) => ipcRenderer.invoke('projects:delete', id),
  }),
  datasets: Object.freeze({
    list: (projectId) => ipcRenderer.invoke('datasets:list', projectId),
    get: (id) => ipcRenderer.invoke('datasets:get', id),
    create: (input) => ipcRenderer.invoke('datasets:create', input),
    remove: (id) => ipcRenderer.invoke('datasets:delete', id),
    files: (datasetId) => ipcRenderer.invoke('datasets:files', datasetId),
    chooseAndImport: (datasetId) => ipcRenderer.invoke('datasets:choose-and-import', datasetId),
    importDropped: (datasetId, files) => {
      // Solo un File real del arrastre tiene ruta; un File creado en la página devuelve ''.
      const paths = Array.from(files, (file) => webUtils.getPathForFile(file)).filter(Boolean);
      return ipcRenderer.invoke('datasets:import-dropped', datasetId, paths);
    },
    removeFile: (datasetId, fileId) =>
      ipcRenderer.invoke('datasets:remove-file', datasetId, fileId),
    fileUrl: (datasetId, fileId) =>
      `voicelab-media://dataset-file/${encodeURIComponent(datasetId)}/${encodeURIComponent(fileId)}`,
    prepare: (datasetId, input) => ipcRenderer.invoke('datasets:prepare', datasetId, input),
    experiments: (datasetId) => ipcRenderer.invoke('datasets:experiments', datasetId),
  }),
  experiments: Object.freeze({
    extract: (experimentId, input) =>
      ipcRenderer.invoke('experiments:extract', experimentId, input),
    trainingPlan: (experimentId, totalEpoch, saveEveryEpoch) =>
      ipcRenderer.invoke('experiments:training-plan', experimentId, totalEpoch, saveEveryEpoch),
    train: (experimentId, input) => ipcRenderer.invoke('experiments:train', experimentId, input),
    trainings: (experimentId) => ipcRenderer.invoke('experiments:trainings', experimentId),
  }),
  trainings: Object.freeze({
    exportModel: (trainingId, input) =>
      ipcRenderer.invoke('trainings:export-model', trainingId, input),
  }),
  models: Object.freeze({
    list: () => ipcRenderer.invoke('models:list'),
    get: (id) => ipcRenderer.invoke('models:get', id),
    verify: (id) => ipcRenderer.invoke('models:verify', id),
    remove: (id) => ipcRenderer.invoke('models:delete', id),
  }),
  compute: Object.freeze({
    info: () => ipcRenderer.invoke('compute:info'),
    choose: (backend) => ipcRenderer.invoke('compute:choose', backend),
    runDiagnostics: () => ipcRenderer.invoke('compute:diagnostics'),
  }),
  conversions: Object.freeze({
    capabilities: () => ipcRenderer.invoke('conversions:capabilities'),
    chooseAudio: () => ipcRenderer.invoke('conversions:choose-audio'),
    // Solo un File real del arrastre tiene ruta; un File creado en la página devuelve ''.
    droppedPath: (file) => webUtils.getPathForFile(file),
    start: (input) => ipcRenderer.invoke('conversions:start', input),
    repeat: (id, input) => ipcRenderer.invoke('conversions:repeat', id, input),
    remove: (id) => ipcRenderer.invoke('conversions:delete', id),
    list: () => ipcRenderer.invoke('conversions:list'),
    get: (id) => ipcRenderer.invoke('conversions:get', id),
    fileUrl: (id, which) =>
      `voicelab-media://conversion/${encodeURIComponent(id)}/${which === 'output' ? 'output' : 'input'}`,
    showResult: (id) => ipcRenderer.invoke('conversions:show-result', id),
    exportResult: (id, format) => ipcRenderer.invoke('conversions:export', id, format),
  }),
  tts: Object.freeze({
    voices: () => ipcRenderer.invoke('tts:voices'),
    start: (input) => ipcRenderer.invoke('tts:start', input),
    list: () => ipcRenderer.invoke('tts:list'),
    get: (id) => ipcRenderer.invoke('tts:get', id),
    fileUrl: (id, which = 'output') =>
      `voicelab-media://tts/${encodeURIComponent(id)}${which === 'base' ? '/base' : ''}`,
    showResult: (id) => ipcRenderer.invoke('tts:show-result', id),
    exportResult: (id, format) => ipcRenderer.invoke('tts:export', id, format),
    remove: (id) => ipcRenderer.invoke('tts:delete', id),
  }),
} satisfies VoiceLabApi);

contextBridge.exposeInMainWorld('voiceLab', voiceLabApi);
