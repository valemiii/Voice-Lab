export type AiServiceStatus =
  | { state: 'starting'; message: string }
  | { state: 'available'; message: string }
  | { state: 'unavailable'; message: string };

export interface Project {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectInput {
  name: string;
  description?: string | null;
}

export type DatasetStatus = 'draft' | 'ready';

export interface Dataset {
  id: string;
  project_id: string;
  name: string;
  status: DatasetStatus;
  total_duration_seconds: number;
  created_at: string;
}

export interface DatasetInput {
  project_id: string;
  name: string;
}

export type FileValidationStatus = 'pending' | 'accepted' | 'warning' | 'excluded';

export interface DatasetFile {
  id: string;
  dataset_id: string;
  original_name: string;
  format: string;
  duration_seconds: number | null;
  sample_rate: number | null;
  channels: number | null;
  validation_status: FileValidationStatus;
  warnings: string[];
  checksum: string;
}

/** Resultado de importar un archivo: el nombre visible y lo que respondió el servicio. */
export interface ImportOutcome {
  name: string;
  result: ApiResult<DatasetFile>;
}

export interface ApiFieldError {
  field: string;
  message: string;
}

/** Resultado de una llamada al servicio local; los errores nunca se lanzan al renderer. */
export type ApiResult<T> =
  { ok: true; data: T } | { ok: false; status: number; message: string; errors?: ApiFieldError[] };

export type JobState = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';

export interface Job {
  id: string;
  type: string;
  status: JobState;
  /** 0..100 si es medible; null si el progreso es indeterminado. */
  progress: number | null;
  current_stage: string | null;
  message: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export type PrepareSampleRate = 32000 | 40000 | 48000;

export interface PrepareInput {
  sample_rate: PrepareSampleRate;
  excluded_file_ids: string[];
}

export interface ExperimentFileSummary {
  file_id: string;
  original_name: string;
  segments: number;
  segment_seconds: number;
}

export type F0Method = 'rmvpe' | 'fcpe' | 'crepe';

export interface ExtractInput {
  f0_method: F0Method;
}

export interface Extraction {
  f0_method: string;
  embedder_model: string;
  segments: number;
  features: number;
  device: string;
  finished_at: string;
}

/** Preparación de un dataset para entrenar (Applio preprocess sobre copias). */
export interface Experiment {
  id: string;
  dataset_id: string;
  engine: string;
  engine_version: string;
  sample_rate: number;
  excluded_file_ids: string[];
  created_at: string;
  job: Job;
  /** Solo cuando la preparación terminó y existe el manifiesto. */
  totals: {
    included_files: number;
    excluded_files: number;
    segments: number;
    segment_seconds: number;
  } | null;
  files: ExperimentFileSummary[] | null;
  /** Último trabajo de extracción (Paso 14) y su resultado si terminó bien. */
  extract_job: Job | null;
  extraction: Extraction | null;
}

export interface TrainingInput {
  name: string;
  total_epoch: number;
  batch_size: number;
  save_every_epoch: number;
  /** true = continuar desde el último checkpoint guardado. */
  resume: boolean;
}

/** Resumen que la usuaria revisa y confirma antes de entrenar. */
export interface TrainingPlan {
  ready: boolean;
  reason: string | null;
  segments: number;
  segment_seconds: number;
  features: number;
  sample_rate: number;
  backend: string;
  backend_detail: string;
  ram_bytes: number | null;
  suggested_batch_size: number;
  disk_free_bytes: number;
  estimated_bytes: number;
  can_resume: boolean;
  resume_from_epoch: number | null;
}

export interface TrainingResult {
  final_epoch: number;
  final_step: number;
  start_epoch: number;
  resumed: boolean;
  device: string;
  model_file: string;
  model_size_bytes: number;
  index_file: string | null;
  started_at: string;
  finished_at: string;
}

export interface Training {
  id: string;
  name: string | null;
  experiment_id: string;
  dataset_id: string;
  configuration: {
    total_epoch: number;
    batch_size: number;
    save_every_epoch: number;
    resume: boolean;
    resume_from_epoch: number | null;
  };
  job: Job;
  /** Solo si terminó bien. */
  result: TrainingResult | null;
  /** Modelo de «Mis modelos» exportado desde este entrenamiento. */
  exported_model_id: string | null;
}

export interface ModelExportInput {
  name: string;
}

/** Metadatos que Applio lee del modelo (`core.py model-information`). */
export interface ApplioModelInfo {
  epochs: number | null;
  steps: number | null;
  sample_rate: number | null;
  vocoder: string | null;
  embedder: string | null;
  dataset_length: string | null;
  applio_hash: string | null;
}

/** Contenido de models/<id>/model.json. */
export interface ModelMetadata {
  applio: ApplioModelInfo;
  files: Record<string, { sha256: string; size_bytes: number }>;
  training: { device: string; total_epoch: number; batch_size: number };
  exported_at: string;
}

/** Modelo en «Mis modelos». processing = exportando o comprobando. */
export interface VoiceModel {
  id: string;
  name: string;
  project_id: string;
  training_run_id: string | null;
  engine: string;
  engine_version: string;
  status: 'processing' | 'ready' | 'invalid';
  problem: string | null;
  created_at: string;
  job: Job | null;
  sample_rate: number | null;
  embedder: string | null;
  metadata: ModelMetadata | null;
}

/** Parámetros de conversión que admite Applio (rangos del `core.py infer --help`). */
export interface ConversionParams {
  pitch: number;
  f0_method: F0Method;
  index_rate: number;
  protect: number;
  volume_envelope: number;
}

export interface ConversionRepeatInput extends ConversionParams {
  model_id: string;
}

export interface ConversionInput extends ConversionParams {
  model_id: string;
  /** Ruta absoluta del audio elegido o arrastrado. */
  source_path: string;
}

interface NumberRange {
  min: number;
  max: number;
  default: number;
}

export interface ConversionCapabilities {
  engine: string;
  engine_version: string;
  /** 'cpu' o 'unknown' (nunca se supone GPU sin comprobarlo). */
  device: string;
  device_detail: string;
  output_format: string;
  parameters: {
    pitch: NumberRange;
    f0_method: { choices: F0Method[]; default: F0Method };
    index_rate: NumberRange;
    protect: NumberRange;
    volume_envelope: NumberRange;
  };
}

/** Contenido de outputs/<id>/conversion.json. */
export interface ConversionResult {
  device: string;
  engine_version: string;
  output: { file: string; duration_seconds: number | null; sample_rate: number | null };
  input: { original_name: string; duration_seconds: number | null };
  engine_seconds: number | null;
  total_seconds: number;
}

export interface Conversion {
  id: string;
  model_id: string | null;
  model_name: string | null;
  original_name: string | null;
  parameters: ConversionParams;
  job: Job;
  created_at: string;
  output_path: string | null;
  duration_seconds: number | null;
  device: string | null;
  result: ConversionResult | null;
}

/** Voz base de Piper (Paso 18), del catálogo engines/piper/voices.json. */
export interface TtsVoice {
  id: string;
  label: string;
  language: string;
  license: string;
  quality: string | null;
  sample_rate: number | null;
  speakers: number;
  installed: boolean;
  problem: string | null;
}

export interface TtsVoices {
  engine: string;
  engine_version: string;
  device: string;
  voices: TtsVoice[];
}

export interface TtsInput {
  text: string;
  voice_id: string;
  speaker: number;
  /** null = el valor que trae la voz; mayor que 1 = más lento. */
  length_scale: number | null;
  sentence_silence: number;
  /** Paso 19: convertir la voz base con este modelo de «Mis modelos» (null = solo voz base). */
  model_id: string | null;
  conversion: ConversionParams | null;
}

interface TtsAudio {
  file: string;
  duration_seconds: number | null;
  sample_rate: number | null;
}

/** Contenido de outputs/tts/<id>/tts.json. */
export interface TtsResult {
  engine_version: string;
  device: string;
  voice: { id: string; label: string; language: string; license: string };
  output: TtsAudio;
  engine_seconds: number;
  total_seconds: number;
  /** Paso 19, solo si se convirtió con un modelo. */
  chunks?: number;
  base?: TtsAudio;
  conversion?: {
    device: string;
    parameters: ConversionParams & { embedder: string | null };
    model: { id: string; name: string | null };
    engine_seconds: number;
  };
}

export interface TtsSynthesis {
  id: string;
  engine: string;
  voice_id: string;
  text: string;
  parameters: Pick<TtsInput, 'speaker' | 'length_scale' | 'sentence_silence'> & {
    voice_label?: string;
    conversion?: ConversionParams;
  };
  job: Job;
  model_id: string | null;
  model_name: string | null;
  /** Qué parte falló: la voz base (Piper) o la conversión con el modelo (Applio). */
  failed_stage: 'tts' | 'conversion' | null;
  created_at: string;
  output_path: string | null;
  duration_seconds: number | null;
  result: TtsResult | null;
}

export interface GpuInfo {
  name: string;
  vendor: string;
  driver: string | null;
  reported_memory_bytes: number | null;
  pci_id: string | null;
  architecture: string | null;
}

export interface ComputeBackendStatus {
  id: string;
  label: string;
  /** failed = falló en el último diagnóstico. */
  state: 'available' | 'unsupported' | 'failed';
  detail: string;
}

export interface ComputeMeasurement {
  backend: string;
  ok: boolean;
  seconds: number | null;
  audio_seconds?: number;
  seconds_per_audio_second?: number;
  error: string | null;
}

/** Contenido de <datos>/hardware_report.json. */
export interface HardwareReport {
  created_at: string;
  measurements: ComputeMeasurement[];
  model: { id: string; name: string | null } | null;
  note: string | null;
}

export interface ComputeInfo {
  hardware: {
    os: string;
    cpu: string;
    logical_cpus: number | null;
    ram_bytes: number | null;
    gpus: GpuInfo[];
    applio_torch: string;
  };
  backends: ComputeBackendStatus[];
  selected: string;
  report: HardwareReport | null;
  diagnostics_job: Job | null;
}

export type ExportFormat = 'wav' | 'mp3' | 'flac';

/** Copia guardada fuera de Voice Lab (Paso 21). */
export interface ExportResult {
  path: string;
  size_bytes: number;
}

/** Perfil de ajustes de conversión (Paso 21). */
export interface ConversionPresetInput {
  name: string;
  parameters: ConversionParams;
}

export interface ConversionPreset extends ConversionPresetInput {
  id: string;
}

/** Componente externo: si está instalado y, si no, el motivo. */
export interface SystemComponent {
  id: string;
  label: string;
  ok: boolean;
  detail: string | null;
}

export interface StorageSettings {
  dataDir: string;
  isDefault: boolean;
  /** true si VOICELAB_DATA_DIR fija la carpeta y no se puede cambiar desde la app. */
  locked: boolean;
  /** Tamaño de temp/ en bytes; null si el servicio no está disponible. */
  tempBytes: number | null;
  /** Espacio libre en el disco de la carpeta de datos; null si el servicio no está disponible. */
  freeBytes: number | null;
  lowSpace: boolean;
}

export interface VoiceLabApi {
  getAppVersion: () => Promise<string>;
  getAiServiceStatus: () => Promise<AiServiceStatus>;
  onAiServiceStatus: (callback: (status: AiServiceStatus) => void) => () => void;
  settings: {
    getStorage: () => Promise<StorageSettings>;
    /** Abre el selector de carpetas; null si la usuaria cancela. */
    chooseDataDir: () => Promise<ApiResult<StorageSettings> | null>;
    resetDataDir: () => Promise<ApiResult<StorageSettings>>;
    cleanupTemp: () => Promise<ApiResult<{ removed: number }>>;
    getSystemStatus: () => Promise<ApiResult<{ components: SystemComponent[] }>>;
  };
  presets: {
    list: () => Promise<ApiResult<ConversionPreset[]>>;
    /** Crea el perfil o actualiza el que ya tiene ese nombre. */
    save: (input: ConversionPresetInput) => Promise<ApiResult<ConversionPreset>>;
    remove: (id: string) => Promise<ApiResult<null>>;
  };
  jobs: {
    list: () => Promise<ApiResult<Job[]>>;
    get: (id: string) => Promise<ApiResult<Job>>;
    cancel: (id: string) => Promise<ApiResult<Job>>;
    /** Trabajo de prueba que espera `seconds` con progreso real. */
    startTest: (seconds: number) => Promise<ApiResult<Job>>;
  };
  projects: {
    list: () => Promise<ApiResult<Project[]>>;
    get: (id: string) => Promise<ApiResult<Project>>;
    create: (input: ProjectInput) => Promise<ApiResult<Project>>;
    remove: (id: string) => Promise<ApiResult<null>>;
  };
  datasets: {
    list: (projectId?: string) => Promise<ApiResult<Dataset[]>>;
    get: (id: string) => Promise<ApiResult<Dataset>>;
    create: (input: DatasetInput) => Promise<ApiResult<Dataset>>;
    remove: (id: string) => Promise<ApiResult<null>>;
    files: (datasetId: string) => Promise<ApiResult<DatasetFile[]>>;
    /** Abre el selector de audios; null si la usuaria cancela. */
    chooseAndImport: (datasetId: string) => Promise<ImportOutcome[] | null>;
    /** Importa archivos soltados en la ventana (objetos File reales del arrastre). */
    importDropped: (datasetId: string, files: File[]) => Promise<ImportOutcome[]>;
    removeFile: (datasetId: string, fileId: string) => Promise<ApiResult<null>>;
    /** URL reproducible de la copia interna (protocolo voicelab-media). */
    fileUrl: (datasetId: string, fileId: string) => string;
    /** Lanza la preparación para entrenar (trabajo de la cola). */
    prepare: (datasetId: string, input: PrepareInput) => Promise<ApiResult<Experiment>>;
    experiments: (datasetId: string) => Promise<ApiResult<Experiment[]>>;
  };
  experiments: {
    /** Extrae características; si ya estaban hechas con lo mismo, no relanza el trabajo. */
    extract: (experimentId: string, input: ExtractInput) => Promise<ApiResult<Experiment>>;
    trainingPlan: (
      experimentId: string,
      totalEpoch: number,
      saveEveryEpoch: number,
    ) => Promise<ApiResult<TrainingPlan>>;
    /** Lanza el entrenamiento (la usuaria ya confirmó el resumen). */
    train: (experimentId: string, input: TrainingInput) => Promise<ApiResult<Training>>;
    trainings: (experimentId: string) => Promise<ApiResult<Training[]>>;
  };
  trainings: {
    /** Exporta el modelo de un entrenamiento terminado a «Mis modelos» (trabajo de la cola). */
    exportModel: (trainingId: string, input: ModelExportInput) => Promise<ApiResult<VoiceModel>>;
  };
  models: {
    list: () => Promise<ApiResult<VoiceModel[]>>;
    get: (id: string) => Promise<ApiResult<VoiceModel>>;
    /** Comprueba SHA-256 y que Applio lea el modelo (trabajo de la cola). */
    verify: (id: string) => Promise<ApiResult<VoiceModel>>;
    remove: (id: string) => Promise<ApiResult<null>>;
  };
  compute: {
    info: () => Promise<ApiResult<ComputeInfo>>;
    /** Elige el backend; el servicio rechaza uno no disponible o que falló. */
    choose: (backend: string) => Promise<ApiResult<ComputeInfo>>;
    /** Mide la misma conversión con cada backend disponible (trabajo de la cola). */
    runDiagnostics: () => Promise<ApiResult<ComputeInfo>>;
  };
  conversions: {
    capabilities: () => Promise<ApiResult<ConversionCapabilities>>;
    /** Abre el selector de audio; devuelve la ruta elegida o null si la usuaria cancela. */
    chooseAudio: () => Promise<string | null>;
    /** Ruta de un archivo arrastrado a la ventana ('' si no es un archivo real). */
    droppedPath: (file: File) => string;
    start: (input: ConversionInput) => Promise<ApiResult<Conversion>>;
    /** Paso 20: vuelve a convertir la copia guardada de la entrada con otro modelo o parámetros. */
    repeat: (id: string, input: ConversionRepeatInput) => Promise<ApiResult<Conversion>>;
    /** Paso 20: borra el registro y sus audios (no el modelo ni el audio original). */
    remove: (id: string) => Promise<ApiResult<null>>;
    list: () => Promise<ApiResult<Conversion[]>>;
    get: (id: string) => Promise<ApiResult<Conversion>>;
    /** URL reproducible de la copia de entrada o del resultado (protocolo voicelab-media). */
    fileUrl: (id: string, which: 'input' | 'output') => string;
    /** Abre la carpeta del resultado en el Explorador. */
    showResult: (id: string) => Promise<ApiResult<null>>;
    /** Abre «Guardar como» y guarda una copia; null si la usuaria cancela. */
    exportResult: (id: string, format: ExportFormat) => Promise<ApiResult<ExportResult> | null>;
  };
  tts: {
    voices: () => Promise<ApiResult<TtsVoices>>;
    /** Lee el texto con una voz base y, si se elige un modelo, lo convierte (trabajo de la cola). */
    start: (input: TtsInput) => Promise<ApiResult<TtsSynthesis>>;
    list: () => Promise<ApiResult<TtsSynthesis[]>>;
    get: (id: string) => Promise<ApiResult<TtsSynthesis>>;
    /** URL reproducible del resultado o de la voz base antes de convertir (voicelab-media). */
    fileUrl: (id: string, which?: 'output' | 'base') => string;
    showResult: (id: string) => Promise<ApiResult<null>>;
    exportResult: (id: string, format: ExportFormat) => Promise<ApiResult<ExportResult> | null>;
    /** Paso 20: borra el registro y sus audios (no el modelo). */
    remove: (id: string) => Promise<ApiResult<null>>;
  };
}
