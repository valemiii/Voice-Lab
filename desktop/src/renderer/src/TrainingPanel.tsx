import { useCallback, useEffect, useState } from 'react';
import type { Experiment, Training, TrainingPlan } from '../../shared/voice-lab-api';
import { Button, Card, EmptyState, ErrorState } from './components';
import { parseServiceDate } from './dates';
import { JobStatus, isFinalJob } from './JobStatus';
import { formatDuration } from './ProjectsPanel';

/** Preparación con características extraídas, lista para entrenar. */
export interface TrainingSource {
  experiment: Experiment;
  label: string;
}

export function formatBytes(bytes: number): string {
  const gb = bytes / 1024 ** 3;
  if (gb >= 1) return `${gb.toLocaleString('es', { maximumFractionDigits: 1 })} GB`;
  return `${Math.max(1, Math.round(bytes / 1024 ** 2))} MB`;
}

async function loadSources(): Promise<TrainingSource[] | string> {
  const [projects, datasets] = await Promise.all([
    window.voiceLab.projects.list(),
    window.voiceLab.datasets.list(),
  ]);
  if (!projects.ok) return projects.message;
  if (!datasets.ok) return datasets.message;
  const projectNames = new Map(projects.data.map((project) => [project.id, project.name]));
  const sources: TrainingSource[] = [];
  for (const dataset of datasets.data) {
    const experiments = await window.voiceLab.datasets.experiments(dataset.id);
    if (!experiments.ok) return experiments.message;
    for (const experiment of experiments.data) {
      if (!experiment.extraction || !experiment.totals) continue;
      const date = parseServiceDate(experiment.created_at).toLocaleDateString('es');
      sources.push({
        experiment,
        label: `${projectNames.get(dataset.project_id) ?? 'Proyecto'} / ${dataset.name} — ${
          experiment.totals.segments
        } segmentos, ${formatDuration(experiment.totals.segment_seconds)} de voz (${date})`,
      });
    }
  }
  return sources;
}

function NumberField({
  label,
  value,
  min,
  max,
  disabled,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  disabled: boolean;
  onChange: (value: number) => void;
}) {
  return (
    <label>
      {label}{' '}
      <input
        className="text-input training-number"
        type="number"
        aria-label={label}
        min={min}
        max={max}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(Math.round(Number(event.target.value)))}
      />
    </label>
  );
}

function TrainingSummary({ plan, resume }: { plan: TrainingPlan; resume: boolean }) {
  const ram = plan.ram_bytes === null ? 'no detectada' : formatBytes(plan.ram_bytes);
  return (
    <ul className="training-summary">
      <li>
        <strong>Voz:</strong> {formatDuration(plan.segment_seconds)} en {plan.segments} segmentos (
        {plan.features} con características) a {plan.sample_rate / 1000} kHz
      </li>
      <li>
        <strong>Dónde se calcula:</strong> {plan.backend} — {plan.backend_detail}. Memoria del
        equipo: {ram}.
      </li>
      <li>
        <strong>Espacio estimado:</strong> {formatBytes(plan.estimated_bytes)} (libre:{' '}
        {formatBytes(plan.disk_free_bytes)})
      </li>
      {resume && plan.resume_from_epoch !== null && (
        <li>
          <strong>Continúa</strong> desde la época {plan.resume_from_epoch} guardada.
        </li>
      )}
    </ul>
  );
}

function TrainingHistory({
  trainings,
  exportingId,
  onExport,
}: {
  trainings: Training[];
  exportingId: string;
  onExport: (training: Training) => void;
}) {
  const finished = trainings.filter((training) => isFinalJob(training.job));
  if (finished.length === 0) return null;
  const labels = { succeeded: 'Terminado', failed: 'Falló', cancelled: 'Cancelado' } as const;
  return (
    <div className="prepare-latest">
      <h3>Entrenamientos anteriores</h3>
      <ul className="training-history">
        {finished.map((training) => (
          <li key={training.id}>
            <strong>{training.name ?? 'Sin nombre'}</strong> ·{' '}
            {labels[training.job.status as keyof typeof labels]} ·{' '}
            {training.result
              ? `${training.result.final_epoch} épocas (${training.result.device.toUpperCase()})${
                  training.result.resumed
                    ? `, continuado desde la ${training.result.start_epoch}`
                    : ''
                }`
              : `${training.configuration.total_epoch} épocas pedidas`}
            {training.job.status === 'failed' && training.job.error_message
              ? ` — ${training.job.error_message}`
              : ''}
            {training.result &&
              (training.exported_model_id ? (
                <span className="prepare-hint"> · En «Mis modelos»</span>
              ) : (
                <>
                  {' '}
                  <Button
                    variant="quiet"
                    disabled={exportingId !== ''}
                    onClick={() => onExport(training)}
                  >
                    {exportingId === training.id ? 'Exportando…' : 'Exportar a «Mis modelos»'}
                  </Button>
                </>
              ))}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Paso 15: configurar, revisar y lanzar el entrenamiento de una preparación. */
export function TrainingPanel() {
  const [sources, setSources] = useState<TrainingSource[] | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const [trainings, setTrainings] = useState<Training[]>([]);
  const [name, setName] = useState('Mi voz 1');
  const [epochs, setEpochs] = useState(20);
  const [batchSize, setBatchSize] = useState<number | null>(null);
  const [saveEvery, setSaveEvery] = useState(5);
  const [resume, setResume] = useState(false);
  const [plan, setPlan] = useState<TrainingPlan | null>(null);
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [exportingId, setExportingId] = useState('');
  const [exported, setExported] = useState('');

  useEffect(() => {
    let active = true;
    void loadSources().then((result) => {
      if (!active) return;
      if (typeof result === 'string') {
        setError(result);
        setSources([]);
        return;
      }
      setSources(result);
      setSelectedId((current) => current || result[0]?.experiment.id || '');
    });
    return () => {
      active = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    if (!selectedId) return;
    const [list, nextPlan] = await Promise.all([
      window.voiceLab.experiments.trainings(selectedId),
      window.voiceLab.experiments.trainingPlan(selectedId, 20, 5),
    ]);
    if (list.ok) setTrainings(list.data);
    else setError(list.message);
    if (nextPlan.ok) {
      setPlan(nextPlan.data);
      setBatchSize((current) => current ?? nextPlan.data.suggested_batch_size);
      if (!nextPlan.data.can_resume) setResume(false);
    } else setError(nextPlan.message);
  }, [selectedId]);

  useEffect(() => {
    setReview(false);
    void refresh();
  }, [refresh]);

  if (sources === null) return <p className="job-status-text">Buscando preparaciones…</p>;
  if (sources.length === 0) {
    return (
      <Card className="section-empty-card">
        {error && <ErrorState message={error} />}
        <EmptyState
          title="Aún no hay nada listo para entrenar"
          description="En «Mis proyectos de voz», prepara tus grabaciones y extrae sus características. Después vuelve aquí."
        />
      </Card>
    );
  }

  const running = trainings.find((training) => !isFinalJob(training.job)) ?? null;
  const locked = running !== null || busy;
  const minEpochs = resume && plan?.resume_from_epoch ? plan.resume_from_epoch + 1 : 1;
  const formValid =
    name.trim().length > 0 &&
    epochs >= minEpochs &&
    epochs <= 1000 &&
    batchSize !== null &&
    batchSize >= 1 &&
    batchSize <= 16 &&
    saveEvery >= 1 &&
    saveEvery <= 100;

  async function openReview() {
    setBusy(true);
    setError('');
    const result = await window.voiceLab.experiments.trainingPlan(selectedId, epochs, saveEvery);
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setPlan(result.data);
    setReview(true);
  }

  async function exportModel(training: Training) {
    setExportingId(training.id);
    setError('');
    setExported('');
    const result = await window.voiceLab.trainings.exportModel(training.id, {
      name: training.name ?? 'Mi voz',
    });
    setExportingId('');
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setExported(`«${result.data.name}» se está exportando. Lo verás en la sección «Mis modelos».`);
    await refresh();
  }

  async function confirm() {
    if (batchSize === null) return;
    setBusy(true);
    setError('');
    const result = await window.voiceLab.experiments.train(selectedId, {
      name: name.trim(),
      total_epoch: epochs,
      batch_size: batchSize,
      save_every_epoch: saveEvery,
      resume,
    });
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setReview(false);
    setTrainings((current) => [result.data, ...current]);
  }

  return (
    <Card className="prepare-card">
      <h2>Entrenar un modelo con tu voz</h2>
      <p>
        Applio aprende tu voz a partir de los segmentos preparados. Se calcula en el procesador
        (CPU): puede tardar horas. Puedes seguir usando la app mientras tanto y cancelar cuando
        quieras; lo guardado se puede continuar.
      </p>
      <div className="prepare-controls">
        <label>
          Preparación{' '}
          <select
            className="text-input"
            aria-label="Preparación"
            value={selectedId}
            disabled={locked}
            onChange={(event) => setSelectedId(event.target.value)}
          >
            {sources.map((source) => (
              <option key={source.experiment.id} value={source.experiment.id}>
                {source.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {plan && plan.segment_seconds < 600 && (
        <p className="prepare-hint">
          Esta preparación tiene {formatDuration(plan.segment_seconds)} de voz. Sirve para probar;
          con 10 minutos o más el modelo suele sonar mucho mejor.
        </p>
      )}
      <div className="prepare-controls training-form">
        <label>
          Nombre{' '}
          <input
            className="text-input"
            aria-label="Nombre del entrenamiento"
            maxLength={120}
            value={name}
            disabled={locked}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <NumberField
          label="Épocas"
          value={epochs}
          min={minEpochs}
          max={1000}
          disabled={locked}
          onChange={setEpochs}
        />
        <NumberField
          label="Tamaño de lote"
          value={batchSize ?? 2}
          min={1}
          max={16}
          disabled={locked}
          onChange={setBatchSize}
        />
        <NumberField
          label="Guardar cada (épocas)"
          value={saveEvery}
          min={1}
          max={100}
          disabled={locked}
          onChange={setSaveEvery}
        />
      </div>
      <p className="prepare-hint">
        Valores seguros: 20 épocas para una prueba corta. El tamaño de lote sugerido (
        {plan?.suggested_batch_size ?? '—'}) depende de la memoria del equipo: si falla por memoria,
        bájalo.
      </p>
      {plan?.can_resume && (
        <label className="prepare-file">
          <input
            type="checkbox"
            checked={resume}
            disabled={locked}
            onChange={(event) => setResume(event.target.checked)}
          />
          Continuar desde la época {plan.resume_from_epoch} guardada (pon un total de épocas mayor)
        </label>
      )}
      {plan && !plan.ready && plan.reason && !running && <ErrorState message={plan.reason} />}
      {!review && (
        <div className="prepare-controls">
          <Button
            variant="primary"
            disabled={locked || !formValid || (plan !== null && !plan.ready)}
            onClick={() => void openReview()}
          >
            Revisar y entrenar
          </Button>
        </div>
      )}
      {review && plan && (
        <div className="prepare-latest">
          <h3>Antes de empezar</h3>
          <TrainingSummary plan={plan} resume={resume} />
          <p className="prepare-hint">
            {epochs} épocas, lote {batchSize}, guardado cada {saveEvery}. El tiempo restante se
            calcula con la velocidad real al terminar la primera época.
          </p>
          <div className="prepare-controls">
            <Button variant="primary" disabled={busy} onClick={() => void confirm()}>
              {busy ? 'Iniciando…' : 'Confirmar y empezar'}
            </Button>
            <Button variant="quiet" disabled={busy} onClick={() => setReview(false)}>
              Volver
            </Button>
          </div>
        </div>
      )}
      {error && <ErrorState message={error} />}
      {running && (
        <div className="prepare-latest">
          <h3>Entrenando: {running.name}</h3>
          <JobStatus
            key={running.job.id}
            jobId={running.job.id}
            initialJob={running.job}
            onFinished={() => void refresh()}
          />
        </div>
      )}
      {trainings[0]?.result && !running && (
        <p>
          <strong>Último entrenamiento terminado:</strong> {trainings[0].result.final_epoch} épocas.
          Modelo guardado ({formatBytes(trainings[0].result.model_size_bytes)}
          {trainings[0].result.index_file ? ', con índice' : ''}).{' '}
          {trainings[0].exported_model_id
            ? 'Ya está en «Mis modelos».'
            : 'Expórtalo a «Mis modelos» desde la lista de abajo.'}
        </p>
      )}
      {exported && <p role="status">{exported}</p>}
      <TrainingHistory
        trainings={trainings}
        exportingId={exportingId}
        onExport={(training) => void exportModel(training)}
      />
    </Card>
  );
}
