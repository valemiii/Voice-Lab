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

    expect(screen.getByRole('heading', { name: 'Configuración en preparación' })).toBeTruthy();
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
});
