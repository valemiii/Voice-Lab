import { contextBridge, ipcRenderer } from 'electron';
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
});

contextBridge.exposeInMainWorld('voiceLab', voiceLabApi);
