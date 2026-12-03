import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Job, VoiceModel } from '../../shared/voice-lab-api';
import { ModelsPanel } from './ModelsPanel';

const MODEL_ID = '11111111-1111-4111-8111-111111111111';

function job(overrides: Partial<Job> = {}): Job {
  return {
    id: '22222222-2222-4222-8222-222222222222',
    type: 'export_model',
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

function model(overrides: Partial<VoiceModel> = {}): VoiceModel {
  return {
    id: MODEL_ID,
    name: 'Ashley',
    project_id: '33333333-3333-4333-8333-333333333333',
    training_run_id: '44444444-4444-4444-8444-444444444444',
    engine: 'applio',
    engine_version: '3.7.2',
    status: 'ready',
    problem: null,
    created_at: '2026-12-02T16:30:00',
    job: job(),
    sample_rate: 40000,
    embedder: 'contentvec',
    metadata: {
      applio: {
        epochs: 2,
        steps: 44,
        sample_rate: 40000,
        vocoder: 'HiFi-GAN',
        embedder: 'contentvec',
        dataset_length: '00:03:01',
        applio_hash: 'e716',
      },
      files: {
        'model.pth': { sha256: 'a', size_bytes: 55_164_649 },
        'model.index': { sha256: 'b', size_bytes: 28_373_099 },
      },
      training: { device: 'cpu', total_epoch: 2, batch_size: 4 },
      exported_at: '',
    },
    ...overrides,
  };
}

let models: Record<string, ReturnType<typeof vi.fn>>;
let jobs: Record<string, ReturnType<typeof vi.fn>>;

function setup(list: VoiceModel[]) {
  models = {
    list: vi.fn().mockResolvedValue({ ok: true, data: list }),
    verify: vi.fn(),
    remove: vi.fn(),
  };
  jobs = { get: vi.fn().mockReturnValue(new Promise(() => undefined)), cancel: vi.fn() };
  Object.defineProperty(window, 'voiceLab', { configurable: true, value: { models, jobs } });
}

describe('pantalla Mis modelos', () => {
  beforeEach(() => setup([model()]));
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('indica cómo exportar cuando no hay modelos', async () => {
    setup([]);
    render(<ModelsPanel />);
    expect(await screen.findByText('Aún no hay modelos')).toBeTruthy();
    expect(screen.getByText(/Exportar a Mis modelos/)).toBeTruthy();
  });

  it('muestra los datos reales del modelo y su estado', async () => {
    render(<ModelsPanel />);
    expect(await screen.findByRole('heading', { name: 'Ashley' })).toBeTruthy();
    expect(screen.getByText('Listo')).toBeTruthy();
    expect(screen.getByText(/Applio 3\.7\.2 \(RVC\), entrenado en CPU/)).toBeTruthy();
    expect(screen.getByText(/2 épocas, 44 pasos, 40 kHz, HiFi-GAN, contentvec/)).toBeTruthy();
    expect(screen.getByText(/modelo e índice, 80 MB/)).toBeTruthy();
  });

  it('explica por qué un modelo no es válido', async () => {
    setup([
      model({
        status: 'invalid',
        problem: 'model.index cambió o está dañado (su SHA-256 no coincide).',
        job: job({ type: 'verify_model', status: 'failed' }),
      }),
    ]);
    render(<ModelsPanel />);
    expect(await screen.findByText('No válido')).toBeTruthy();
    expect(screen.getByText(/model\.index cambió o está dañado/)).toBeTruthy();
  });

  it('comprueba el modelo y sigue el trabajo', async () => {
    const user = userEvent.setup();
    render(<ModelsPanel />);
    models.verify.mockResolvedValue({
      ok: true,
      data: model({
        status: 'processing',
        job: job({
          type: 'verify_model',
          status: 'running',
          progress: null,
          current_stage: 'Leyendo',
        }),
      }),
    });
    await user.click(await screen.findByRole('button', { name: 'Comprobar modelo' }));
    expect(models.verify).toHaveBeenCalledWith(MODEL_ID);
    expect(await screen.findByText('Procesando')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Comprobar modelo' })).toHaveProperty(
      'disabled',
      true,
    );
    expect(screen.getByRole('button', { name: 'Borrar' })).toHaveProperty('disabled', true);
  });

  it('borra solo tras confirmar', async () => {
    const user = userEvent.setup();
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<ModelsPanel />);
    await user.click(await screen.findByRole('button', { name: 'Borrar' }));
    expect(confirm).toHaveBeenCalled();
    expect(models.remove).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    models.remove.mockResolvedValue({ ok: true, data: null });
    await user.click(screen.getByRole('button', { name: 'Borrar' }));
    expect(models.remove).toHaveBeenCalledWith(MODEL_ID);
    expect(await screen.findByText('Aún no hay modelos')).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'Ashley' })).toBeNull();
  });
});
