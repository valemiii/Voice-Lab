import { useCallback, useEffect, useState } from 'react';
import type { DatasetFile, Experiment, PrepareSampleRate } from '../../shared/voice-lab-api';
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
  const running = latest !== null && !isFinalJob(latest.job);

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
    </Card>
  );
}
