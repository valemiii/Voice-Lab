import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Job } from '../../shared/voice-lab-api';
import { JOB_POLL_MS, JobStatus } from './JobStatus';

const ID = '3f2b8c1e-5d4a-4e6f-9a1b-2c3d4e5f6a7b';

function job(overrides: Partial<Job>): Job {
  return {
    id: ID,
    type: 'sleep',
    status: 'running',
    progress: null,
    current_stage: null,
    message: null,
    error_code: null,
    error_message: null,
    created_at: '2026-11-28T10:00:00',
    started_at: '2026-11-28T10:00:01',
    finished_at: null,
    ...overrides,
  };
}

const get = vi.fn();
const cancel = vi.fn();

async function flush() {
  await act(async () => {
    await Promise.resolve();
  });
}

async function tick() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(JOB_POLL_MS);
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  Object.defineProperty(window, 'voiceLab', {
    configurable: true,
    value: { jobs: { get, cancel } },
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  get.mockReset();
  cancel.mockReset();
});

describe('JobStatus', () => {
  it('consulta cada segundo y se detiene al terminar', async () => {
    const onFinished = vi.fn();
    get
      .mockResolvedValueOnce({
        ok: true,
        data: job({ progress: 25, current_stage: 'Esperando' }),
      })
      .mockResolvedValueOnce({ ok: true, data: job({ progress: 75 }) })
      .mockResolvedValueOnce({
        ok: true,
        data: job({ status: 'succeeded', progress: 100, message: 'Completado' }),
      });

    render(<JobStatus jobId={ID} onFinished={onFinished} />);
    await flush();
    expect(screen.getByText('25 %')).toBeTruthy();
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('25');

    await tick();
    expect(screen.getByText('75 %')).toBeTruthy();

    await tick();
    expect(screen.getByText('Completado', { selector: 'span' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Cancelar' })).toBeNull();
    expect(onFinished).toHaveBeenCalledTimes(1);

    await tick();
    await tick();
    expect(get).toHaveBeenCalledTimes(3);
  });

  it('no inventa un porcentaje si el progreso es indeterminado', async () => {
    get.mockResolvedValue({ ok: true, data: job({ progress: null, message: 'Preparando' }) });
    render(<JobStatus jobId={ID} />);
    await flush();
    expect(screen.queryByRole('progressbar')).toBeNull();
    expect(screen.queryByText(/%/)).toBeNull();
    expect(screen.getByText('Preparando')).toBeTruthy();
  });

  it('cancela el trabajo', async () => {
    get.mockResolvedValue({ ok: true, data: job({ progress: 10 }) });
    cancel.mockResolvedValue({
      ok: true,
      data: job({ status: 'cancelled', progress: 10, message: 'Cancelado por la usuaria' }),
    });
    render(<JobStatus jobId={ID} />);
    await flush();

    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    await flush();

    expect(cancel).toHaveBeenCalledWith(ID);
    expect(screen.getByText('Cancelado por la usuaria')).toBeTruthy();
  });

  it('muestra el error de un trabajo fallido', async () => {
    get.mockResolvedValue({
      ok: true,
      data: job({ status: 'failed', error_message: 'Fallo simulado del trabajo de prueba' }),
    });
    render(<JobStatus jobId={ID} />);
    await flush();
    expect(screen.getByText('Fallo simulado del trabajo de prueba')).toBeTruthy();
    expect(screen.getByText('Fallido')).toBeTruthy();
  });

  it('sigue consultando si el servicio no responde un momento', async () => {
    get
      .mockResolvedValueOnce({
        ok: false,
        status: 503,
        message: 'No se pudo contactar el servicio local.',
      })
      .mockResolvedValueOnce({ ok: true, data: job({ progress: 50 }) });
    render(<JobStatus jobId={ID} />);
    await flush();
    expect(screen.getByRole('alert').textContent).toContain('No se pudo contactar');

    await tick();
    expect(screen.getByText('50 %')).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });
});
