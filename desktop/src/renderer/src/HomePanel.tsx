import { useCallback, useEffect, useState } from 'react';
import type {
  AiServiceStatus,
  ComputeInfo,
  Job,
  SystemComponent,
  VoiceModel,
} from '../../shared/voice-lab-api';
import { Button, Card, EmptyState, ErrorState } from './components';
import { formatServiceDateTime, parseServiceDate } from './dates';
import { isFinalJob, JobStatus } from './JobStatus';

export type HomeTarget = 'projects' | 'training' | 'models' | 'tts' | 'convert' | 'history';

const RECENT_LIMIT = 5;

interface Activity {
  id: string;
  title: string;
  detail: string;
  createdAt: string;
  job: Job;
}

const JOB_LABELS: Record<Job['status'], string> = {
  queued: 'En cola',
  running: 'En curso',
  succeeded: 'Completado',
  failed: 'Falló',
  cancelled: 'Cancelado',
};

const SERVICE_LABELS: Record<AiServiceStatus['state'], string> = {
  available: 'Disponible',
  starting: 'Iniciando',
  unavailable: 'No disponible',
};

async function loadActivity(): Promise<Activity[] | string> {
  const [conversions, syntheses] = await Promise.all([
    window.voiceLab.conversions.list(),
    window.voiceLab.tts.list(),
  ]);
  if (!conversions.ok) return conversions.message;
  if (!syntheses.ok) return syntheses.message;
  return [
    ...conversions.data.map((item) => ({
      id: item.id,
      title: item.original_name ?? 'Audio',
      detail: `Conversión con «${item.model_name ?? 'modelo borrado'}»`,
      createdAt: item.created_at,
      job: item.job,
    })),
    ...syntheses.data.map((item) => ({
      id: item.id,
      title: `«${item.text.length > 60 ? `${item.text.slice(0, 60)}…` : item.text}»`,
      detail: item.model_name ? `Texto a voz con «${item.model_name}»` : 'Texto a voz (voz base)',
      createdAt: item.created_at,
      job: item.job,
    })),
  ]
    .sort(
      (a, b) => parseServiceDate(b.createdAt).getTime() - parseServiceDate(a.createdAt).getTime(),
    )
    .slice(0, RECENT_LIMIT);
}

function RecentActivity({ onNavigate }: { onNavigate: (target: HomeTarget) => void }) {
  const [activity, setActivity] = useState<Activity[] | null>(null);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    const result = await loadActivity();
    if (typeof result === 'string') setError(result);
    else {
      setError('');
      setActivity(result);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  if (error) return <ErrorState message={error} />;
  if (activity === null) return <p className="prepare-hint">Cargando actividad…</p>;
  if (activity.length === 0) {
    return (
      <EmptyState
        title="Aún no hay actividad"
        description="Aquí verás tus últimas conversiones y textos a voz."
        action={<Button onClick={() => onNavigate('convert')}>Convertir un audio</Button>}
      />
    );
  }
  return (
    <ul className="home-activity" aria-label="Últimos audios">
      {activity.map((item) => (
        <li key={item.id}>
          <div>
            <strong>{item.title}</strong>
            <span>
              {item.detail} · {formatServiceDateTime(item.createdAt)}
            </span>
          </div>
          {isFinalJob(item.job) ? (
            <span className={`home-state home-state-${item.job.status}`}>
              {JOB_LABELS[item.job.status]}
            </span>
          ) : (
            <JobStatus
              key={item.job.id}
              jobId={item.job.id}
              initialJob={item.job}
              onFinished={() => void refresh()}
            />
          )}
        </li>
      ))}
    </ul>
  );
}

function LatestModel() {
  const [models, setModels] = useState<VoiceModel[] | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    void (async () => {
      const result = await window.voiceLab.models.list();
      if (result.ok) setModels(result.data);
      else setError(result.message);
    })();
  }, []);

  if (error) return <ErrorState message={error} />;
  if (models === null) return <p>Cargando modelos…</p>;
  const latest = models
    .filter((model) => model.status === 'ready')
    .sort(
      (a, b) => parseServiceDate(b.created_at).getTime() - parseServiceDate(a.created_at).getTime(),
    )[0];
  if (!latest) return <p>Aún no tienes modelos listos. Entrena tu voz para crear el primero.</p>;
  return (
    <p>
      <strong>{latest.name}</strong>, listo para usar. Creado el{' '}
      {formatServiceDateTime(latest.created_at)}.
    </p>
  );
}

/** Motores instalados y backend elegido. Van por separado: detectar el hardware puede tardar. */
function SystemStatus() {
  const [components, setComponents] = useState<SystemComponent[] | null>(null);
  const [compute, setCompute] = useState<ComputeInfo | null>(null);
  const [error, setError] = useState('');
  const [computeError, setComputeError] = useState(false);

  useEffect(() => {
    void (async () => {
      const result = await window.voiceLab.settings.getSystemStatus();
      if (result.ok) setComponents(result.data.components);
      else setError(result.message);
    })();
    void (async () => {
      const result = await window.voiceLab.compute.info();
      if (result.ok) setCompute(result.data);
      else setComputeError(true);
    })();
  }, []);

  const backend = compute?.backends.find((item) => item.id === compute.selected);
  return (
    <>
      {error && <ErrorState message={error} />}
      <ul className="home-system" aria-label="Estado de los componentes">
        {components?.map((item) => (
          <li key={item.id}>
            <span>{item.label}</span>
            <strong>{item.ok ? 'Listo' : 'Falta'}</strong>
            {!item.ok && <small>{item.detail}</small>}
          </li>
        ))}
        <li>
          <span>Se calcula con</span>
          <strong>
            {compute
              ? (backend?.label ?? compute.selected)
              : computeError
                ? 'Sin datos'
                : 'Detectando…'}
          </strong>
        </li>
      </ul>
    </>
  );
}

/** Paso 21: Inicio con el estado real de la app, el último modelo y los últimos audios. */
export function HomePanel({
  serviceStatus,
  appVersion,
  onNavigate,
}: {
  serviceStatus: AiServiceStatus;
  appVersion: string;
  onNavigate: (target: HomeTarget) => void;
}) {
  const available = serviceStatus.state === 'available';
  const waiting =
    serviceStatus.state === 'starting'
      ? 'Esperando al servicio de IA…'
      : 'No se puede consultar: el servicio de IA no está disponible.';

  return (
    <>
      <section className="welcome-panel">
        <div className="welcome-copy">
          <span className="welcome-kicker">BIENVENIDA A VOICE LAB</span>
          <h2>Tu voz. Tu modelo. En tu equipo.</h2>
          <p>
            Organiza tus grabaciones, entrena tu modelo y genera audio con tu voz. Tus archivos se
            quedan en este dispositivo.
          </p>
          <Button variant="secondary" onClick={() => onNavigate('projects')}>
            Explorar mis proyectos <span aria-hidden="true">→</span>
          </Button>
        </div>
        <div className="sound-art" aria-hidden="true">
          <div className="sound-orbit orbit-one" />
          <div className="sound-orbit orbit-two" />
          <div className="sound-disc">
            <span className="sound-wave wave-one" />
            <span className="sound-wave wave-two" />
            <span className="sound-wave wave-three" />
            <span className="sound-wave wave-four" />
            <span className="sound-wave wave-five" />
            <span className="sound-wave wave-six" />
            <span className="sound-wave wave-seven" />
          </div>
          <span className="sound-spark spark-one" />
          <span className="sound-spark spark-two" />
        </div>
        <div className="welcome-footer">
          <span className="welcome-footer-dot" />
          Sin subir archivos. Sin depender de internet.
        </div>
      </section>

      <section className="overview-grid" aria-label="Resumen">
        <Card className="overview-card">
          <div className="overview-card-top">
            <span className="overview-icon icon-models" aria-hidden="true">
              ⬡
            </span>
            <span className="overview-caption">TUS MODELOS</span>
          </div>
          <h3>Último modelo</h3>
          {available ? <LatestModel /> : <p>{waiting}</p>}
          <Button variant="quiet" onClick={() => onNavigate('models')}>
            Ver mis modelos
          </Button>
        </Card>
        <Card className="overview-card">
          <div className="overview-card-top">
            <span className="overview-icon icon-audio" aria-hidden="true">
              ⇄
            </span>
            <span className="overview-caption">CREACIÓN</span>
          </div>
          <h3>Audio con tu voz</h3>
          <p>Pasa una grabación a la voz de uno de tus modelos.</p>
          <Button variant="quiet" onClick={() => onNavigate('convert')}>
            Convertir un audio
          </Button>
        </Card>
        <Card className="overview-card">
          <div className="overview-card-top">
            <span className="overview-icon icon-projects" aria-hidden="true">
              T
            </span>
            <span className="overview-caption">CREACIÓN</span>
          </div>
          <h3>Texto con tu voz</h3>
          <p>Escribe un texto y escúchalo con uno de tus modelos.</p>
          <Button variant="quiet" onClick={() => onNavigate('tts')}>
            Escribir un texto
          </Button>
        </Card>
      </section>

      <section className="lower-grid">
        <Card className="recent-card">
          <div className="card-heading">
            <div>
              <h2>Actividad reciente</h2>
              <p>Tus últimas conversiones y textos a voz.</p>
            </div>
            <Button variant="quiet" onClick={() => onNavigate('history')}>
              Ver historial <span aria-hidden="true">→</span>
            </Button>
          </div>
          {available ? (
            <RecentActivity onNavigate={onNavigate} />
          ) : (
            <p className="prepare-hint">{waiting}</p>
          )}
        </Card>
        <Card className="service-card">
          <div className="service-card-heading">
            <span className="service-icon" aria-hidden="true">
              ◈
            </span>
            <span className="service-tag">ESTADO</span>
          </div>
          <h2>Servicio de IA</h2>
          <p>{serviceStatus.message}</p>
          <div className="service-state" role="status">
            <span className={`service-state-dot service-${serviceStatus.state}`} />
            <span>{SERVICE_LABELS[serviceStatus.state]}</span>
          </div>
          {available && <SystemStatus />}
          {appVersion && <span className="app-version">Voice Lab {appVersion}</span>}
        </Card>
      </section>
    </>
  );
}
