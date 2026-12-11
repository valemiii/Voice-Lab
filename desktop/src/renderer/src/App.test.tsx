import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Job } from '../../shared/voice-lab-api';
import App from './App';
import { JobIndicator } from './components';

describe('navegación de Voice Lab', () => {
  beforeEach(() => {
    Object.defineProperty(window, 'voiceLab', {
      configurable: true,
      value: {
        getAppVersion: vi.fn().mockResolvedValue('0.1.0'),
        getAiServiceStatus: vi.fn().mockResolvedValue({
          state: 'available',
          message: 'Servicio de IA disponible',
        }),
        onAiServiceStatus: vi.fn(() => () => undefined),
        settings: {
          getStorage: vi.fn().mockResolvedValue({
            dataDir: 'C:\Datos\VoiceLab',
            isDefault: true,
            locked: false,
            tempBytes: 2048,
            freeBytes: 50 * 1024 ** 3,
            lowSpace: false,
          }),
          chooseDataDir: vi.fn(),
          resetDataDir: vi.fn(),
          cleanupTemp: vi.fn(),
          getSystemStatus: vi.fn().mockResolvedValue({ ok: true, data: { components: [] } }),
        },
        presets: { list: vi.fn().mockResolvedValue({ ok: true, data: [] }) },
        projects: { list: vi.fn().mockResolvedValue({ ok: true, data: [] }) },
        datasets: { list: vi.fn().mockResolvedValue({ ok: true, data: [] }) },
        models: { list: vi.fn().mockResolvedValue({ ok: true, data: [] }) },
        compute: { info: vi.fn().mockReturnValue(new Promise(() => undefined)) },
        conversions: {
          list: vi.fn().mockResolvedValue({ ok: true, data: [] }),
          capabilities: vi.fn().mockResolvedValue({ ok: false, status: 503, message: 'x' }),
        },
        tts: {
          list: vi.fn().mockResolvedValue({ ok: true, data: [] }),
          voices: vi.fn().mockResolvedValue({ ok: false, status: 503, message: 'x' }),
        },
        jobs: {
          list: vi.fn().mockResolvedValue({ ok: true, data: [] }),
          get: vi.fn(),
          cancel: vi.fn(),
          startTest: vi.fn(),
        },
      },
    });
  });

  afterEach(() => {
    cleanup();
  });

  it('navega por todas las secciones', async () => {
    const user = userEvent.setup();
    render(<App />);

    for (const section of [
      'Mis proyectos de voz',
      'Entrenamiento',
      'Mis modelos',
      'Texto a voz',
      'Convertir audio',
      'Historial',
      'Configuración',
    ]) {
      await user.click(screen.getByRole('button', { name: section }));
      expect(screen.getByRole('heading', { name: section })).toBeTruthy();
    }

    expect(screen.getByRole('heading', { name: 'Carpeta de datos' })).toBeTruthy();
  });

  it('vuelve a Inicio desde la marca de la aplicacion', async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole('button', { name: 'Entrenamiento' }));
    await user.click(screen.getByRole('link', { name: 'Voice Lab, ir a Inicio' }));

    expect(screen.getByRole('heading', { name: 'Inicio' })).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Tu voz. Tu modelo. En tu equipo.' })).toBeTruthy();
  });

  it('no muestra un porcentaje inventado para un trabajo indeterminado', () => {
    const { rerender } = render(<JobIndicator status="running" progress={null} />);

    expect(screen.getByRole('status').textContent).toContain('En curso');
    expect(screen.queryByRole('progressbar')).toBeNull();

    rerender(<JobIndicator status="running" progress={Number.NaN} />);
    expect(screen.queryByRole('progressbar')).toBeNull();
  });

  it('muestra la carpeta de datos y permite cambiarla', async () => {
    const user = userEvent.setup();
    const chosen = {
      dataDir: 'D:\VoiceLabDatos',
      isDefault: false,
      locked: false,
      tempBytes: 0,
      freeBytes: 50 * 1024 ** 3,
      lowSpace: false,
    };
    vi.mocked(window.voiceLab.settings.chooseDataDir).mockResolvedValue({ ok: true, data: chosen });
    render(<App />);

    await user.click(screen.getByRole('button', { name: 'Configuración' }));
    expect(await screen.findByText('C:\Datos\VoiceLab')).toBeTruthy();
    expect(screen.getByText('2.0 KB')).toBeTruthy();
    const reset = screen.getByRole('button', { name: 'Usar carpeta predeterminada' });
    expect((reset as HTMLButtonElement).disabled).toBe(true);

    await user.click(screen.getByRole('button', { name: 'Cambiar carpeta…' }));

    expect(await screen.findByText('D:\VoiceLabDatos')).toBeTruthy();
    expect(screen.getByRole('status').textContent).toContain('Carpeta actualizada');
    expect((reset as HTMLButtonElement).disabled).toBe(false);
  });

  it('muestra el motivo si la carpeta elegida no es válida', async () => {
    const user = userEvent.setup();
    vi.mocked(window.voiceLab.settings.chooseDataDir).mockResolvedValue({
      ok: false,
      status: 400,
      message: 'La carpeta de datos no puede estar dentro de la carpeta del programa.',
    });
    render(<App />);

    await user.click(screen.getByRole('button', { name: 'Configuración' }));
    await user.click(await screen.findByRole('button', { name: 'Cambiar carpeta…' }));

    expect((await screen.findByRole('alert')).textContent).toContain('dentro de la carpeta');
    expect(screen.getByText('C:\Datos\VoiceLab')).toBeTruthy();
  });

  it('retoma el trabajo de prueba al volver a Configuración', async () => {
    const user = userEvent.setup();
    const running: Job = {
      id: '3f2b8c1e-5d4a-4e6f-9a1b-2c3d4e5f6a7b',
      type: 'sleep',
      status: 'running',
      progress: 50,
      current_stage: 'Esperando',
      message: null,
      error_code: null,
      error_message: null,
      created_at: '2026-11-28T10:00:00',
      started_at: '2026-11-28T10:00:01',
      finished_at: null,
    };
    vi.mocked(window.voiceLab.jobs.startTest).mockResolvedValue({ ok: true, data: running });
    vi.mocked(window.voiceLab.jobs.get).mockResolvedValue({ ok: true, data: running });
    render(<App />);

    await user.click(screen.getByRole('button', { name: 'Configuración' }));
    await user.click(screen.getByRole('button', { name: 'Iniciar trabajo de prueba' }));
    expect(await screen.findByText('50 %')).toBeTruthy();

    await user.click(screen.getByRole('button', { name: 'Historial' }));
    expect(screen.queryByText('50 %')).toBeNull();
    vi.mocked(window.voiceLab.jobs.list).mockResolvedValue({ ok: true, data: [running] });
    await user.click(screen.getByRole('button', { name: 'Configuración' }));

    expect(await screen.findByText('50 %')).toBeTruthy();
    const start = screen.getByRole('button', { name: 'Iniciar trabajo de prueba' });
    expect((start as HTMLButtonElement).disabled).toBe(true);
  });

  it('sigue mostrando el último trabajo cancelado al volver', async () => {
    const user = userEvent.setup();
    const cancelled: Job = {
      id: '3f2b8c1e-5d4a-4e6f-9a1b-2c3d4e5f6a7b',
      type: 'sleep',
      status: 'cancelled',
      progress: 40,
      current_stage: 'Esperando',
      message: 'Cancelado por la usuaria',
      error_code: null,
      error_message: null,
      created_at: '2026-11-28T10:00:00',
      started_at: '2026-11-28T10:00:01',
      finished_at: '2026-11-28T10:00:05',
    };
    vi.mocked(window.voiceLab.jobs.list).mockResolvedValue({ ok: true, data: [cancelled] });
    vi.mocked(window.voiceLab.jobs.get).mockResolvedValue({ ok: true, data: cancelled });
    render(<App />);

    await user.click(screen.getByRole('button', { name: 'Configuración' }));

    expect(await screen.findByText('Cancelado por la usuaria')).toBeTruthy();
    expect(screen.getByText('Cancelado')).toBeTruthy();
    const start = screen.getByRole('button', { name: 'Iniciar trabajo de prueba' });
    expect((start as HTMLButtonElement).disabled).toBe(false);
  });
  it('espera al servicio antes de cargar una sección y luego la carga sola', async () => {
    const user = userEvent.setup();
    let notify: (status: { state: string; message: string }) => void = () => undefined;
    const api = window.voiceLab as unknown as Record<string, unknown> & {
      models: { list: ReturnType<typeof vi.fn> };
      tts: Record<string, ReturnType<typeof vi.fn>>;
    };
    api.getAiServiceStatus = vi
      .fn()
      .mockResolvedValue({ state: 'starting', message: 'Iniciando servicio…' });
    api.onAiServiceStatus = vi.fn((callback: typeof notify) => {
      notify = callback;
      return () => undefined;
    });
    api.models.list.mockResolvedValue({
      ok: true,
      data: [{ id: '11111111-1111-4111-8111-111111111111', name: 'Ashley v2', status: 'ready' }],
    });
    render(<App />);
    await user.click(screen.getByRole('button', { name: /Texto a voz/ }));
    expect(await screen.findByText('Esperando al servicio de IA…')).toBeTruthy();
    expect(api.models.list).not.toHaveBeenCalled();

    act(() => notify({ state: 'available', message: 'Servicio de IA disponible' }));
    expect(await screen.findByRole('option', { name: 'Ashley v2' })).toBeTruthy();
    expect(screen.queryByText('Esperando al servicio de IA…')).toBeNull();
  });

  it('avisa si queda poco espacio en el disco', async () => {
    vi.mocked(window.voiceLab.settings.getStorage).mockResolvedValue({
      dataDir: 'C:/Datos',
      isDefault: true,
      locked: false,
      tempBytes: 0,
      freeBytes: 2 * 1024 ** 3,
      lowSpace: true,
    });
    render(<App />);
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('Queda poco espacio en el disco: 2 GB');
  });

  it('lleva el foco al título al cambiar de sección', async () => {
    const user = userEvent.setup();
    render(<App />);
    expect(document.activeElement).toBe(document.body);
    await user.click(screen.getByRole('button', { name: 'Historial' }));
    expect(document.activeElement).toBe(screen.getByRole('heading', { name: 'Historial' }));
  });
});
