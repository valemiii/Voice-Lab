import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { DatasetFile, Experiment, Job } from '../../shared/voice-lab-api';
import { PreparePanel } from './PreparePanel';

const DATASET_ID = '22222222-2222-4222-8222-222222222222';

function file(id: string, name: string, seconds: number, warnings: string[] = []): DatasetFile {
  return {
    id,
    dataset_id: DATASET_ID,
    original_name: name,
    format: 'wav',
    duration_seconds: seconds,
    sample_rate: 44100,
    channels: 1,
    validation_status: warnings.length ? 'warning' : 'accepted',
    warnings,
    checksum: 'abc',
  };
}

const FILES = [
  file('33333333-3333-4333-8333-333333333333', 'uno.wav', 400),
  file('44444444-4444-4444-8444-444444444444', 'dos.mp3', 300, ['Volumen muy bajo']),
];

function job(overrides: Partial<Job>): Job {
  return {
    id: '55555555-5555-4555-8555-555555555555',
    type: 'prepare_dataset',
    status: 'succeeded',
    progress: 100,
    current_stage: 'Terminado',
    message: 'Completado',
    error_code: null,
    error_message: null,
    created_at: '2026-12-01T10:00:00',
    started_at: '2026-12-01T10:00:01',
    finished_at: '2026-12-01T10:01:00',
    ...overrides,
  };
}

function experiment(overrides: Partial<Experiment>): Experiment {
  return {
    id: '66666666-6666-4666-8666-666666666666',
    dataset_id: DATASET_ID,
    engine: 'applio',
    engine_version: '3.7.2',
    sample_rate: 40000,
    excluded_file_ids: [],
    created_at: '2026-12-01T10:00:00',
    job: job({}),
    totals: null,
    files: null,
    ...overrides,
  };
}

let datasets: Record<string, ReturnType<typeof vi.fn>>;
let jobs: Record<string, ReturnType<typeof vi.fn>>;

beforeEach(() => {
  datasets = {
    prepare: vi.fn(),
    experiments: vi.fn().mockResolvedValue({ ok: true, data: [] }),
  };
  jobs = { get: vi.fn(), cancel: vi.fn() };
  Object.defineProperty(window, 'voiceLab', { configurable: true, value: { datasets, jobs } });
});

afterEach(() => cleanup());

describe('Preparar para entrenar', () => {
  it('no se muestra sin grabaciones', () => {
    const { container } = render(<PreparePanel datasetId={DATASET_ID} files={[]} />);
    expect(container.textContent).toBe('');
  });

  it('envía exclusiones y frecuencia elegidas', async () => {
    const user = userEvent.setup();
    const running = experiment({ job: job({ status: 'running', progress: null }) });
    datasets.prepare.mockResolvedValue({ ok: true, data: running });
    jobs.get.mockResolvedValue({ ok: true, data: running.job });
    render(<PreparePanel datasetId={DATASET_ID} files={FILES} />);

    expect(await screen.findByText(/2 de 2 grabaciones/)).toBeTruthy();
    expect(screen.getByText(/con avisos/)).toBeTruthy();
    await user.click(screen.getByRole('checkbox', { name: /dos\.mp3/ }));
    expect(screen.getByText(/1 de 2 grabaciones/)).toBeTruthy();
    expect(screen.getByText(/menos de 10 minutos/)).toBeTruthy();
    await user.selectOptions(screen.getByRole('combobox'), '48000');
    await user.click(screen.getByRole('button', { name: 'Preparar grabaciones' }));

    expect(datasets.prepare).toHaveBeenCalledWith(DATASET_ID, {
      sample_rate: 48000,
      excluded_file_ids: [FILES[1].id],
    });
    expect(await screen.findByText('Última preparación')).toBeTruthy();
    expect(
      (screen.getByRole('button', { name: 'Preparar grabaciones' }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it('no deja preparar si se excluye todo', async () => {
    const user = userEvent.setup();
    render(<PreparePanel datasetId={DATASET_ID} files={FILES} />);
    for (const box of await screen.findAllByRole('checkbox')) await user.click(box);
    expect(
      (screen.getByRole('button', { name: 'Preparar grabaciones' }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it('muestra el resultado de la última preparación', async () => {
    const done = experiment({
      totals: { included_files: 2, excluded_files: 0, segments: 120, segment_seconds: 360 },
      files: [
        { file_id: FILES[0].id, original_name: 'uno.wav', segments: 120, segment_seconds: 360 },
        { file_id: FILES[1].id, original_name: 'dos.mp3', segments: 0, segment_seconds: 0 },
      ],
    });
    datasets.experiments.mockResolvedValue({ ok: true, data: [done] });
    jobs.get.mockResolvedValue({ ok: true, data: done.job });
    render(<PreparePanel datasetId={DATASET_ID} files={FILES} />);

    expect(await screen.findByText('120 segmentos')).toBeTruthy();
    expect(screen.getByText(/uno\.wav: 120 segmentos/)).toBeTruthy();
    expect(screen.getByText(/demasiado corta o silenciosa/)).toBeTruthy();
  });

  it('muestra el error del servicio', async () => {
    const user = userEvent.setup();
    datasets.prepare.mockResolvedValue({
      ok: false,
      status: 503,
      message: 'Applio no está instalado.',
    });
    render(<PreparePanel datasetId={DATASET_ID} files={FILES} />);
    await user.click(await screen.findByRole('button', { name: 'Preparar grabaciones' }));
    expect(await screen.findByText('Applio no está instalado.')).toBeTruthy();
  });
});
