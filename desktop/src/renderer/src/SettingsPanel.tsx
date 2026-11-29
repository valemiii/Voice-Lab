import { useCallback, useEffect, useState } from 'react';
import type { ApiResult, StorageSettings } from '../../shared/voice-lab-api';
import { Button, Card, ErrorState } from './components';

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

export function SettingsPanel() {
  const [storage, setStorage] = useState<StorageSettings | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const refresh = useCallback(async () => {
    try {
      setStorage(await window.voiceLab.settings.getStorage());
    } catch {
      setError('No se pudo leer la configuración de almacenamiento.');
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function run<T>(
    action: () => Promise<ApiResult<T> | null>,
    onSuccess: (data: T) => void,
  ): Promise<void> {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const result = await action();
      if (result === null) return;
      if (result.ok) onSuccess(result.data);
      else setError(result.message);
    } catch {
      setError('La operación no se pudo completar.');
    } finally {
      setBusy(false);
    }
  }

  const applied = (data: StorageSettings) => {
    setStorage(data);
    setNotice('Carpeta actualizada. El servicio local se reinició con la nueva ubicación.');
  };

  return (
    <Card className="settings-card">
      <div className="card-heading">
        <div>
          <h2>Carpeta de datos</h2>
          <p>
            Aquí se guardan tus grabaciones, modelos, resultados y la base de datos. Está fuera de
            la carpeta del programa.
          </p>
        </div>
      </div>

      {error && <ErrorState message={error} />}
      {notice && (
        <p className="settings-notice" role="status">
          {notice}
        </p>
      )}

      <dl className="settings-list">
        <div>
          <dt>Ubicación</dt>
          <dd className="settings-path">{storage ? storage.dataDir : 'Consultando…'}</dd>
        </div>
        <div>
          <dt>Archivos temporales</dt>
          <dd>
            {storage === null || storage.tempBytes === null
              ? 'Disponible cuando el servicio local esté activo'
              : formatBytes(storage.tempBytes)}
          </dd>
        </div>
      </dl>

      {storage?.locked && (
        <p className="settings-hint">
          La carpeta está fijada por la variable de entorno VOICELAB_DATA_DIR.
        </p>
      )}

      <div className="settings-actions">
        <Button
          variant="primary"
          disabled={busy || !storage || storage.locked}
          onClick={() => void run(() => window.voiceLab.settings.chooseDataDir(), applied)}
        >
          Cambiar carpeta…
        </Button>
        <Button
          disabled={busy || !storage || storage.locked || storage.isDefault}
          onClick={() => void run(() => window.voiceLab.settings.resetDataDir(), applied)}
        >
          Usar carpeta predeterminada
        </Button>
        <Button
          variant="quiet"
          disabled={busy || storage?.tempBytes === null || storage?.tempBytes === undefined}
          onClick={() =>
            void run(
              () => window.voiceLab.settings.cleanupTemp(),
              ({ removed }) => {
                setNotice(
                  removed === 0
                    ? 'No había archivos temporales.'
                    : `Se eliminaron ${removed} elementos temporales.`,
                );
                void refresh();
              },
            )
          }
        >
          Limpiar temporales
        </Button>
      </div>

      <p className="settings-hint">
        Cambiar de carpeta no mueve ni borra los datos de la anterior. Limpiar temporales solo
        afecta a la subcarpeta temp; tus grabaciones, modelos y resultados no se tocan.
      </p>
    </Card>
  );
}
