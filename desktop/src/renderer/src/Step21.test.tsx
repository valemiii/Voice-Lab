import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ConversionParams, VoiceLabApi } from '../../shared/voice-lab-api';
import { ExportControls } from './ExportControls';
import { HomePanel } from './HomePanel';
import { PresetControls } from './PresetControls';

const ID = '11111111-1111-4111-8111-111111111111';
const BASE: ConversionParams = {
  pitch: 0,
  f0_method: 'rmvpe',
  index_rate: 0.3,
  protect: 0.33,
  volume_envelope: 1,
};
const ok = <T,>(data: T) => vi.fn().mockResolvedValue({ ok: true, data });

function mockApi(value: unknown) {
  Object.defineProperty(window, 'voiceLab', { configurable: true, value });
  return value as VoiceLabApi;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Guardar como', () => {
  it('guarda en el formato elegido y dice dónde', async () => {
    const user = userEvent.setup();
    const exportResult = ok({ path: 'D:/Audios/final.flac', size_bytes: 10 });
    mockApi({ conversions: { exportResult } });
    render(<ExportControls kind="conversion" id={ID} />);
    await user.selectOptions(screen.getByLabelText('Formato para guardar'), 'flac');
    await user.click(screen.getByRole('button', { name: 'Guardar como…' }));
    expect(exportResult).toHaveBeenCalledWith(ID, 'flac');
    expect((await screen.findByRole('status')).textContent).toContain('D:/Audios/final.flac');
  });

  it('cancelar no muestra nada y un fallo muestra el motivo', async () => {
    const user = userEvent.setup();
    const exportResult = vi
      .fn()
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce({ ok: false, status: 409, message: 'Ya existe «a.mp3».' });
    mockApi({ tts: { exportResult } });
    render(<ExportControls kind="tts" id={ID} />);
    await user.click(screen.getByRole('button', { name: 'Guardar como…' }));
    expect(screen.queryByRole('status')).toBeNull();
    expect(screen.queryByRole('alert')).toBeNull();
    await user.click(await screen.findByRole('button', { name: 'Guardar como…' }));
    expect((await screen.findByRole('alert')).textContent).toContain('Ya existe');
  });
});

describe('Perfiles de ajustes', () => {
  const preset = { id: ID, name: 'Joseph', parameters: { ...BASE, pitch: -5, index_rate: 0.75 } };

  function Host() {
    const [params, setParams] = useState(BASE);
    return (
      <>
        <output data-testid="params">{JSON.stringify(params)}</output>
        <button onClick={() => setParams({ ...params, pitch: 2 })}>cambiar</button>
        <PresetControls params={params} disabled={false} onApply={setParams} />
      </>
    );
  }

  it('aplica un perfil y avisa si luego se cambian ajustes', async () => {
    const user = userEvent.setup();
    mockApi({ presets: { list: ok([preset]) } });
    render(<Host />);
    await screen.findByRole('option', { name: 'Joseph' });
    await user.selectOptions(screen.getByLabelText('Perfil de ajustes'), ID);
    expect(JSON.parse(screen.getByTestId('params').textContent ?? '')).toEqual(preset.parameters);
    expect(screen.queryByText(/Has cambiado ajustes/)).toBeNull();
    await user.click(screen.getByText('cambiar'));
    expect(screen.getByText(/Has cambiado ajustes/)).toBeTruthy();
  });

  it('guarda uno nuevo, pide permiso para sustituir y borra', async () => {
    const user = userEvent.setup();
    const save = ok({ id: ID, name: 'Joseph', parameters: BASE });
    const remove = ok(null);
    mockApi({ presets: { list: ok([]), save, remove } });
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<Host />);
    await user.type(screen.getByLabelText('Nombre del perfil'), ' Joseph ');
    await user.click(screen.getByRole('button', { name: 'Guardar perfil' }));
    expect(save).toHaveBeenCalledWith({ name: 'Joseph', parameters: BASE });
    expect(confirm).not.toHaveBeenCalled();
    expect(await screen.findByText('Perfil «Joseph» guardado.')).toBeTruthy();

    await user.click(screen.getByRole('button', { name: 'Guardar perfil' }));
    expect(confirm).toHaveBeenCalledOnce();
    expect(save).toHaveBeenCalledOnce();

    confirm.mockReturnValue(true);
    await user.click(screen.getByRole('button', { name: 'Borrar perfil' }));
    expect(remove).toHaveBeenCalledWith(ID);
    expect(await screen.findByText('Perfil borrado.')).toBeTruthy();
  });
});

describe('Inicio', () => {
  const job = (status: string) => ({ id: ID, status, progress: null });
  const api = () => ({
    models: {
      list: ok([
        { id: 'a', name: 'Viejo', status: 'ready', created_at: '2026-12-01T10:00:00' },
        { id: 'b', name: 'Joseph v2', status: 'ready', created_at: '2026-12-10T10:00:00' },
        { id: 'c', name: 'Roto', status: 'invalid', created_at: '2026-12-11T10:00:00' },
      ]),
    },
    conversions: {
      list: ok([
        {
          id: 'c1',
          original_name: 'cancion.mp3',
          model_name: 'Joseph v2',
          created_at: '2026-12-10T10:00:00',
          job: job('succeeded'),
        },
      ]),
    },
    tts: {
      list: ok([
        {
          id: 't1',
          text: 'Hola',
          model_name: null,
          created_at: '2026-12-10T11:00:00',
          job: job('failed'),
        },
      ]),
    },
    compute: { info: ok({ backends: [{ id: 'cpu', label: 'CPU' }], selected: 'cpu' }) },
    settings: {
      getSystemStatus: ok({
        components: [
          { id: 'ffmpeg', label: 'FFmpeg', ok: true, detail: null },
          { id: 'piper', label: 'Piper', ok: false, detail: 'Falta instalar Piper.' },
        ],
      }),
    },
  });

  it('muestra el último modelo listo, los últimos audios y el estado real', async () => {
    mockApi(api());
    const navigate = vi.fn();
    render(
      <HomePanel
        serviceStatus={{ state: 'available', message: 'Servicio de IA disponible' }}
        appVersion="0.1.0"
        onNavigate={navigate}
      />,
    );
    expect(await screen.findByText('Joseph v2')).toBeTruthy();
    const items = (await screen.findByRole('list', { name: 'Últimos audios' })).children;
    expect(items[0]?.textContent).toContain('Hola');
    expect(items[0]?.textContent).toContain('Falló');
    expect(items[1]?.textContent).toContain('cancion.mp3');
    expect(await screen.findByText('Falta instalar Piper.')).toBeTruthy();
    expect(await screen.findByText('CPU')).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: /Ver historial/ }));
    expect(navigate).toHaveBeenCalledWith('history');
  });

  it('no consulta nada hasta que el servicio está disponible', () => {
    const value = api();
    mockApi(value);
    render(
      <HomePanel
        serviceStatus={{ state: 'starting', message: 'Iniciando…' }}
        appVersion=""
        onNavigate={vi.fn()}
      />,
    );
    expect(screen.getAllByText('Esperando al servicio de IA…').length).toBe(2);
    expect(value.models.list).not.toHaveBeenCalled();
    expect(value.conversions.list).not.toHaveBeenCalled();
  });
});
