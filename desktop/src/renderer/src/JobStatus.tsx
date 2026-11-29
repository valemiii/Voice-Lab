import { useEffect, useRef, useState } from 'react';
import type { Job } from '../../shared/voice-lab-api';
import { Button, ErrorState, JobIndicator } from './components';

export const JOB_POLL_MS = 1000;
const FINAL_STATES = new Set<Job['status']>(['succeeded', 'failed', 'cancelled']);

export function isFinalJob(job: Job): boolean {
  return FINAL_STATES.has(job.status);
}

/** Muestra un trabajo y consulta su estado cada segundo hasta que termina. */
export function JobStatus({
  jobId,
  initialJob,
  onFinished,
}: {
  jobId: string;
  initialJob?: Job;
  onFinished?: (job: Job) => void;
}) {
  const [job, setJob] = useState<Job | null>(initialJob ?? null);
  const [error, setError] = useState('');
  const [cancelling, setCancelling] = useState(false);
  const onFinishedRef = useRef(onFinished);
  onFinishedRef.current = onFinished;

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const poll = async () => {
      const result = await window.voiceLab.jobs.get(jobId).catch(() => null);
      if (!active) return;
      if (result?.ok) {
        setJob(result.data);
        setError('');
        if (isFinalJob(result.data)) {
          onFinishedRef.current?.(result.data);
          return;
        }
      } else {
        // Un fallo puntual (servicio reiniciándose) no detiene el seguimiento.
        setError(result ? result.message : 'No se pudo consultar el trabajo.');
      }
      timer = setTimeout(() => void poll(), JOB_POLL_MS);
    };

    void poll();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
    };
  }, [jobId]);

  async function cancel() {
    setCancelling(true);
    const result = await window.voiceLab.jobs.cancel(jobId).catch(() => null);
    if (result?.ok) setJob(result.data);
    else setError(result ? result.message : 'No se pudo cancelar el trabajo.');
    setCancelling(false);
  }

  if (!job) {
    return error ? <ErrorState message={error} /> : <p className="job-status-text">Consultando…</p>;
  }

  const finished = isFinalJob(job);
  const detail = job.status === 'failed' ? job.error_message : job.message;
  return (
    <div className="job-status" aria-live="polite">
      <div className="job-status-row">
        <JobIndicator status={job.status} progress={job.progress} />
        {job.progress !== null && !finished && (
          <span className="job-status-percent">{Math.round(job.progress)} %</span>
        )}
        {!finished && (
          <Button variant="quiet" disabled={cancelling} onClick={() => void cancel()}>
            {cancelling ? 'Cancelando…' : 'Cancelar'}
          </Button>
        )}
      </div>
      {(job.current_stage || detail) && (
        <p className="job-status-text">
          {job.current_stage && !finished && <strong>{job.current_stage}. </strong>}
          {detail}
        </p>
      )}
      {error && <ErrorState message={error} />}
    </div>
  );
}
