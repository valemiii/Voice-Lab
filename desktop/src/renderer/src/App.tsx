import { useEffect, useRef, useState } from 'react';
import { Button, Card, EmptyState, ErrorState } from './components';
import { ProjectsPanel } from './ProjectsPanel';
import { JobTestCard, SettingsPanel } from './SettingsPanel';
import { ComputeCard } from './ComputeCard';
import { TtsPanel } from './TtsPanel';
import { HomePanel } from './HomePanel';
import { HistoryPanel } from './HistoryPanel';
import { ConversionPanel } from './ConversionPanel';
import { ModelsPanel } from './ModelsPanel';
import { formatBytes, TrainingPanel } from './TrainingPanel';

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

/** Secciones que leen datos del servicio: se cargan cuando está disponible (si se abren antes,
 * sus listas fallarían una vez y no se volverían a pedir). Configuración funciona sin él. */
const NEEDS_SERVICE: SectionId[] = ['projects', 'training', 'models', 'convert', 'tts', 'history'];

export default function App() {
  const [activeSection, setActiveSection] = useState<SectionId>('home');
  const [appVersion, setAppVersion] = useState('');
  const [versionError, setVersionError] = useState('');
  const [lowSpace, setLowSpace] = useState<number | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const previousSection = useRef<SectionId>('home');
  const [serviceStatus, setServiceStatus] = useState<
    Awaited<ReturnType<typeof window.voiceLab.getAiServiceStatus>>
  >({ state: 'starting', message: 'Consultando servicio local…' });
  const active = sections.find((section) => section.id === activeSection);
  if (!active) {
    throw new Error(`No existe la seccion de Voice Lab: ${activeSection}`);
  }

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

  // Al cambiar de sección, el foco va a su título: un lector de pantalla la anuncia.
  useEffect(() => {
    if (previousSection.current !== activeSection) heading.current?.focus();
    previousSection.current = activeSection;
  }, [activeSection]);

  // Se mira el espacio al arrancar el servicio y al cambiar de sección.
  useEffect(() => {
    if (serviceStatus.state !== 'available') return undefined;
    let mounted = true;
    window.voiceLab.settings
      .getStorage()
      .then((storage) => {
        if (mounted) setLowSpace(storage.lowSpace ? storage.freeBytes : null);
      })
      .catch(() => undefined);
    return () => {
      mounted = false;
    };
  }, [serviceStatus.state, activeSection]);

  return (
    <div className="app-shell">
      <a
        className="skip-link"
        href="#contenido"
        onClick={(event) => {
          event.preventDefault();
          heading.current?.focus();
        }}
      >
        Saltar al contenido
      </a>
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

      <main className="main-area" id="contenido">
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
              <h1 ref={heading} tabIndex={-1}>
                {active.label}
              </h1>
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
          {lowSpace !== null && (
            <div className="low-space" role="alert">
              <strong>Queda poco espacio en el disco: {formatBytes(lowSpace)}.</strong> Entrenar o
              convertir podría fallar. Libera espacio o borra del Historial los audios que no
              necesites.
            </div>
          )}

          {activeSection === 'home' ? (
            <HomePanel
              serviceStatus={serviceStatus}
              appVersion={appVersion}
              onNavigate={setActiveSection}
            />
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
          ) : (
            <>
              <SettingsPanel />
              <ComputeCard />
              <JobTestCard />
            </>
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
