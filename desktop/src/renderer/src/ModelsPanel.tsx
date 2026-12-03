import { useCallback, useEffect, useState } from 'react';
import type { VoiceModel } from '../../shared/voice-lab-api';
import { Button, Card, EmptyState, ErrorState } from './components';
import { JobStatus } from './JobStatus';
import { formatBytes } from './TrainingPanel';

const STATUS_LABELS: Record<VoiceModel['status'], string> = {
  processing: 'Procesando',
  ready: 'Listo',
  invalid: 'No válido',
};

function modelSize(model: VoiceModel): number | null {
  const files = model.metadata?.files;
  if (!files) return null;
  return Object.values(files).reduce((total, file) => total + file.size_bytes, 0);
}

function ModelDetails({ model }: { model: VoiceModel }) {
  const info = model.metadata?.applio;
  const size = modelSize(model);
  return (
    <ul className="training-summary">
      <li>
        <strong>Motor:</strong> Applio {model.engine_version} (RVC)
        {model.metadata ? `, entrenado en ${model.metadata.training.device.toUpperCase()}` : ''}
      </li>
      {info && (
        <li>
          <strong>Modelo:</strong> {info.epochs} épocas, {info.steps} pasos,{' '}
          {info.sample_rate ? `${info.sample_rate / 1000} kHz` : 'frecuencia desconocida'},{' '}
          {info.vocoder}, {info.embedder}
          {info.dataset_length ? ` · ${info.dataset_length} de voz` : ''}
        </li>
      )}
      {size !== null && (
        <li>
          <strong>Archivos:</strong> modelo e índice, {formatBytes(size)}
        </li>
      )}
    </ul>
  );
}

/** Paso 16: modelos exportados (models/<id>/), comprobarlos y borrarlos. */
export function ModelsPanel() {
  const [models, setModels] = useState<VoiceModel[] | null>(null);
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState('');

  const refresh = useCallback(async () => {
    const result = await window.voiceLab.models.list();
    if (result.ok) {
      setModels(result.data);
    } else {
      setError(result.message);
      setModels((current) => current ?? []);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function verify(model: VoiceModel) {
    setBusyId(model.id);
    setError('');
    const result = await window.voiceLab.models.verify(model.id);
    setBusyId('');
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setModels(
      (current) => current?.map((item) => (item.id === model.id ? result.data : item)) ?? null,
    );
  }

  async function remove(model: VoiceModel) {
    if (
      !window.confirm(
        `¿Borrar el modelo «${model.name}»? Se borran sus archivos de «Mis modelos»; el entrenamiento del que salió no se toca.`,
      )
    ) {
      return;
    }
    setBusyId(model.id);
    setError('');
    const result = await window.voiceLab.models.remove(model.id);
    setBusyId('');
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setModels((current) => current?.filter((item) => item.id !== model.id) ?? null);
  }

  if (models === null) return <p className="job-status-text">Cargando modelos…</p>;
  if (models.length === 0) {
    return (
      <Card className="section-empty-card">
        {error && <ErrorState message={error} />}
        <EmptyState
          title="Aún no hay modelos"
          description="Cuando termine un entrenamiento, pulsa «Exportar a Mis modelos» en la sección Entrenamiento."
        />
      </Card>
    );
  }

  return (
    <div className="models-list">
      {error && <ErrorState message={error} />}
      {models.map((model) => (
        <Card key={model.id} className="prepare-card">
          <div className="model-header">
            <h2>{model.name}</h2>
            <span className={`model-status model-status-${model.status}`}>
              {STATUS_LABELS[model.status]}
            </span>
          </div>
          <p className="prepare-hint">
            Exportado el {new Date(model.created_at).toLocaleString('es')}
          </p>
          <ModelDetails model={model} />
          {model.status === 'invalid' && model.problem && <ErrorState message={model.problem} />}
          {model.status === 'processing' && model.job && (
            <JobStatus
              key={model.job.id}
              jobId={model.job.id}
              initialJob={model.job}
              onFinished={() => void refresh()}
            />
          )}
          <div className="prepare-controls">
            <Button
              disabled={model.status === 'processing' || busyId === model.id}
              onClick={() => void verify(model)}
            >
              Comprobar modelo
            </Button>
            <Button
              variant="quiet"
              disabled={model.status === 'processing' || busyId === model.id}
              onClick={() => void remove(model)}
            >
              Borrar
            </Button>
          </div>
          <p className="prepare-hint">
            «Comprobar» verifica que los archivos no cambiaron y que Applio puede leer el modelo.
            Para escucharlo con tu voz hará falta «Convertir audio», que todavía no está listo.
          </p>
        </Card>
      ))}
    </div>
  );
}
