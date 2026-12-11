import { useCallback, useEffect, useMemo, useState, type DragEvent, type FormEvent } from 'react';
import type { Dataset, DatasetFile, ImportOutcome, Project } from '../../shared/voice-lab-api';
import { Button, Card, DataTable, EmptyState, ErrorState, type DataColumn } from './components';
import { PreparePanel } from './PreparePanel';

interface ExcludedFile {
  id: string;
  name: string;
  reason: string;
}

export function formatDuration(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return '—';
  const total = Math.round(seconds);
  const minutes = Math.floor(total / 60);
  return `${minutes}:${String(total % 60).padStart(2, '0')}`;
}

function NameForm({
  label,
  placeholder,
  onSubmit,
}: {
  label: string;
  placeholder: string;
  onSubmit: (name: string) => Promise<string | null>;
}) {
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    const problem = await onSubmit(name);
    setBusy(false);
    if (problem) setError(problem);
    else {
      setName('');
      setError('');
    }
  }

  return (
    <form className="name-form" onSubmit={(event) => void submit(event)}>
      <label className="visually-hidden" htmlFor={`name-${label}`}>
        {label}
      </label>
      <input
        id={`name-${label}`}
        className="text-input"
        value={name}
        placeholder={placeholder}
        maxLength={120}
        onChange={(event) => setName(event.target.value)}
      />
      <Button variant="primary" type="submit" disabled={busy || !name.trim()}>
        {label}
      </Button>
      {error && <ErrorState message={error} />}
    </form>
  );
}

function RecordingTips() {
  return (
    <Card className="tips-card">
      <h2>Cómo grabar muestras útiles</h2>
      <ul>
        <li>Graba en un lugar silencioso, sin música ni eco.</li>
        <li>Mantén la misma distancia al micrófono.</li>
        <li>Habla con tu voz natural, sin forzar el tono.</li>
        <li>Usa frases variadas; no repitas siempre la misma.</li>
        <li>Que no hablen otras personas en las grabaciones.</li>
        <li>Evita la saturación: si el aviso aparece, baja la ganancia.</li>
      </ul>
      <p>
        Como referencia inicial, entre 10 y 30 minutos de voz limpia suelen funcionar bien, pero no
        es una garantía: la limpieza, la variedad y la constancia importan más que la cantidad. Tus
        archivos originales nunca se modifican; Voice Lab trabaja sobre copias.
      </p>
    </Card>
  );
}

function DatasetWorkspace({ dataset, onChanged }: { dataset: Dataset; onChanged: () => void }) {
  const [files, setFiles] = useState<DatasetFile[]>([]);
  const [filesLoaded, setFilesLoaded] = useState(false);
  const [excluded, setExcluded] = useState<ExcludedFile[]>([]);
  const [importing, setImporting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');
  const [playing, setPlaying] = useState<string | null>(null);

  const loadFiles = useCallback(async () => {
    const result = await window.voiceLab.datasets.files(dataset.id);
    if (result.ok) {
      setFiles(result.data);
      setFilesLoaded(true);
    } else setError(result.message);
  }, [dataset.id]);

  useEffect(() => {
    setExcluded([]);
    setPlaying(null);
    void loadFiles();
  }, [loadFiles]);

  async function handleImport(run: () => Promise<ImportOutcome[] | null>) {
    setImporting(true);
    setError('');
    try {
      const outcomes = await run();
      if (outcomes === null) return;
      const rejected = outcomes
        .filter((outcome) => !outcome.result.ok)
        .map((outcome, index) => ({
          id: `${Date.now()}-${index}`,
          name: outcome.name,
          reason: outcome.result.ok ? '' : outcome.result.message,
        }));
      setExcluded((previous) => [...rejected, ...previous]);
      await loadFiles();
      onChanged();
    } catch {
      setError('No se pudieron importar los archivos.');
    } finally {
      setImporting(false);
    }
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const dropped = Array.from(event.dataTransfer.files);
    if (dropped.length === 0 || importing) return;
    void handleImport(() => window.voiceLab.datasets.importDropped(dataset.id, dropped));
  }

  async function removeFile(file: DatasetFile) {
    const result = await window.voiceLab.datasets.removeFile(dataset.id, file.id);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    if (playing === file.id) setPlaying(null);
    await loadFiles();
    onChanged();
  }

  const summary = useMemo(() => {
    const seconds = files.reduce((sum, file) => sum + (file.duration_seconds ?? 0), 0);
    return {
      minutes: seconds / 60,
      accepted: files.filter((file) => file.validation_status === 'accepted').length,
      warnings: files.filter((file) => file.validation_status === 'warning').length,
    };
  }, [files]);

  const columns: DataColumn<DatasetFile>[] = [
    { key: 'name', header: 'Archivo', render: (file) => file.original_name },
    {
      key: 'duration',
      header: 'Duración',
      render: (file) => formatDuration(file.duration_seconds),
    },
    {
      key: 'format',
      header: 'Formato',
      render: (file) =>
        [
          file.format.toUpperCase(),
          file.sample_rate ? `${(file.sample_rate / 1000).toFixed(1)} kHz` : null,
          file.channels === 1 ? 'mono' : file.channels === 2 ? 'estéreo' : null,
        ]
          .filter(Boolean)
          .join(' · '),
    },
    {
      key: 'warnings',
      header: 'Avisos',
      render: (file) =>
        file.warnings.length === 0 ? (
          <span className="file-ok">Sin avisos</span>
        ) : (
          <ul className="file-warnings">
            {file.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        ),
    },
    {
      key: 'actions',
      header: 'Acciones',
      render: (file) => (
        <div className="file-actions">
          <Button
            variant="quiet"
            aria-label={`Escuchar ${file.original_name}`}
            onClick={() => setPlaying(playing === file.id ? null : file.id)}
          >
            {playing === file.id ? 'Ocultar' : 'Escuchar'}
          </Button>
          <Button
            variant="quiet"
            aria-label={`Quitar ${file.original_name}`}
            onClick={() => void removeFile(file)}
          >
            Quitar
          </Button>
        </div>
      ),
    },
  ];

  const playingFile = files.find((file) => file.id === playing);

  return (
    <div className="dataset-workspace">
      <section className="summary-grid" aria-label="Resumen del dataset">
        <Card className="summary-card">
          <span>Minutos totales</span>
          <strong>{summary.minutes.toFixed(1)}</strong>
        </Card>
        <Card className="summary-card">
          <span>Aceptados</span>
          <strong>{summary.accepted}</strong>
        </Card>
        <Card className="summary-card">
          <span>Con avisos</span>
          <strong>{summary.warnings}</strong>
        </Card>
        <Card className="summary-card">
          <span>Excluidos</span>
          <strong>{excluded.length}</strong>
        </Card>
      </section>

      <div
        className={`drop-zone ${dragging ? 'drop-zone-active' : ''}`}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        data-testid="drop-zone"
      >
        <strong>{importing ? 'Analizando e importando…' : 'Arrastra aquí tus grabaciones'}</strong>
        <span>WAV, MP3, FLAC o M4A. Se copian a Voice Lab; tus originales no se tocan.</span>
        <Button
          disabled={importing}
          onClick={() =>
            void handleImport(() => window.voiceLab.datasets.chooseAndImport(dataset.id))
          }
        >
          Elegir archivos…
        </Button>
      </div>

      {error && <ErrorState message={error} />}

      {playingFile && (
        <Card className="player-card">
          <span>Escuchando: {playingFile.original_name}</span>
          <audio
            controls
            autoPlay
            src={window.voiceLab.datasets.fileUrl(dataset.id, playingFile.id)}
          />
        </Card>
      )}

      {filesLoaded ? (
        <DataTable
          columns={columns}
          rows={files}
          emptyTitle="Este dataset aún no tiene grabaciones"
          emptyDescription="Arrastra tus archivos o pulsa «Elegir archivos…» para empezar."
        />
      ) : (
        !error && <p className="job-status-text">Cargando grabaciones…</p>
      )}

      <PreparePanel datasetId={dataset.id} files={files} />

      {excluded.length > 0 && (
        <Card className="excluded-card">
          <h3>Excluidos en esta sesión</h3>
          <ul>
            {excluded.map((item) => (
              <li key={item.id}>
                <strong>{item.name}</strong>: {item.reason}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

export function ProjectsPanel() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [datasetId, setDatasetId] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [loaded, setLoaded] = useState(false);

  const loadProjects = useCallback(async () => {
    const result = await window.voiceLab.projects.list();
    setLoaded(true);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setError('');
    setProjects(result.data);
    setProjectId((current) =>
      current && result.data.some((p) => p.id === current) ? current : (result.data[0]?.id ?? null),
    );
  }, []);

  const loadDatasets = useCallback(async (id: string) => {
    const result = await window.voiceLab.datasets.list(id);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setDatasets(result.data);
    setDatasetId((current) =>
      current && result.data.some((d) => d.id === current) ? current : (result.data[0]?.id ?? null),
    );
  }, []);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  useEffect(() => {
    if (projectId) void loadDatasets(projectId);
    else {
      setDatasets([]);
      setDatasetId(null);
    }
  }, [projectId, loadDatasets]);

  async function createProject(name: string): Promise<string | null> {
    const result = await window.voiceLab.projects.create({ name });
    if (!result.ok) return result.errors?.[0]?.message ?? result.message;
    await loadProjects();
    setProjectId(result.data.id);
    return null;
  }

  async function createDataset(name: string): Promise<string | null> {
    if (!projectId) return 'Elige un proyecto primero.';
    const result = await window.voiceLab.datasets.create({ project_id: projectId, name });
    if (!result.ok) return result.errors?.[0]?.message ?? result.message;
    await loadDatasets(projectId);
    setDatasetId(result.data.id);
    return null;
  }

  async function removeProject(project: Project) {
    if (!window.confirm(`¿Borrar el proyecto «${project.name}»?`)) return;
    const result = await window.voiceLab.projects.remove(project.id);
    if (!result.ok) setError(result.message);
    else await loadProjects();
  }

  async function removeDataset(dataset: Dataset) {
    if (!window.confirm(`¿Borrar el dataset «${dataset.name}»?`)) return;
    const result = await window.voiceLab.datasets.remove(dataset.id);
    if (!result.ok) setError(result.message);
    else if (projectId) await loadDatasets(projectId);
  }

  const project = projects.find((item) => item.id === projectId);
  const dataset = datasets.find((item) => item.id === datasetId);

  return (
    <div className="projects-layout">
      <aside className="projects-sidebar">
        <Card className="list-card">
          <h2>Proyectos</h2>
          <NameForm
            label="Crear proyecto"
            placeholder="Nombre del proyecto"
            onSubmit={createProject}
          />
          {loaded && projects.length === 0 && !error && (
            <p className="list-empty">Crea tu primer proyecto de voz.</p>
          )}
          <ul className="select-list">
            {projects.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className={`select-item ${item.id === projectId ? 'active' : ''}`}
                  aria-pressed={item.id === projectId}
                  onClick={() => setProjectId(item.id)}
                >
                  {item.name}
                </button>
              </li>
            ))}
          </ul>
        </Card>
        <RecordingTips />
      </aside>

      <section className="projects-main">
        {error && <ErrorState message={error} />}
        {!loaded ? (
          <p className="job-status-text">Cargando proyectos…</p>
        ) : !project && error ? null : !project ? (
          <Card className="section-empty-card">
            <EmptyState
              title="Aún no hay proyectos"
              description="Crea un proyecto para organizar las grabaciones de una voz."
            />
          </Card>
        ) : (
          <>
            <Card className="list-card">
              <div className="card-heading">
                <div>
                  <h2>{project.name}</h2>
                  <p>Cada dataset es una colección de grabaciones para entrenar.</p>
                </div>
                <Button variant="quiet" onClick={() => void removeProject(project)}>
                  Borrar proyecto
                </Button>
              </div>
              <NameForm
                label="Crear dataset"
                placeholder="Nombre del dataset"
                onSubmit={createDataset}
              />
              <div className="dataset-tabs" role="tablist" aria-label="Datasets">
                {datasets.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    aria-selected={item.id === datasetId}
                    className={`dataset-tab ${item.id === datasetId ? 'active' : ''}`}
                    onClick={() => setDatasetId(item.id)}
                  >
                    {item.name}
                    <small>{formatDuration(item.total_duration_seconds)}</small>
                  </button>
                ))}
              </div>
              {datasets.length === 0 && (
                <p className="list-empty">Crea un dataset para importar grabaciones.</p>
              )}
              {dataset && (
                <Button variant="quiet" onClick={() => void removeDataset(dataset)}>
                  Borrar dataset «{dataset.name}»
                </Button>
              )}
            </Card>
            {dataset && (
              <DatasetWorkspace
                key={dataset.id}
                dataset={dataset}
                onChanged={() => projectId && void loadDatasets(projectId)}
              />
            )}
          </>
        )}
      </section>
    </div>
  );
}
