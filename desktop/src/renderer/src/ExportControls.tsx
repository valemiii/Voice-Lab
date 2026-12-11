import { useState } from 'react';
import type { ExportFormat } from '../../shared/voice-lab-api';
import { Button, ErrorState } from './components';

const FORMATS: { value: ExportFormat; label: string }[] = [
  { value: 'mp3', label: 'MP3 (ocupa poco)' },
  { value: 'wav', label: 'WAV (sin pérdida)' },
  { value: 'flac', label: 'FLAC (sin pérdida, más pequeño)' },
];

/** Paso 21: guardar una copia del resultado con el nombre, la carpeta y el formato elegidos. */
export function ExportControls({ kind, id }: { kind: 'conversion' | 'tts'; id: string }) {
  const [format, setFormat] = useState<ExportFormat>('mp3');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState('');

  async function save() {
    setBusy(true);
    setError('');
    setSaved('');
    try {
      const api = kind === 'conversion' ? window.voiceLab.conversions : window.voiceLab.tts;
      const result = await api.exportResult(id, format);
      if (result === null) return; // canceló el diálogo
      if (result.ok) setSaved(result.data.path);
      else setError(result.message);
    } catch {
      setError('No se pudo guardar el audio.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="export-controls">
      <div className="prepare-controls">
        <label>
          Formato{' '}
          <select
            className="text-input"
            aria-label="Formato para guardar"
            value={format}
            disabled={busy}
            onChange={(event) => setFormat(event.target.value as ExportFormat)}
          >
            {FORMATS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <Button disabled={busy} onClick={() => void save()}>
          {busy ? 'Guardando…' : 'Guardar como…'}
        </Button>
      </div>
      {error && <ErrorState message={error} />}
      {saved && (
        <p className="settings-notice" role="status">
          Guardado en {saved}
        </p>
      )}
    </div>
  );
}
