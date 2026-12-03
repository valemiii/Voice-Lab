import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ComputeInfo, Job } from '../../shared/voice-lab-api';
import { ComputeCard } from './ComputeCard';

function job(overrides: Partial<Job> = {}): Job {
  return {
    id: '22222222-2222-4222-8222-222222222222',
    type: 'hardware_diagnostics',
    status: 'succeeded',
    progress: 100,
    current_stage: 'Terminado',
    message: null,
    error_code: null,
    error_message: null,
    created_at: '',
    started_at: null,
    finished_at: null,
    ...overrides,
  };
}

function info(overrides: Partial<ComputeInfo> = {}): ComputeInfo {
  return {
    hardware: {
      os: 'Windows 11',
      cpu: 'AMD Ryzen 5 5500U with Radeon Graphics',
      logical_cpus: 12,
      ram_bytes: 14_870_306_816,
      gpus: [
        {
          name: 'AMD Radeon(TM) Graphics',
          vendor: 'amd',
          driver: '31.0.21024.2004',
          reported_memory_bytes: 2_147_483_648,
          pci_id: '1002:164C',
          architecture: 'gfx90c',
        },
      ],
      applio_torch: 'PyTorch 2.11.0+cpu sin soporte de GPU: Applio usa la CPU',
    },
    backends: [
      { id: 'cpu', label: 'CPU (procesador)', state: 'available', detail: 'Siempre disponible.' },
      {
        id: 'amd_gpu',
        label: 'GPU AMD (ROCm / ZLUDA)',
        state: 'unsupported',
        detail: 'GPU Vega integrada (gfx90c) sin soporte oficial.',
      },
      {
        id: 'directml',
        label: 'DirectML',
        state: 'unsupported',
        detail: 'Applio 3.7.2 no usa DirectML.',
      },
    ],
    selected: 'cpu',
    report: null,
    diagnostics_job: null,
    ...overrides,
  };
}

let compute: Record<string, ReturnType<typeof vi.fn>>;

function setup(data: ComputeInfo) {
  compute = {
    info: vi.fn().mockResolvedValue({ ok: true, data }),
    choose: vi.fn(),
    runDiagnostics: vi.fn(),
  };
  const jobs = { get: vi.fn().mockReturnValue(new Promise(() => undefined)), cancel: vi.fn() };
  Object.defineProperty(window, 'voiceLab', { configurable: true, value: { compute, jobs } });
}

describe('tarjeta Aceleración', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('muestra el hardware y solo deja elegir backends disponibles', async () => {
    setup(info());
    render(<ComputeCard />);
    expect(
      await screen.findByText(/AMD Ryzen 5 5500U with Radeon Graphics \(12 hilos\)/),
    ).toBeTruthy();
    expect(
      screen.getByText(/AMD Radeon\(TM\) Graphics \(gfx90c\) · 2 GB según Windows/),
    ).toBeTruthy();
    const cpu = screen.getByRole('radio', { name: /CPU \(procesador\)/ }) as HTMLInputElement;
    const gpu = screen.getByRole('radio', { name: /GPU AMD/ }) as HTMLInputElement;
    expect(cpu.checked).toBe(true);
    expect(gpu.disabled).toBe(true);
    expect((screen.getByRole('radio', { name: /DirectML/ }) as HTMLInputElement).disabled).toBe(
      true,
    );
    expect(screen.getByText('GPU Vega integrada (gfx90c) sin soporte oficial.')).toBeTruthy();
  });

  it('lanza el diagnóstico, sigue el trabajo y muestra la medición', async () => {
    const user = userEvent.setup();
    setup(info());
    compute.runDiagnostics.mockResolvedValue({
      ok: true,
      data: info({
        diagnostics_job: job({ status: 'running', progress: 0, current_stage: 'Midiendo' }),
      }),
    });
    render(<ComputeCard />);
    await user.click(await screen.findByRole('button', { name: 'Ejecutar diagnóstico' }));
    expect(compute.runDiagnostics).toHaveBeenCalled();
    expect(await screen.findByRole('button', { name: 'Diagnóstico en curso…' })).toBeTruthy();

    cleanup();
    setup(
      info({
        diagnostics_job: job(),
        report: {
          created_at: '2026-12-03T13:00:00',
          model: { id: 'x', name: 'Ashley v1' },
          note: null,
          measurements: [
            {
              backend: 'cpu',
              ok: true,
              seconds: 56.52,
              audio_seconds: 10,
              seconds_per_audio_second: 5.65,
              error: null,
            },
          ],
        },
      }),
    );
    render(<ComputeCard />);
    expect(
      await screen.findByText(
        'CPU (procesador): 10 s de audio en 56.5 s (5.65 s por segundo de audio)',
      ),
    ).toBeTruthy();
    expect(screen.getByText(/modelo «Ashley v1»/)).toBeTruthy();
  });

  it('muestra el motivo si no se puede elegir un backend', async () => {
    const user = userEvent.setup();
    setup(
      info({
        backends: [
          { id: 'cpu', label: 'CPU (procesador)', state: 'available', detail: '' },
          { id: 'otro', label: 'Otro', state: 'available', detail: '' },
        ],
      }),
    );
    compute.choose.mockResolvedValue({ ok: false, status: 409, message: 'No se puede usar Otro.' });
    render(<ComputeCard />);
    await user.click(await screen.findByRole('radio', { name: /Otro/ }));
    expect(compute.choose).toHaveBeenCalledWith('otro');
    expect(await screen.findByText('No se puede usar Otro.')).toBeTruthy();
  });
});
