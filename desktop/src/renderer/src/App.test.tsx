import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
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
          }),
          chooseDataDir: vi.fn(),
          resetDataDir: vi.fn(),
          cleanupTemp: vi.fn(),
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
});
