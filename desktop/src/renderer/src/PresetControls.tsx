import { useEffect, useState } from 'react';
import type { ConversionParams, ConversionPreset } from '../../shared/voice-lab-api';
import { Button, ErrorState } from './components';

const KEYS = ['pitch', 'f0_method', 'index_rate', 'protect', 'volume_envelope'] as const;

function sameParams(a: ConversionParams, b: ConversionParams): boolean {
  return KEYS.every((key) => a[key] === b[key]);
}

function sameName(a: string, b: string): boolean {
  return a.trim().toLocaleLowerCase('es') === b.trim().toLocaleLowerCase('es');
}

/** Paso 21: perfiles de ajustes de conversión, compartidos por «Convertir audio» y «Texto a voz». */
export function PresetControls({
  params,
  disabled,
  onApply,
}: {
  params: ConversionParams;
  disabled: boolean;
  onApply: (params: ConversionParams) => void;
}) {
  const [presets, setPresets] = useState<ConversionPreset[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    void (async () => {
      const result = await window.voiceLab.presets.list();
      if (result.ok) setPresets(result.data);
      else setError(result.message);
    })();
  }, []);

  const selected = presets.find((preset) => preset.id === selectedId);
  const locked = disabled || busy;

  function choose(id: string) {
    setSelectedId(id);
    setNotice('');
    setError('');
    const preset = presets.find((item) => item.id === id);
    setName(preset?.name ?? '');
    if (preset) onApply(preset.parameters);
  }

  async function save() {
    const existing = presets.find((preset) => sameName(preset.name, name));
    if (
      existing &&
      !window.confirm(
        `Ya existe el perfil «${existing.name}». ¿Cambiarlo por los ajustes actuales?`,
      )
    ) {
      return;
    }
    setBusy(true);
    setError('');
    setNotice('');
    const result = await window.voiceLab.presets.save({ name: name.trim(), parameters: params });
    setBusy(false);
    if (!result.ok) {
      setError(result.errors?.[0]?.message ?? result.message);
      return;
    }
    setPresets((current) =>
      [...current.filter((preset) => preset.id !== result.data.id), result.data].sort((a, b) =>
        a.name.localeCompare(b.name, 'es'),
      ),
    );
    setSelectedId(result.data.id);
    setName(result.data.name);
    setNotice(`Perfil «${result.data.name}» guardado.`);
  }

  async function remove() {
    if (!selected || !window.confirm(`¿Borrar el perfil «${selected.name}»?`)) return;
    setBusy(true);
    setError('');
    setNotice('');
    const result = await window.voiceLab.presets.remove(selected.id);
    setBusy(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setPresets((current) => current.filter((preset) => preset.id !== selected.id));
    setSelectedId('');
    setName('');
    setNotice('Perfil borrado.');
  }

  return (
    <div className="preset-controls" role="group" aria-label="Perfiles de ajustes">
      <div className="prepare-controls">
        <label>
          Perfil{' '}
          <select
            className="text-input"
            aria-label="Perfil de ajustes"
            value={selectedId}
            disabled={locked}
            onChange={(event) => choose(event.target.value)}
          >
            <option value="">{presets.length === 0 ? 'Aún no hay perfiles' : 'Sin perfil'}</option>
            {presets.map((preset) => (
              <option key={preset.id} value={preset.id}>
                {preset.name}
              </option>
            ))}
          </select>
        </label>
        <input
          className="text-input"
          type="text"
          aria-label="Nombre del perfil"
          placeholder="Nombre del perfil"
          maxLength={120}
          value={name}
          disabled={locked}
          onChange={(event) => setName(event.target.value)}
        />
        <Button disabled={locked || name.trim() === ''} onClick={() => void save()}>
          Guardar perfil
        </Button>
        {selected && (
          <Button variant="quiet" disabled={locked} onClick={() => void remove()}>
            Borrar perfil
          </Button>
        )}
      </div>
      {selected && !sameParams(selected.parameters, params) && (
        <p className="prepare-hint">
          Has cambiado ajustes de «{selected.name}». Pulsa «Guardar perfil» si quieres conservarlos.
        </p>
      )}
      {error && <ErrorState message={error} />}
      {notice && (
        <p className="settings-notice" role="status">
          {notice}
        </p>
      )}
    </div>
  );
}
