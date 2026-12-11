import { useCallback, useEffect, useState, type DragEvent } from 'react';
import type {
  Conversion,
  ConversionCapabilities,
  ConversionParams,
  F0Method,
  VoiceModel,
} from '../../shared/voice-lab-api';
import { Button, Card, EmptyState, ErrorState } from './components';
import { formatServiceDateTime } from './dates';
import { ExportControls } from './ExportControls';
import { isFinalJob, JobStatus } from './JobStatus';
import { PresetControls } from './PresetControls';

const AUDIO_EXTENSIONS = ['.wav', '.mp3', '.flac', '.m4a'];
const RECENT_LIMIT = 10;

// Valores por defecto de Applio 3.7.2 (los mismos que devuelve el servicio).
export const DEFAULT_PARAMS: ConversionParams = {
  pitch: 0,
  f0_method: 'rmvpe',
  index_rate: 0.3,
  protect: 0.33,
  volume_envelope: 1,
};

const F0_LABELS: Record<F0Method, string> = {
  rmvpe: 'RMVPE (recomendado)',
  fcpe: 'FCPE (más rápido)',
  crepe: 'CREPE (más lento)',
};

export function fileName(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

function isAudio(path: string): boolean {
  return AUDIO_EXTENSIONS.some((ext) => path.toLowerCase().endsWith(ext));
}

function seconds(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : `${value.toFixed(1)} s`;
}

function deviceLabel(device: string | null | undefined): string {
  return device === 'cpu' ? 'CPU' : 'dispositivo sin confirmar';
}

function Slider({
  label,
  hint,
  value,
  min,
  max,
  step,
  disabled,
  onChange,
}: {
  label: string;
  hint: string;
  value: number;
  min: number;
  max: number;
  step: number;
  disabled: boolean;
  onChange: (value: number) => void;
}) {
  return (
    <label className="convert-field">
      <span>
        {label}: <strong>{value.toFixed(2)}</strong>
      </span>
      <input
        type="range"
        aria-label={label}
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(Number(event.target.value))}
      />
      <small>{hint}</small>
    </label>
  );
}

/** Campo de tono: deja escribir "-" o borrar sin saltar a 0; solo aplica enteros en rango. */
export function PitchField({
  value,
  min,
  max,
  disabled,
  onChange,
}: {
  value: number;
  min: number;
  max: number;
  disabled: boolean;
  onChange: (value: number) => void;
}) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);
  return (
    <label>
      Tono (semitonos){' '}
      <input
        className="text-input training-number"
        type="number"
        aria-label="Tono (semitonos)"
        min={min}
        max={max}
        step={1}
        value={draft}
        disabled={disabled}
        onChange={(event) => {
          setDraft(event.target.value);
          const parsed = Number(event.target.value);
          if (
            event.target.value.trim() !== '' &&
            Number.isInteger(parsed) &&
            parsed >= min &&
            parsed <= max
          ) {
            onChange(parsed);
          }
        }}
        onBlur={() => setDraft(String(value))}
      />
    </label>
  );
}

function ConversionItem({
  conversion,
  onFinished,
  onShowResult,
}: {
  conversion: Conversion;
  onFinished: () => void;
  onShowResult: (conversion: Conversion) => void;
}) {
  const finished = isFinalJob(conversion.job);
  const result = conversion.result;
  return (
    <li className="convert-item">
      <div className="model-header">
        <strong>
          {conversion.original_name ?? 'Audio'} → {conversion.model_name ?? 'modelo borrado'}
        </strong>
        <span className="prepare-hint">{formatServiceDateTime(conversion.created_at)}</span>
      </div>
      {!finished && (
        <JobStatus
          key={conversion.job.id}
          jobId={conversion.job.id}
          initialJob={conversion.job}
          onFinished={onFinished}
        />
      )}
      {conversion.job.status === 'failed' && (
        <ErrorState message={conversion.job.error_message ?? 'La conversión falló.'} />
      )}
      {conversion.job.status === 'cancelled' && <p className="prepare-hint">Cancelada.</p>}
      {conversion.job.status === 'succeeded' && result && (
        <>
          <p className="prepare-hint">
            Resultado de {seconds(conversion.duration_seconds)} ·{' '}
            {result.output.sample_rate ? `${result.output.sample_rate / 1000} kHz` : ''} · tardó{' '}
            {Math.round(result.total_seconds)} s en {deviceLabel(conversion.device)} · tono{' '}
            {conversion.parameters.pitch > 0 ? '+' : ''}
            {conversion.parameters.pitch}
          </p>
          <div className="convert-players">
            <label>
              Original
              <audio
                controls
                preload="none"
                aria-label={`Original: ${conversion.original_name ?? ''}`}
                src={window.voiceLab.conversions.fileUrl(conversion.id, 'input')}
              />
            </label>
            <label>
              Resultado
              <audio
                controls
                preload="none"
                aria-label={`Resultado: ${result.output.file}`}
                src={window.voiceLab.conversions.fileUrl(conversion.id, 'output')}
              />
            </label>
          </div>
          <div className="prepare-controls">
            <Button onClick={() => onShowResult(conversion)}>Abrir carpeta del resultado</Button>
            <span className="prepare-hint">{result.output.file}</span>
          </div>
          <ExportControls kind="conversion" id={conversion.id} />
        </>
      )}
    </li>
  );
}

/** Paso 11: convertir un audio con un modelo de «Mis modelos» sin usar la consola. */
export function ConversionPanel() {
  const [models, setModels] = useState<VoiceModel[] | null>(null);
  const [capabilities, setCapabilities] = useState<ConversionCapabilities | null>(null);
  const [conversions, setConversions] = useState<Conversion[]>([]);
  const [sourcePath, setSourcePath] = useState('');
  const [modelId, setModelId] = useState('');
  const [params, setParams] = useState<ConversionParams>(DEFAULT_PARAMS);
  const [dragging, setDragging] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState('');

  const refreshConversions = useCallback(async () => {
    const result = await window.voiceLab.conversions.list();
    if (result.ok) setConversions(result.data.slice(0, RECENT_LIMIT));
    else setError(result.message);
  }, []);

  useEffect(() => {
    void (async () => {
      const [modelList, caps] = await Promise.all([
        window.voiceLab.models.list(),
        window.voiceLab.conversions.capabilities(),
      ]);
      if (modelList.ok) {
        const ready = modelList.data.filter((model) => model.status === 'ready');
        setModels(ready);
        setModelId((current) => current || (ready[0]?.id ?? ''));
      } else {
        setModels([]);
        setError(modelList.message);
      }
      if (caps.ok) setCapabilities(caps.data);
      else setError(caps.message);
    })();
    void refreshConversions();
  }, [refreshConversions]);

  const running = conversions.some((conversion) => !isFinalJob(conversion.job));
  const locked = starting || running;

  function pick(path: string) {
    if (!path) return;
    if (!isAudio(path)) {
      setError('Formato no admitido. Usa WAV, MP3, FLAC o M4A.');
      return;
    }
    setError('');
    setSourcePath(path);
  }

  async function choose() {
    const path = await window.voiceLab.conversions.chooseAudio();
    if (path) pick(path);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const [file] = Array.from(event.dataTransfer.files);
    if (!file || locked) return;
    pick(window.voiceLab.conversions.droppedPath(file));
  }

  async function convert() {
    setStarting(true);
    setError('');
    const result = await window.voiceLab.conversions.start({
      ...params,
      model_id: modelId,
      source_path: sourcePath,
    });
    setStarting(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setConversions((current) => [result.data, ...current].slice(0, RECENT_LIMIT));
  }

  async function showResult(conversion: Conversion) {
    const result = await window.voiceLab.conversions.showResult(conversion.id);
    if (!result.ok) setError(result.message);
  }

  function update<K extends keyof ConversionParams>(key: K, value: ConversionParams[K]) {
    setParams((current) => ({ ...current, [key]: value }));
  }

  if (models === null) return <p className="job-status-text">Cargando…</p>;
  if (models.length === 0) {
    return (
      <Card className="section-empty-card">
        {error && <ErrorState message={error} />}
        <EmptyState
          title="Aún no hay modelos listos"
          description="Para convertir necesitas un modelo en «Mis modelos» con estado Listo. Entrena tu voz y expórtalo desde la sección Entrenamiento."
        />
      </Card>
    );
  }

  const ranges = capabilities?.parameters;
  return (
    <div className="models-list">
      <Card className="prepare-card">
        <h2>Convertir un audio con tu voz</h2>
        <p>
          Elige una grabación y uno de tus modelos. Voice Lab trabaja sobre una copia: tu archivo
          original no se toca.
          {capabilities &&
            ` Se calcula en ${deviceLabel(capabilities.device)}: un audio de un minuto puede tardar un par de minutos.`}
        </p>

        <div
          className={`drop-zone ${dragging ? 'drop-zone-active' : ''}`}
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          data-testid="convert-drop-zone"
        >
          <strong>
            {sourcePath ? `Audio elegido: ${fileName(sourcePath)}` : 'Arrastra aquí el audio'}
          </strong>
          <span>WAV, MP3, FLAC o M4A. Mejor si es una sola voz, sin música de fondo.</span>
          <Button disabled={locked} onClick={() => void choose()}>
            {sourcePath ? 'Elegir otro audio…' : 'Elegir audio…'}
          </Button>
        </div>

        <div className="prepare-controls">
          <label>
            Modelo{' '}
            <select
              className="text-input"
              aria-label="Modelo"
              value={modelId}
              disabled={locked}
              onChange={(event) => setModelId(event.target.value)}
            >
              {models.map((model) => (
                <option key={model.id} value={model.id}>
                  {model.name}
                </option>
              ))}
            </select>
          </label>
          <PitchField
            value={params.pitch}
            min={ranges?.pitch.min ?? -24}
            max={ranges?.pitch.max ?? 24}
            disabled={locked}
            onChange={(value) => update('pitch', value)}
          />
          <label>
            Método de tono{' '}
            <select
              className="text-input"
              aria-label="Método de tono"
              value={params.f0_method}
              disabled={locked}
              onChange={(event) => update('f0_method', event.target.value as F0Method)}
            >
              {(ranges?.f0_method.choices ?? (['rmvpe', 'fcpe', 'crepe'] as F0Method[])).map(
                (method) => (
                  <option key={method} value={method}>
                    {F0_LABELS[method]}
                  </option>
                ),
              )}
            </select>
          </label>
        </div>
        <p className="prepare-hint">
          Tono: +12 sube una octava, −12 la baja. Si conviertes una voz grave a una aguda (o al
          revés), prueba entre ±5 y ±12.
        </p>

        <div className="convert-sliders">
          <Slider
            label="Intensidad del índice"
            hint="Más alto: se parece más a tu voz, pero puede sonar menos natural."
            value={params.index_rate}
            min={0}
            max={1}
            step={0.05}
            disabled={locked}
            onChange={(value) => update('index_rate', value)}
          />
          <Slider
            label="Protección de consonantes"
            hint="Evita ruidos en consonantes y respiraciones. 0,5 la desactiva."
            value={params.protect}
            min={0}
            max={0.5}
            step={0.01}
            disabled={locked}
            onChange={(value) => update('protect', value)}
          />
          <Slider
            label="Envolvente de volumen"
            hint="1 mantiene el volumen del resultado; más bajo copia el del original."
            value={params.volume_envelope}
            min={0}
            max={1}
            step={0.05}
            disabled={locked}
            onChange={(value) => update('volume_envelope', value)}
          />
        </div>

        <PresetControls params={params} disabled={locked} onApply={setParams} />

        {error && <ErrorState message={error} />}
        <div className="prepare-controls">
          <Button
            variant="primary"
            disabled={locked || !sourcePath || !modelId}
            onClick={() => void convert()}
          >
            {starting ? 'Iniciando…' : 'Convertir'}
          </Button>
          <Button variant="quiet" disabled={locked} onClick={() => setParams(DEFAULT_PARAMS)}>
            Restablecer ajustes
          </Button>
          {running && <span className="prepare-hint">Hay una conversión en curso.</span>}
        </div>
      </Card>

      <Card className="prepare-card">
        <h2>Conversiones recientes</h2>
        {conversions.length === 0 ? (
          <p className="prepare-hint">Aquí aparecerán tus conversiones.</p>
        ) : (
          <ul className="convert-list">
            {conversions.map((conversion) => (
              <ConversionItem
                key={conversion.id}
                conversion={conversion}
                onFinished={() => void refreshConversions()}
                onShowResult={(item) => void showResult(item)}
              />
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
