import { useCallback, useEffect, useState } from 'react';
import type { ComputeBackendStatus, ComputeInfo } from '../../shared/voice-lab-api';
import { Button, Card, ErrorState } from './components';
import { formatServiceDateTime } from './dates';
import { isFinalJob, JobStatus } from './JobStatus';
import { formatBytes } from './TrainingPanel';

const STATE_LABELS: Record<ComputeBackendStatus['state'], string> = {
  available: 'Disponible',
  unsupported: 'No admitido',
  failed: 'Falló',
};

/** Paso 12: hardware, backends de cálculo (solo se elige uno que funciona) y diagnóstico real. */
export function ComputeCard() {
  const [info, setInfo] = useState<ComputeInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    const result = await window.voiceLab.compute.info();
    if (result.ok) setInfo(result.data);
    else setError(result.message);
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function apply(action: () => ReturnType<typeof window.voiceLab.compute.info>) {
    setBusy(true);
    setError('');
    const result = await action();
    setBusy(false);
    if (result.ok) setInfo(result.data);
    else setError(result.message);
  }

  const job = info?.diagnostics_job ?? null;
  const running = job !== null && !isFinalJob(job);
  const report = info?.report ?? null;
  const labels = new Map(info?.backends.map((backend) => [backend.id, backend.label]));

  return (
    <Card className="settings-card">
      <div className="card-heading">
        <div>
          <h2>Aceleración</h2>
          <p>Con qué calcula Voice Lab las conversiones y los entrenamientos.</p>
        </div>
      </div>
      {error && <ErrorState message={error} />}
      {!info ? (
        !error && <p className="job-status-text">Detectando el hardware…</p>
      ) : (
        <>
          <ul className="training-summary">
            <li>
              <strong>Procesador:</strong> {info.hardware.cpu}
              {info.hardware.logical_cpus ? ` (${info.hardware.logical_cpus} hilos)` : ''}
              {info.hardware.ram_bytes ? ` · ${formatBytes(info.hardware.ram_bytes)} de RAM` : ''}
            </li>
            {info.hardware.gpus.map((gpu) => (
              <li key={`${gpu.name}-${gpu.pci_id ?? ''}`}>
                <strong>Gráfica:</strong> {gpu.name}
                {gpu.architecture ? ` (${gpu.architecture})` : ''}
                {gpu.reported_memory_bytes
                  ? ` · ${formatBytes(gpu.reported_memory_bytes)} según Windows`
                  : ''}
              </li>
            ))}
            <li>
              <strong>Applio:</strong> {info.hardware.applio_torch}
            </li>
          </ul>

          <fieldset className="compute-backends" disabled={busy || running}>
            <legend>Backend de cálculo</legend>
            {info.backends.map((backend) => (
              <label key={backend.id} className="compute-backend">
                <input
                  type="radio"
                  name="compute-backend"
                  value={backend.id}
                  checked={info.selected === backend.id}
                  disabled={backend.state !== 'available'}
                  onChange={() => void apply(() => window.voiceLab.compute.choose(backend.id))}
                />
                <span>
                  <strong>{backend.label}</strong>{' '}
                  <span className={`model-status compute-state-${backend.state}`}>
                    {STATE_LABELS[backend.state]}
                  </span>
                  <small>{backend.detail}</small>
                </span>
              </label>
            ))}
          </fieldset>

          <div className="prepare-controls">
            <Button
              disabled={busy || running}
              onClick={() => void apply(() => window.voiceLab.compute.runDiagnostics())}
            >
              {running ? 'Diagnóstico en curso…' : 'Ejecutar diagnóstico'}
            </Button>
            <span className="prepare-hint">
              Convierte 10 s de prueba con tu modelo en cada backend disponible y mide el tiempo.
            </span>
          </div>
          {running && job && (
            <JobStatus
              key={job.id}
              jobId={job.id}
              initialJob={job}
              onFinished={() => void refresh()}
            />
          )}
          {report && !running && (
            <div className="prepare-result">
              <p className="prepare-hint">
                Último diagnóstico: {formatServiceDateTime(report.created_at)}
                {report.model?.name ? ` · modelo «${report.model.name}»` : ''}
              </p>
              {report.note && <p className="prepare-hint">{report.note}</p>}
              <ul>
                {report.measurements.map((measure) => (
                  <li key={measure.backend}>
                    {labels.get(measure.backend) ?? measure.backend}:{' '}
                    {measure.ok && measure.seconds !== null
                      ? `${measure.audio_seconds ?? 10} s de audio en ${measure.seconds.toFixed(1)} s (${measure.seconds_per_audio_second} s por segundo de audio)`
                      : `falló: ${measure.error ?? 'error desconocido'}`}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </Card>
  );
}
