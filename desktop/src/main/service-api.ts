import { posix, win32 } from 'node:path';
import type {
  ApiFieldError,
  ApiResult,
  ConversionInput,
  ConversionParams,
  ConversionPresetInput,
  ConversionRepeatInput,
  DatasetInput,
  ExportFormat,
  ExtractInput,
  ModelExportInput,
  PrepareInput,
  ProjectInput,
  TrainingInput,
  TtsInput,
} from '../shared/voice-lab-api';

/** Datos de conexión con el servicio Python; solo existen en el proceso principal. */
export interface ServiceConnection {
  baseUrl: string;
  token: string;
}

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const REQUEST_TIMEOUT_MS = 10_000;
/** Exportar un audio largo a MP3 o FLAC puede tardar (FFmpeg se corta antes, a los 280 s). */
export const EXPORT_TIMEOUT_MS = 300_000;

export class InvalidIpcArgument extends Error {}

export function requireId(value: unknown): string {
  if (typeof value !== 'string' || !UUID_PATTERN.test(value)) {
    throw new InvalidIpcArgument('Identificador inválido');
  }
  return value;
}

export function requireSeconds(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0 || value > 120) {
    throw new InvalidIpcArgument('Duración inválida');
  }
  return value;
}

const AUDIO_EXTENSIONS = ['.wav', '.mp3', '.flac', '.m4a'];
const MAX_IMPORT_FILES = 500;

/** Rutas absolutas sin duplicados. La extensión se comprueba al importar para informar del motivo. */
export function toAbsolutePaths(value: unknown): string[] {
  if (!Array.isArray(value) || value.length > MAX_IMPORT_FILES) {
    throw new InvalidIpcArgument('Lista de archivos inválida');
  }
  const paths = value.filter(
    (item): item is string =>
      typeof item === 'string' && (win32.isAbsolute(item) || posix.isAbsolute(item)),
  );
  return [...new Set(paths)];
}

export function isAudioPath(path: string): boolean {
  return AUDIO_EXTENSIONS.some((ext) => path.toLowerCase().endsWith(ext));
}

function optionalString(value: unknown, field: string): string | null | undefined {
  if (value === undefined || value === null) return value;
  if (typeof value !== 'string') throw new InvalidIpcArgument(`${field} debe ser texto`);
  return value;
}

function requireObject(value: unknown): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new InvalidIpcArgument('Datos inválidos');
  }
  return value as Record<string, unknown>;
}

/** Copia solo los campos conocidos; Python hace la validación completa (longitudes, vacíos). */
export function toProjectInput(value: unknown): ProjectInput {
  const input = requireObject(value);
  return {
    name: optionalString(input.name, 'name') ?? '',
    description: optionalString(input.description, 'description') ?? null,
  };
}

export function toDatasetInput(value: unknown): DatasetInput {
  const input = requireObject(value);
  return {
    project_id: requireId(input.project_id),
    name: optionalString(input.name, 'name') ?? '',
  };
}

const PREPARE_SAMPLE_RATES = [32000, 40000, 48000] as const;

export function toPrepareInput(value: unknown): PrepareInput {
  const input = requireObject(value);
  const rate = input.sample_rate;
  if (!PREPARE_SAMPLE_RATES.includes(rate as PrepareInput['sample_rate'])) {
    throw new InvalidIpcArgument('Frecuencia de muestreo inválida');
  }
  const excluded = input.excluded_file_ids;
  if (!Array.isArray(excluded) || excluded.length > MAX_IMPORT_FILES) {
    throw new InvalidIpcArgument('Lista de exclusiones inválida');
  }
  return {
    sample_rate: rate as PrepareInput['sample_rate'],
    excluded_file_ids: excluded.map(requireId),
  };
}

const F0_METHODS = ['rmvpe', 'fcpe', 'crepe'] as const;

export function toExtractInput(value: unknown): ExtractInput {
  const input = requireObject(value);
  if (!F0_METHODS.includes(input.f0_method as ExtractInput['f0_method'])) {
    throw new InvalidIpcArgument('Método de tono inválido');
  }
  return { f0_method: input.f0_method as ExtractInput['f0_method'] };
}

function requireInteger(value: unknown, min: number, max: number, field: string): number {
  if (typeof value !== 'number' || !Number.isInteger(value) || value < min || value > max) {
    throw new InvalidIpcArgument(`${field} inválido`);
  }
  return value;
}

export function toTrainingInput(value: unknown): TrainingInput {
  const input = requireObject(value);
  if (typeof input.resume !== 'boolean') throw new InvalidIpcArgument('resume inválido');
  return {
    name: optionalString(input.name, 'name') ?? '',
    total_epoch: requireInteger(input.total_epoch, 1, 1000, 'Número de épocas'),
    batch_size: requireInteger(input.batch_size, 1, 16, 'Tamaño de lote'),
    save_every_epoch: requireInteger(input.save_every_epoch, 1, 100, 'Frecuencia de guardado'),
    resume: input.resume,
  };
}

export function toModelExportInput(value: unknown): ModelExportInput {
  const input = requireObject(value);
  return { name: optionalString(input.name, 'name') ?? '' };
}

function requireNumber(value: unknown, min: number, max: number, field: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < min || value > max) {
    throw new InvalidIpcArgument(`${field} inválido`);
  }
  return value;
}

const BACKEND_PATTERN = /^[a-z_]{1,40}$/;

export function toBackendChoice(value: unknown): { backend: string } {
  if (typeof value !== 'string' || !BACKEND_PATTERN.test(value)) {
    throw new InvalidIpcArgument('Backend inválido');
  }
  return { backend: value };
}

/** Parámetros de conversión: rangos del `core.py infer --help` de Applio 3.7.2. */
export function toConversionInput(value: unknown): ConversionInput {
  const input = requireObject(value);
  const source = input.source_path;
  if (typeof source !== 'string' || !(win32.isAbsolute(source) || posix.isAbsolute(source))) {
    throw new InvalidIpcArgument('La ruta del audio debe ser absoluta');
  }
  if (!isAudioPath(source)) {
    throw new InvalidIpcArgument('Formato no admitido. Usa WAV, MP3, FLAC o M4A.');
  }
  return {
    model_id: requireId(input.model_id),
    source_path: source,
    ...toConversionParams(input),
  };
}

/** Repetir una conversión del historial (Paso 20): modelo + parámetros, sin ruta de archivo. */
export function toConversionRepeatInput(value: unknown): ConversionRepeatInput {
  const input = requireObject(value);
  return { model_id: requireId(input.model_id), ...toConversionParams(input) };
}

/** Parámetros de conversión con los rangos del `--help` de Applio (Pasos 10 y 19). */
function toConversionParams(input: Record<string, unknown>): ConversionParams {
  if (!F0_METHODS.includes(input.f0_method as ConversionParams['f0_method'])) {
    throw new InvalidIpcArgument('Método de tono inválido');
  }
  return {
    pitch: requireInteger(input.pitch, -24, 24, 'Tono'),
    f0_method: input.f0_method as ConversionParams['f0_method'],
    index_rate: requireNumber(input.index_rate, 0, 1, 'Intensidad del índice'),
    protect: requireNumber(input.protect, 0, 0.5, 'Protección de consonantes'),
    volume_envelope: requireNumber(input.volume_envelope, 0, 1, 'Envolvente de volumen'),
  };
}

/** Perfil de ajustes (Paso 21): nombre + parámetros con los mismos rangos. */
export function toPresetInput(value: unknown): ConversionPresetInput {
  const input = requireObject(value);
  return {
    name: optionalString(input.name, 'name') ?? '',
    parameters: toConversionParams(requireObject(input.parameters)),
  };
}

const EXPORT_FORMATS = ['wav', 'mp3', 'flac'] as const;

export function toExportFormat(value: unknown): ExportFormat {
  if (!EXPORT_FORMATS.includes(value as ExportFormat)) {
    throw new InvalidIpcArgument('Formato inválido');
  }
  return value as ExportFormat;
}

/**
 * Destino con la extensión del formato elegido. El diálogo solo confirmó sustituir la ruta que
 * devolvió: si hay que añadir la extensión, ya no hay permiso para sobrescribir.
 */
export function toExportTarget(
  chosen: string,
  format: ExportFormat,
): { target_path: string; overwrite: boolean } {
  return chosen.toLowerCase().endsWith(`.${format}`)
    ? { target_path: chosen, overwrite: true }
    : { target_path: `${chosen}.${format}`, overwrite: false };
}

/** Consulta del resumen previo: solo enteros en rango (van en la URL). */
export function trainingPlanQuery(totalEpoch: unknown, saveEveryEpoch: unknown): string {
  const epochs = requireInteger(totalEpoch, 1, 1000, 'Número de épocas');
  const every = requireInteger(saveEveryEpoch, 1, 100, 'Frecuencia de guardado');
  return `total_epoch=${epochs}&save_every_epoch=${every}`;
}

function isFieldErrors(value: unknown): value is ApiFieldError[] {
  return (
    Array.isArray(value) &&
    value.every(
      (item) =>
        typeof item === 'object' &&
        item !== null &&
        typeof (item as ApiFieldError).field === 'string' &&
        typeof (item as ApiFieldError).message === 'string',
    )
  );
}

export async function callService<T>(
  connection: ServiceConnection | undefined,
  method: 'GET' | 'POST' | 'DELETE',
  path: string,
  body?: unknown,
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<ApiResult<T>> {
  if (!connection) {
    return { ok: false, status: 503, message: 'El servicio local todavía no está disponible.' };
  }
  let response: Response;
  try {
    response = await fetch(`${connection.baseUrl}${path}`, {
      method,
      headers: {
        'X-VoiceLab-Token': connection.token,
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch {
    return { ok: false, status: 503, message: 'No se pudo contactar el servicio local.' };
  }

  const payload: unknown = response.status === 204 ? null : await response.json().catch(() => null);
  if (response.ok) return { ok: true, data: payload as T };

  const detail =
    typeof payload === 'object' && payload !== null && 'detail' in payload ? payload.detail : null;
  const errors =
    typeof payload === 'object' && payload !== null && 'errors' in payload
      ? payload.errors
      : undefined;
  return {
    ok: false,
    status: response.status,
    message: typeof detail === 'string' ? detail : `Error del servicio local (${response.status})`,
    ...(isFieldErrors(errors) ? { errors } : {}),
  };
}

/** `R` admite null: los diálogos que la usuaria cancela. */
export async function guardIpc<R extends ApiResult<unknown> | null>(
  handler: () => Promise<R>,
): Promise<R | Extract<ApiResult<unknown>, { ok: false }>> {
  try {
    return await handler();
  } catch (error) {
    if (error instanceof InvalidIpcArgument) {
      return { ok: false, status: 400, message: error.message };
    }
    throw error;
  }
}

const TTS_MAX_CHARS = 5000;
const VOICE_PATTERN = /^[A-Za-z0-9_-]{1,120}$/;

/** Texto a voz (Pasos 18 y 19): mismos límites que el servicio. */
export function toTtsInput(value: unknown): TtsInput {
  const input = requireObject(value);
  if (typeof input.text !== 'string' || input.text.trim() === '') {
    throw new InvalidIpcArgument('Escribe un texto');
  }
  if (input.text.trim().length > TTS_MAX_CHARS) {
    throw new InvalidIpcArgument(`El texto supera ${TTS_MAX_CHARS} caracteres`);
  }
  if (typeof input.voice_id !== 'string' || !VOICE_PATTERN.test(input.voice_id)) {
    throw new InvalidIpcArgument('Voz inválida');
  }
  const modelId =
    input.model_id === null || input.model_id === undefined ? null : requireId(input.model_id);
  return {
    text: input.text,
    voice_id: input.voice_id,
    speaker: requireInteger(input.speaker, 0, 999, 'Hablante'),
    length_scale:
      input.length_scale === null ? null : requireNumber(input.length_scale, 0.5, 2, 'Velocidad'),
    sentence_silence: requireNumber(input.sentence_silence, 0, 2, 'Pausa entre frases'),
    model_id: modelId,
    conversion: modelId === null ? null : toConversionParams(requireObject(input.conversion)),
  };
}
