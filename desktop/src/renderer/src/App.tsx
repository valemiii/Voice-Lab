import { useEffect, useState } from 'react';
import { Button, Card, EmptyState, ErrorState } from './components';
import { ProjectsPanel } from './ProjectsPanel';
import { JobTestCard, SettingsPanel } from './SettingsPanel';
import { ComputeCard } from './ComputeCard';
import { TtsPanel } from './TtsPanel';
import { HistoryPanel } from './HistoryPanel';
import { ConversionPanel } from './ConversionPanel';
import { ModelsPanel } from './ModelsPanel';
import { TrainingPanel } from './TrainingPanel';

const sections = [
  {
    id: 'home',
    label: 'Inicio',
    icon: '⌂',
    description: 'Un espacio privado para tus proyectos de voz.',
  },
  {
    id: 'projects',
    label: 'Mis proyectos de voz',
    icon: '▧',
    description: 'Organiza tus grabaciones y proyectos en un solo lugar.',
  },
  {
    id: 'training',
    label: 'Entrenamiento',
    icon: '◉',
    description: 'Prepara y entrena un modelo con tu propia voz.',
  },
  {
    id: 'models',
    label: 'Mis modelos',
    icon: '⬡',
    description: 'Consulta los modelos de voz que hayas entrenado.',
  },
  {
    id: 'tts',
    label: 'Texto a voz',
    icon: 'T',
    description: 'Convierte texto en audio con tu modelo de voz.',
  },
  {
    id: 'convert',
    label: 'Convertir audio',
    icon: '⇄',
    description: 'Convierte una grabación usando tu modelo de voz.',
  },
  {
    id: 'history',
    label: 'Historial',
    icon: '◷',
    description: 'Encuentra tus trabajos y audios recientes.',
  },
  {
    id: 'settings',
    label: 'Configuración',
    icon: '⚙',
    description: 'Ajusta el almacenamiento y las preferencias de Voice Lab.',
  },
] as const;

type SectionId = (typeof sections)[number]['id'];

const emptyCopy: Record<SectionId, { title: string; description: string }> = {
  home: {
    title: 'Tu espacio de voz empieza aquí',
    description: 'Crea un proyecto para organizar tus grabaciones y comenzar con tu modelo.',
  },
  projects: {
    title: 'Aún no hay proyectos',
    description: 'Tus proyectos aparecerán aquí cuando se implemente la gestión local.',
  },
  training: {
    title: 'Entrenamiento listo para preparar',
    description:
      'En un paso posterior podrás revisar tus grabaciones y configurar el entrenamiento.',
  },
  models: {
    title: 'Aún no hay modelos',
    description: 'Los modelos que entrenes se mostrarán aquí. No se ha cargado ningún modelo.',
  },
  tts: {
    title: 'La voz todavía no está conectada',
    description: 'El motor de texto a voz y la conversión se incorporarán en pasos posteriores.',
  },
  convert: {
    title: 'Selecciona audio cuando esta función esté lista',
    description: 'La conversión de audio se conectará al servicio local en un paso posterior.',
  },
  history: {
    title: 'Tu historial está vacío',
    description: 'Los trabajos y resultados aparecerán aquí cuando estén disponibles.',
  },
  settings: {
    title: 'Configuración en preparación',
    description: 'Las opciones de almacenamiento y preferencias se habilitarán más adelante.',
  },
};

/** Secciones que leen datos del servicio: se cargan cuando está disponible (si se abren antes,
 * sus listas fallarían una vez y no se volverían a pedir). Configuración funciona sin él. */
const NEEDS_SERVICE: SectionId[] = ['projects', 'training', 'models', 'convert', 'tts', 'history'];

export default function App() {
  const [activeSection, setActiveSection] = useState<SectionId>('home');
  const [appVersion, setAppVersion] = useState('');
  const [versionError, setVersionError] = useState('');
  const [serviceStatus, setServiceStatus] = useState<
    Awaited<ReturnType<typeof window.voiceLab.getAiServiceStatus>>
  >({ state: 'starting', message: 'Consultando servicio local…' });
  const active = sections.find((section) => section.id === activeSection);
  if (!active) {
    throw new Error(`No existe la seccion de Voice Lab: ${activeSection}`);
  }
  const emptyState = emptyCopy[activeSection];

  useEffect(() => {
    let activeEffect = true;
    window.voiceLab
      .getAppVersion()
      .then((version) => {
        if (activeEffect) {
          setAppVersion(version);
        }
      })
      .catch(() => {
        if (activeEffect) {
          setVersionError('No se pudo consultar la versión de la aplicación.');
        }
      });

    return () => {
      activeEffect = false;
    };
  }, []);

  useEffect(() => {
    let mounted = true;
    const unsubscribe = window.voiceLab.onAiServiceStatus((status) => {
      if (mounted) setServiceStatus(status);
    });
    window.voiceLab.getAiServiceStatus().then((status) => {
      if (mounted) setServiceStatus(status);
    });
    return () => {
      mounted = false;
      unsubscribe();
    };
  }, []);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a
          className="brand"
          href="#inicio"
          onClick={(event) => {
            event.preventDefault();
            setActiveSection('home');
          }}
          aria-label="Voice Lab, ir a Inicio"
        >
          <span className="brand-mark" aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          <span className="brand-copy">
            <strong>voice lab</strong>
            <small>ESTUDIO DE VOZ LOCAL</small>
          </span>
        </a>

        <div className="sidebar-label">ESPACIO DE TRABAJO</div>
        <nav className="main-nav" aria-label="Navegación principal">
          {sections.map((section) => (
            <button
              className={`nav-item ${activeSection === section.id ? 'active' : ''}`}
              key={section.id}
              type="button"
              onClick={() => setActiveSection(section.id)}
              aria-current={activeSection === section.id ? 'page' : undefined}
            >
              <span className="nav-icon" aria-hidden="true">
                {section.icon}
              </span>
              <span>{section.label}</span>
              {section.id === 'home' && <span className="nav-dot" aria-hidden="true" />}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="local-card">
            <span className="local-card-icon" aria-hidden="true">
              ◈
            </span>
            <div>
              <strong>Solo en este equipo</strong>
              <span>Tus datos permanecen locales</span>
            </div>
          </div>
          <div className="profile">
            <div className="profile-avatar" aria-hidden="true">
              VL
            </div>
            <div className="profile-copy">
              <strong>Tu espacio</strong>
              <span>Perfil local</span>
            </div>
            <span className="profile-menu" aria-hidden="true">
              ···
            </span>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>Voice Lab</span>
            <span className="breadcrumb-separator">/</span>
            <strong>{active.label}</strong>
          </div>
          <div className="topbar-status">
            <span className="status-dot" aria-hidden="true" />
            <span>Procesamiento local</span>
          </div>
        </header>

        <div className="page-content">
          <section className="page-heading">
            <div>
              <div className="eyebrow">TU ESTUDIO DE VOZ</div>
              <h1>{active.label}</h1>
              <p>{active.description}</p>
            </div>
            {activeSection === 'home' && (
              <Button variant="primary" onClick={() => setActiveSection('projects')}>
                <span aria-hidden="true">＋</span>
                Crear proyecto
              </Button>
            )}
          </section>

          {versionError && <ErrorState message={versionError} />}

          {activeSection === 'home' ? (
            <>
              <section className="welcome-panel">
                <div className="welcome-copy">
                  <span className="welcome-kicker">BIENVENIDA A VOICE LAB</span>
                  <h2>Tu voz. Tu modelo. En tu equipo.</h2>
                  <p>
                    Organiza tus grabaciones y prepara tu espacio de trabajo. Tus archivos se
                    quedarán en este dispositivo.
                  </p>
                  <Button variant="secondary" onClick={() => setActiveSection('projects')}>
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
                    <span className="overview-icon icon-projects" aria-hidden="true">
                      ▧
                    </span>
                    <span className="overview-caption">ORGANIZACIÓN</span>
                  </div>
                  <h3>Proyectos de voz</h3>
                  <p>Un lugar para cada voz y sus grabaciones.</p>
                  <span className="overview-link">Importa y revisa tus grabaciones</span>
                </Card>
                <Card className="overview-card">
                  <div className="overview-card-top">
                    <span className="overview-icon icon-models" aria-hidden="true">
                      ⬡
                    </span>
                    <span className="overview-caption">TUS MODELOS</span>
                  </div>
                  <h3>Entrena tu modelo</h3>
                  <p>Prepara tu voz para crear un modelo personal.</p>
                  <span className="overview-link">Entrenamiento pendiente</span>
                </Card>
                <Card className="overview-card">
                  <div className="overview-card-top">
                    <span className="overview-icon icon-audio" aria-hidden="true">
                      ≋
                    </span>
                    <span className="overview-caption">CREACIÓN</span>
                  </div>
                  <h3>Texto y audio</h3>
                  <p>Genera o convierte audio con tu propia voz.</p>
                  <span className="overview-link">Motores locales pendientes</span>
                </Card>
              </section>

              <section className="lower-grid">
                <Card className="recent-card">
                  <div className="card-heading">
                    <div>
                      <h2>Actividad reciente</h2>
                      <p>Los trabajos aparecerán aquí.</p>
                    </div>
                    <Button variant="quiet" disabled>
                      Ver historial <span aria-hidden="true">→</span>
                    </Button>
                  </div>
                  <EmptyState
                    title="Aún no hay actividad"
                    description="Cuando empieces un trabajo, podrás seguirlo desde aquí."
                  />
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
                  <div className="service-state">
                    <span className={`service-state-dot service-${serviceStatus.state}`} />
                    <span>
                      {serviceStatus.state === 'available'
                        ? 'Disponible'
                        : serviceStatus.state === 'starting'
                          ? 'Iniciando'
                          : 'No disponible'}
                    </span>
                  </div>
                  {appVersion && <span className="app-version">Voice Lab {appVersion}</span>}
                </Card>
              </section>
            </>
          ) : NEEDS_SERVICE.includes(activeSection) && serviceStatus.state !== 'available' ? (
            <Card className="section-empty-card">
              <EmptyState
                title={
                  serviceStatus.state === 'starting'
                    ? 'Esperando al servicio de IA…'
                    : 'El servicio de IA no está disponible'
                }
                description={
                  serviceStatus.state === 'starting'
                    ? 'Voice Lab está arrancando su servicio local. Esta sección se cargará sola en unos segundos.'
                    : serviceStatus.message
                }
              />
            </Card>
          ) : activeSection === 'projects' ? (
            <ProjectsPanel />
          ) : activeSection === 'training' ? (
            <TrainingPanel />
          ) : activeSection === 'models' ? (
            <ModelsPanel />
          ) : activeSection === 'convert' ? (
            <ConversionPanel />
          ) : activeSection === 'tts' ? (
            <TtsPanel />
          ) : activeSection === 'history' ? (
            <HistoryPanel />
          ) : activeSection === 'settings' ? (
            <>
              <SettingsPanel />
              <ComputeCard />
              <JobTestCard />
            </>
          ) : (
            <Card className="section-empty-card">
              <div className="section-empty-top">
                <span className="section-empty-icon" aria-hidden="true">
                  {active.icon}
                </span>
                <span className="section-empty-tag">MODULO EN PREPARACION</span>
              </div>
              <EmptyState title={emptyState.title} description={emptyState.description} />
            </Card>
          )}

          <footer className="page-footer">
            <span>Voice Lab funciona en tu equipo.</span>
            <span>
              {versionError
                ? 'Versión no disponible'
                : appVersion
                  ? `Versión ${appVersion}`
                  : 'Preparando espacio local'}
            </span>
          </footer>
        </div>
      </main>
    </div>
  );
}
