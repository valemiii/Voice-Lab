export type AiServiceStatus =
  | { state: 'starting'; message: string }
  | { state: 'available'; message: string }
  | { state: 'unavailable'; message: string };

export interface VoiceLabApi {
  getAppVersion: () => Promise<string>;
  getAiServiceStatus: () => Promise<AiServiceStatus>;
  onAiServiceStatus: (callback: (status: AiServiceStatus) => void) => () => void;
}
