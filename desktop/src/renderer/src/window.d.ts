import type { VoiceLabApi } from '../../shared/voice-lab-api';

declare global {
  interface Window {
    voiceLab: VoiceLabApi;
  }
}

export {};
