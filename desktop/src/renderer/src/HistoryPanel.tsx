import { useCallback, useEffect, useMemo, useState } from 'react';
import type {
  Conversion,
  ConversionParams,
  Job,
  TtsSynthesis,
  VoiceModel,
} from '../../shared/voice-lab-api';
import { AudioPlayer, type PlayerSource } from './AudioPlayer';
import { Button, Card, EmptyState, ErrorState } from './components';
import { DEFAULT_PARAMS, PitchField } from './ConversionPanel';
import { isFinalJob, JobStatus } from './JobStatus';

type Kind = 'conversion' | 'tts';

interface Entry {
  kind: Kind;
  id: string;
  date: Date;
  modelName: string | null;
  title: string;
  job: Job;
  pitch: number | null;
  sources: PlayerSource[];
  failedNote: string | null;
  conversion?: Conversion;
  tts?: TtsSynthesis;
}

const KIND_LABEL: Record<Kind, string> = { conversion: 'Conversión', tts: 'Texto a voz' };

/** SQLite devuelve las fechas en UTC sin zona: se marcan como UTC para mostrarlas en hora local. */
export function parseServiceDate(value: string): Date {
  return new Date(/(Z|[+-]\d\d:\d\d)$/.test(value) ? value : `${value}Z`);
}

/** Fecha local en formato AAAA-MM-DD (el de los campos de fecha). */
function localDay(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function fromConversion(item: Conversion): Entry {
  const api = window.voiceLab.conversions;
  return {
    kind: 'conversion',
    id: item.id,
    date: parseServiceDate(item.created_at),
    modelName: item.model_name,
    title: item.original_name ?? 'Audio',
    job: item.job,
    pitch: item.parameters.pitch,
    sources:
      item.job.status === 'succeeded' && item.output_path
        ? [
            { label: 'Original', url: api.fileUrl(item.id, 'input') },
            { label: 'Resultado', url: api.fileUrl(item.id, 'output') },
          ]
        : [],
    failedNote: null,
    conversion: item,
  };
}

function fromTts(item: TtsSynthesis): Entry {
  const api = window.voiceLab.tts;
  const converted = Boolean(item.result?.base);
  const ok = item.job.status === 'succeeded' && item.output_path;
  return {
    kind: 'tts',
    id: item.id,
    date: parseServiceDate(item.created_at),
    modelName: item.model_name,
    title: `«${item.text.length > 80 ? `${item.text.slice(0, 80)}…` : item.text}»`,
    job: item.job,
    pitch: item.parameters.conversion?.pitch ?? null,
    sources: !ok
      ? []
      : converted
        ? [
            { label: 'Voz base', url: api.fileUrl(item.id, 'base') },
            { label: 'Tu voz', url: api.fileUrl(item.id) },
          ]
        : [{ label: 'Voz base', url: api.fileUrl(item.id) }],
    failedNote:
      item.failed_stage === 'tts'
        ? 'Falló la voz base (Piper).'
        : item.failed_stage === 'conversion'
          ? 'Falló la conversión con tu modelo: no se guardó ningún audio.'
          : null,
    tts: item,
  };
}

function RepeatForm({
  entry,
  models,
  onDone,
}: {
  entry: Entry;
  models: VoiceModel[];
  onDone: (message: string) => void;
}) {
  const current = models.find((model) => model.name === entry.modelName);
  const needsModel = entry.kind === 'conversion';
  const [modelId, setModelId] = useState(current?.id ?? (needsModel ? (models[0]?.id ?? '') : ''));
  const [pitch, setPitch] = useState(entry.pitch ?? 0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function repeat() {
    setBusy(true);
    setError('');
    let result;
    if (entry.conversion) {
      const params: ConversionParams = { ...entry.conversion.parameters, pitch };
      result = await window.voiceLab.conversions.repeat(entry.id, { ...params, model_id: modelId });
    } else if (entry.tts) {
      const previous = entry.tts;
      result = await window.voiceLab.tts.start({
        text: previous.text,
        voice_id: previous.voice_id,
        speaker: previous.parameters.speaker,
        length_scale: previous.parameters.length_scale,
        sentence_silence: previous.parameters.sentence_silence,
        model_id: modelId || null,
        conversion: modelId
          ? { ...(previous.parameters.conversion ?? DEFAULT_PARAMS), pitch }
          : null,
      });
    }
    setBusy(false);
    if (result && !result.ok) setError(result.message);
    else onDone('Se añadió al historial un trabajo nuevo con estos ajustes.');
  }

  return (
    <div className="prepare-controls">
      <label>
        Modelo{' '}
        <select
          className="text-input"
          aria-label="Modelo para repetir"
          value={modelId}
          disabled={busy}
          onChange={(event) => setModelId(event.target.value)}
        >
          {models.map((model) => (
            <option key={model.id} value={model.id}>
              {model.name}
            </option>
          ))}
          {!needsModel && <option value="">Ninguno: solo la voz base</option>}
        </select>
      </label>
      <PitchField
        value={pitch}
        min={-24}
        max={24}
        disabled={busy || !modelId}
        onChange={setPitch}
      />
      <Button
        variant="primary"
        disabled={busy || (needsModel && !modelId)}
        onClick={() => void repeat()}
      >
        {busy ? 'Iniciando…' : 'Repetir'}
      </Button>
      {error && <ErrorState message={error} />}
    </div>
  );
}

function HistoryItem({
  entry,
  models,
  onChanged,
  onError,
}: {
  entry: Entry;
  models: VoiceModel[];
  onChanged: (message?: string) => void;
  onError: (message: string) => void;
}) {
  const [repeating, setRepeating] = useState(false);
  const running = !isFinalJob(entry.job);

  async function showFolder() {
    const result =
      entry.kind === 'conversion'
        ? await window.voiceLab.conversions.showResult(entry.id)
        : await window.voiceLab.tts.showResult(entry.id);
    if (!result.ok) onError(result.message);
  }

  async function remove() {
    if (
      !window.confirm(
        '¿Borrar este registro del historial? Se borran sus audios dentro de Voice Lab; el modelo y tus archivos originales no se tocan.',
      )
    ) {
      return;
    }
    const result =
      entry.kind === 'conversion'
        ? await window.voiceLab.conversions.remove(entry.id)
        : await window.voiceLab.tts.remove(entry.id);
    if (result.ok) onChanged('Registro borrado.');
    else onError(result.message);
  }

  return (
    <li className="convert-item">
      <div className="model-header">
        <strong>{entry.title}</strong>
        <span className="history-meta">
          <span className="history-tag">{KIND_LABEL[entry.kind]}</span>
          {entry.date.toLocaleString('es')}
        </span>
      </div>
      <p className="prepare-hint">
        {entry.modelName ? `Modelo «${entry.modelName}»` : 'Sin modelo (solo voz base)'}
        {entry.pitch !== null && entry.modelName
          ? ` · tono ${entry.pitch > 0 ? '+' : ''}${entry.pitch}`
          : ''}
      </p>
      {running && (
        <JobStatus
          key={entry.job.id}
          jobId={entry.job.id}
          initialJob={entry.job}
          onFinished={() => onChanged()}
        />
      )}
      {entry.job.status === 'failed' && (
        <ErrorState
          message={
            entry.failedNote ?? entry.job.error_message ?? 'El trabajo no terminó correctamente.'
          }
        />
      )}
      {entry.job.status === 'cancelled' && <p className="prepare-hint">Cancelado.</p>}
      {entry.sources.length > 0 && <AudioPlayer title={entry.title} sources={entry.sources} />}
      <div className="prepare-controls">
        {entry.sources.length > 0 && (
          <Button onClick={() => void showFolder()}>Abrir carpeta</Button>
        )}
        <Button disabled={running} onClick={() => setRepeating((value) => !value)}>
          {repeating ? 'Cerrar' : 'Repetir con otros ajustes'}
        </Button>
        <Button variant="quiet" disabled={running} onClick={() => void remove()}>
          Borrar
        </Button>
      </div>
      {repeating && (
        <RepeatForm
          entry={entry}
          models={models}
          onDone={(message) => {
            setRepeating(false);
            onChanged(message);
          }}
        />
      )}
    </li>
  );
}

/** Paso 20: historial de conversiones y textos a voz, con filtros, repetir, abrir y borrar. */
export function HistoryPanel() {
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [models, setModels] = useState<VoiceModel[]>([]);
  const [kind, setKind] = useState<'all' | Kind>('all');
  const [model, setModel] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const refresh = useCallback(async () => {
    const [conversions, syntheses] = await Promise.all([
      window.voiceLab.conversions.list(),
      window.voiceLab.tts.list(),
    ]);
    if (!conversions.ok || !syntheses.ok) {
      setError(conversions.ok ? (syntheses.ok ? '' : syntheses.message) : conversions.message);
      setEntries((current) => current ?? []);
      return;
    }
    const all = [...conversions.data.map(fromConversion), ...syntheses.data.map(fromTts)];
    all.sort((a, b) => b.date.getTime() - a.date.getTime());
    setEntries(all);
  }, []);

  useEffect(() => {
    void refresh();
    void (async () => {
      const result = await window.voiceLab.models.list();
      if (result.ok) setModels(result.data.filter((item) => item.status === 'ready'));
    })();
  }, [refresh]);

  const modelNames = useMemo(
    () =>
      Array.from(
        new Set((entries ?? []).map((entry) => entry.modelName ?? '').filter(Boolean)),
      ).sort(),
    [entries],
  );
  const visible = (entries ?? []).filter((entry) => {
    const day = localDay(entry.date);
    return (
      (kind === 'all' || entry.kind === kind) &&
      (model === '' ||
        (model === '__none__' ? entry.modelName === null : entry.modelName === model)) &&
      (from === '' || day >= from) &&
      (to === '' || day <= to)
    );
  });

  return (
    <div className="models-list">
      <Card className="prepare-card">
        <h2>Tus audios generados</h2>
        <div className="history-filters">
          <label>
            Tipo{' '}
            <select
              className="text-input"
              aria-label="Tipo"
              value={kind}
              onChange={(event) => setKind(event.target.value as 'all' | Kind)}
            >
              <option value="all">Todos</option>
              <option value="tts">Texto a voz</option>
              <option value="conversion">Conversión</option>
            </select>
          </label>
          <label>
            Modelo{' '}
            <select
              className="text-input"
              aria-label="Filtrar por modelo"
              value={model}
              onChange={(event) => setModel(event.target.value)}
            >
              <option value="">Todos</option>
              {modelNames.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
              <option value="__none__">Sin modelo</option>
            </select>
          </label>
          <label>
            Desde{' '}
            <input
              className="text-input"
              type="date"
              aria-label="Desde"
              value={from}
              onChange={(event) => setFrom(event.target.value)}
            />
          </label>
          <label>
            Hasta{' '}
            <input
              className="text-input"
              type="date"
              aria-label="Hasta"
              value={to}
              onChange={(event) => setTo(event.target.value)}
            />
          </label>
        </div>
        {error && <ErrorState message={error} />}
        {notice && (
          <p className="prepare-hint" role="status">
            {notice}
          </p>
        )}
      </Card>

      {entries === null ? (
        <p className="prepare-hint">Cargando historial…</p>
      ) : entries.length === 0 ? (
        <Card className="section-empty-card">
          <EmptyState
            title="Aún no hay nada en el historial"
            description="Aquí aparecerán tus conversiones de audio y tus textos a voz."
          />
        </Card>
      ) : visible.length === 0 ? (
        <p className="prepare-hint">Ningún registro coincide con los filtros.</p>
      ) : (
        <ul className="convert-list">
          {visible.map((entry) => (
            <HistoryItem
              key={`${entry.kind}-${entry.id}`}
              entry={entry}
              models={models}
              onError={setError}
              onChanged={(message) => {
                setError('');
                setNotice(message ?? '');
                void refresh();
              }}
            />
          ))}
        </ul>
      )}
    </div>
  );
}
