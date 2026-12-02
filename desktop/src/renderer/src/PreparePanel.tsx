import { useCallback, useEffect, useState } from 'react';
import type {
  DatasetFile,
  Experiment,
  F0Method,
  PrepareSampleRate,
} from '../../shared/voice-lab-api';
import { Button, Card, ErrorState } from './components';
import { JobStatus, isFinalJob } from './JobStatus';
import { formatDuration } from './ProjectsPanel';

const SAMPLE_RATES: { value: PrepareSampleRate; label: string }[] = [
  { value: 40000, label: '40 kHz (recomendado)' },
  { value: 32000, label: '32 kHz (más rápido)' },
  { value: 48000, label: '48 kHz (más calidad, más lento)' },
];

function ExperimentResult({ experiment }: { experiment: Experiment }) {
  if (!experiment.totals || !experiment.files) return null;
  const { totals } = experiment;
  return (
    <div className="prepare-result">
      <p>
        <strong>{totals.segments} segmentos</strong> listos (
        {formatDuration(totals.segment_seconds)} de voz) a {experiment.sample_rate / 1000} kHz, de{' '}
        {totals.included_files} grabaciones
        {totals.excluded_files > 0 ? ` (${totals.excluded_files} excluidas)` : ''}.
      </p>
      <ul>
        {experiment.files.map((file) => (
          <li key={file.file_id}>
            {file.original_name}: {file.segments} segmentos
            {file.segments === 0 && ' — demasiado corta o silenciosa, no aporta nada'}
          </li>
        ))}
      </ul>
    </div>
  );
}

const F0_METHODS: { value: F0Method; label: string }[] = [
  { value: 'rmvpe', label: 'RMVPE (recomendado)' },
  { value: 'fcpe', label: 'FCPE (más rápido)' },
  { value: 'crepe', label: 'CREPE (más lento)' },
];

/** Paso 14: extraer tono y rasgos de voz de los segmentos preparados. */
function ExtractSection({
  experiment,
  onChanged,
}: {
  experiment: Experiment;
  onChanged: () => void;
}) {
  const [method, setMethod] = useState<F0Method>('rmvpe');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const running = experiment.extract_job !== null && !isFinalJob(experiment.extract_job);
  const { extraction } = experiment;

  async function start() {
    setBusy(true);
    setError('');
    setNotice('');
    const result = await window.voiceLab.experiments.extract(experiment.id, { f0_method: method });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    if (result.data.extract_job?.id === experiment.extract_job?.id) {
      setNotice('Ya estaba hecho con estos segmentos y este método; no hace falta repetirlo.');
    }
    onChanged();
  }

  return (
    <div className="prepare-latest">
      <h3>Extraer características</h3>
      <p className="prepare-hint">
        Applio analiza el tono y los rasgos de tu voz en cada segmento. En CPU puede tardar varios
        minutos.
      </p>
      <div className="prepare-controls">
        <label>
          Método de tono{' '}
          <select
            className="text-input"
            aria-label="Método de tono"
            value={method}
            disabled={running || busy}
            onChange={(event) => setMethod(event.target.value as F0Method)}
          >
            {F0_METHODS.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
        <Button variant="primary" disabled={running || busy} onClick={() => void start()}>
          {busy ? 'Iniciando…' : 'Extraer características'}
        </Button>
      </div>
      {notice && <p className="prepare-hint">{notice}</p>}
      {error && <ErrorState message={error} />}
      {experiment.extract_job && (
        <JobStatus
          key={experiment.extract_job.id}
          jobId={experiment.extract_job.id}
          initialJob={experiment.extract_job}
          onFinished={onChanged}
        />
      )}
      {extraction && (
        <p>
          <strong>Características listas</strong> para {extraction.features} de{' '}
          {extraction.segments} segmentos (tono: {extraction.f0_method.toUpperCase()}, rasgos:{' '}
          {extraction.embedder_model}, calculado en {extraction.device.toUpperCase()}).
        </p>
      )}
    </div>
  );
}

/** Paso 13: elegir qué grabaciones entran y prepararlas con Applio. */
export function PreparePanel({ datasetId, files }: { datasetId: string; files: DatasetFile[] }) {
  const [excluded, setExcluded] = useState<Set<string>>(new Set());
  const [sampleRate, setSampleRate] = useState<PrepareSampleRate>(40000);
  const [latest, setLatest] = useState<Experiment | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    const result = await window.voiceLab.datasets.experiments(datasetId);
    if (result.ok) setLatest(result.data[0] ?? null);
    else setError(result.message);
  }, [datasetId]);

  useEffect(() => {
    void load();
  }, [load]);

  const included = files.filter((file) => !excluded.has(file.id));
  const running =
    latest !== null &&
    (!isFinalJob(latest.job) || (latest.extract_job !== null && !isFinalJob(latest.extract_job)));

  function toggle(id: string) {
    setExcluded((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function start() {
    setBusy(true);
    setError('');
    const result = await window.voiceLab.datasets.prepare(datasetId, {
      sample_rate: sampleRate,
      excluded_file_ids: files.filter((file) => excluded.has(file.id)).map((file) => file.id),
    });
    setBusy(false);
    if (result.ok) setLatest(result.data);
    else setError(result.message);
  }

  if (files.length === 0) return null;
  const seconds = included.reduce((sum, file) => sum + (file.duration_seconds ?? 0), 0);

  return (
    <Card className="prepare-card">
      <h2>Preparar para entrenar</h2>
      <p>
        Voice Lab copia las grabaciones marcadas, las convierte a WAV y Applio las corta en
        segmentos cortos. Tus grabaciones no se modifican. No se aplica reducción de ruido.
      </p>
      <fieldset className="prepare-files" disabled={running || busy}>
        <legend>Grabaciones incluidas</legend>
        {files.map((file) => (
          <label key={file.id} className="prepare-file">
            <input
              type="checkbox"
              checked={!excluded.has(file.id)}
              onChange={() => toggle(file.id)}
            />
            {file.original_name} <small>({formatDuration(file.duration_seconds)})</small>
            {file.warnings.length > 0 && <small className="prepare-warning"> · con avisos</small>}
          </label>
        ))}
      </fieldset>
      <div className="prepare-controls">
        <label>
          Calidad{' '}
          <select
            className="text-input"
            value={sampleRate}
            disabled={running || busy}
            onChange={(event) => setSampleRate(Number(event.target.value) as PrepareSampleRate)}
          >
            {SAMPLE_RATES.map((rate) => (
              <option key={rate.value} value={rate.value}>
                {rate.label}
              </option>
            ))}
          </select>
        </label>
        <Button
          variant="primary"
          disabled={running || busy || included.length === 0}
          onClick={() => void start()}
        >
          {busy ? 'Iniciando…' : 'Preparar grabaciones'}
        </Button>
        <span className="prepare-total">
          {included.length} de {files.length} grabaciones · {formatDuration(seconds)}
        </span>
      </div>
      {seconds < 600 && included.length > 0 && (
        <p className="prepare-hint">
          Tienes menos de 10 minutos de voz. Se puede preparar igual, pero para un buen modelo
          conviene grabar más.
        </p>
      )}
      {error && <ErrorState message={error} />}
      {latest && (
        <div className="prepare-latest">
          <h3>Última preparación</h3>
          <JobStatus
            key={latest.job.id}
            jobId={latest.job.id}
            initialJob={latest.job}
            // Al terminar se recarga: trae el estado final y, si salió bien, el resumen.
            onFinished={() => void load()}
          />
          <ExperimentResult experiment={latest} />
        </div>
      )}
      {latest?.job.status === 'succeeded' && latest.totals && (
        <ExtractSection experiment={latest} onChanged={() => void load()} />
      )}
    </Card>
  );
}
