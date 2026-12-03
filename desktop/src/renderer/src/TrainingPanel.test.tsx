import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Experiment, Job, Training, TrainingPlan } from '../../shared/voice-lab-api';
import { TrainingPanel, formatBytes } from './TrainingPanel';

const PROJECT_ID = '11111111-1111-4111-8111-111111111111';
const DATASET_ID = '22222222-2222-4222-8222-222222222222';
const EXPERIMENT_ID = '66666666-6666-4666-8666-666666666666';

function job(overrides: Partial<Job>): Job {
  return {
    id: '55555555-5555-4555-8555-555555555555',
    type: 'train_model',
    status: 'succeeded',
    progress: 100,
    current_stage: 'Terminado',
    message: 'Completado',
    error_code: null,
    error_message: null,
    created_at: '2026-12-02T10:00:00',
    started_at: '2026-12-02T10:00:01',
    finished_at: '2026-12-02T11:00:00',
    ...overrides,
  };
}

const EXPERIMENT: Experiment = {
  id: EXPERIMENT_ID,
  dataset_id: DATASET_ID,
  engine: 'applio',
  engine_version: '3.7.2',
  sample_rate: 40000,
  excluded_file_ids: [],
  created_at: '2026-12-01T10:00:00',
  job: job({ type: 'prepare_dataset' }),
  totals: { included_files: 1, excluded_files: 0, segments: 79, segment_seconds: 180.9 },
  files: [],
  extract_job: job({ type: 'extract_features' }),
  extraction: {
    f0_method: 'rmvpe',
    embedder_model: 'contentvec',
    segments: 79,
    features: 79,
    device: 'cpu',
    finished_at: '2026-12-02T10:00:00',
  },
};

function plan(overrides: Partial<TrainingPlan> = {}): TrainingPlan {
  return {
    ready: true,
    reason: null,
    segments: 79,
    segment_seconds: 180.9,
    features: 79,
    sample_rate: 40000,
    backend: 'CPU',
    backend_detail: 'PyTorch en modo CPU (sin GPU validada en este equipo)',
    ram_bytes: 8 * 1024 ** 3,
    suggested_batch_size: 2,
    disk_free_bytes: 100 * 1024 ** 3,
    estimated_bytes: 1.6 * 1024 ** 3,
    can_resume: false,
    resume_from_epoch: null,
    ...overrides,
  };
}

function training(overrides: Partial<Training> = {}): Training {
  return {
    id: '77777777-7777-4777-8777-777777777777',
    name: 'Mi voz 1',
    experiment_id: EXPERIMENT_ID,
    dataset_id: DATASET_ID,
    configuration: {
      total_epoch: 20,
      batch_size: 2,
      save_every_epoch: 5,
      resume: false,
      resume_from_epoch: null,
    },
    job: job({ status: 'running', progress: 12.5, current_stage: 'Época 3 de 20' }),
    result: null,
    exported_model_id: null,
    ...overrides,
  };
}

let experiments: Record<string, ReturnType<typeof vi.fn>>;
let jobs: Record<string, ReturnType<typeof vi.fn>>;
let trainings: Record<string, ReturnType<typeof vi.fn>>;

function setup(experimentList: Experiment[] = [EXPERIMENT]) {
  experiments = {
    trainingPlan: vi.fn().mockResolvedValue({ ok: true, data: plan() }),
    trainings: vi.fn().mockResolvedValue({ ok: true, data: [] }),
    train: vi.fn(),
  };
  jobs = { get: vi.fn().mockReturnValue(new Promise(() => undefined)), cancel: vi.fn() };
  trainings = { exportModel: vi.fn() };
  Object.defineProperty(window, 'voiceLab', {
    configurable: true,
    value: {
      projects: {
        list: vi.fn().mockResolvedValue({
          ok: true,
          data: [
            { id: PROJECT_ID, name: 'Ashley', description: null, created_at: '', updated_at: '' },
          ],
        }),
      },
      datasets: {
        list: vi.fn().mockResolvedValue({
          ok: true,
          data: [
            {
              id: DATASET_ID,
              project_id: PROJECT_ID,
              name: 'Sesión 1',
              status: 'draft',
              total_duration_seconds: 181,
              created_at: '',
            },
          ],
        }),
        experiments: vi.fn().mockResolvedValue({ ok: true, data: experimentList }),
      },
      experiments,
      jobs,
      trainings,
    },
  });
}

describe('pantalla Entrenamiento', () => {
  beforeEach(() => setup());
  afterEach(() => cleanup());

  it('explica qué falta si no hay preparaciones con características', async () => {
    setup([{ ...EXPERIMENT, extraction: null }]);
    render(<TrainingPanel />);
    expect(await screen.findByText('Aún no hay nada listo para entrenar')).toBeTruthy();
  });

  it('muestra el resumen y solo entrena tras confirmar', async () => {
    const user = userEvent.setup();
    experiments.train.mockResolvedValue({ ok: true, data: training() });
    render(<TrainingPanel />);

    expect(
      await screen.findByRole('option', { name: /Ashley \/ Sesión 1 — 79 segmentos/ }),
    ).toBeTruthy();
    expect(await screen.findByText(/Sirve para probar/)).toBeTruthy();
    // El lote sugerido según la memoria se aplica al cargar.
    expect(((await screen.findByLabelText('Tamaño de lote')) as HTMLInputElement).value).toBe('2');

    const epochs = screen.getByLabelText('Épocas');
    await user.clear(epochs);
    await user.type(epochs, '10');
    await user.click(screen.getByRole('button', { name: 'Revisar y entrenar' }));

    expect(experiments.trainingPlan).toHaveBeenLastCalledWith(EXPERIMENT_ID, 10, 5);
    expect(await screen.findByText('Antes de empezar')).toBeTruthy();
    expect(screen.getByText(/CPU — PyTorch en modo CPU/)).toBeTruthy();
    expect(screen.getByText(/1,6 GB \(libre: 100 GB\)/)).toBeTruthy();
    expect(experiments.train).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Confirmar y empezar' }));
    expect(experiments.train).toHaveBeenCalledWith(EXPERIMENT_ID, {
      name: 'Mi voz 1',
      total_epoch: 10,
      batch_size: 2,
      save_every_epoch: 5,
      resume: false,
    });
    expect(await screen.findByText('Entrenando: Mi voz 1')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Cancelar' })).toBeTruthy();
    expect((screen.getByLabelText('Épocas') as HTMLInputElement).disabled).toBe(true);
  });

  it('no deja entrenar si falta la extracción y muestra el motivo', async () => {
    experiments.trainingPlan.mockResolvedValue({
      ok: true,
      data: plan({
        ready: false,
        reason: 'Primero hay que extraer las características de esta preparación.',
      }),
    });
    render(<TrainingPanel />);
    expect(await screen.findByText(/Primero hay que extraer/)).toBeTruthy();
    expect(
      (screen.getByRole('button', { name: 'Revisar y entrenar' }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it('permite continuar desde la época guardada', async () => {
    const user = userEvent.setup();
    experiments.trainingPlan.mockResolvedValue({
      ok: true,
      data: plan({ can_resume: true, resume_from_epoch: 10 }),
    });
    experiments.trainings.mockResolvedValue({
      ok: true,
      data: [training({ job: job({ status: 'cancelled', progress: 55 }) })],
    });
    render(<TrainingPanel />);

    expect(await screen.findByText(/Cancelado · 20 épocas pedidas/)).toBeTruthy();
    await user.click(await screen.findByRole('checkbox', { name: /Continuar desde la época 10/ }));
    // Con 20 épocas (> 10) se puede continuar.
    await user.click(screen.getByRole('button', { name: 'Revisar y entrenar' }));
    expect(await screen.findByText(/desde la época 10 guardada\.$/)).toBeTruthy();
    experiments.train.mockResolvedValue({ ok: true, data: training() });
    await user.click(screen.getByRole('button', { name: 'Confirmar y empezar' }));
    expect(experiments.train).toHaveBeenCalledWith(
      EXPERIMENT_ID,
      expect.objectContaining({ resume: true, total_epoch: 20 }),
    );
  });

  it('muestra el resultado del último entrenamiento terminado', async () => {
    experiments.trainings.mockResolvedValue({
      ok: true,
      data: [
        training({
          job: job({}),
          result: {
            final_epoch: 20,
            final_step: 800,
            start_epoch: 1,
            resumed: false,
            device: 'cpu',
            model_file: 'model_20e_800s.pth',
            model_size_bytes: 55_164_649,
            index_file: 'model.index',
            started_at: '',
            finished_at: '',
          },
        }),
      ],
    });
    render(<TrainingPanel />);
    expect(await screen.findByText(/Modelo guardado \(53 MB, con índice\)/)).toBeTruthy();
    expect(screen.getByText(/Terminado · 20 épocas \(CPU\)/)).toBeTruthy();
    expect(screen.getByText(/Expórtalo a «Mis modelos»/)).toBeTruthy();
  });

  it('exporta un entrenamiento terminado a Mis modelos', async () => {
    const user = userEvent.setup();
    const finished = training({
      job: job({}),
      result: {
        final_epoch: 2,
        final_step: 44,
        start_epoch: 1,
        resumed: false,
        device: 'cpu',
        model_file: 'model_2e_44s.pth',
        model_size_bytes: 55_164_649,
        index_file: 'model.index',
        started_at: '',
        finished_at: '',
      },
    });
    experiments.trainings.mockResolvedValue({ ok: true, data: [finished] });
    render(<TrainingPanel />);
    const exportButton = await screen.findByRole('button', { name: 'Exportar a «Mis modelos»' });

    trainings.exportModel.mockResolvedValue({ ok: true, data: { name: 'Mi voz 1' } });
    experiments.trainings.mockResolvedValue({
      ok: true,
      data: [{ ...finished, exported_model_id: '99999999-9999-4999-8999-999999999999' }],
    });
    await user.click(exportButton);
    expect(trainings.exportModel).toHaveBeenCalledWith(finished.id, { name: 'Mi voz 1' });
    expect(await screen.findByText(/se está exportando/)).toBeTruthy();
    expect(await screen.findByText(/· En «Mis modelos»/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Exportar a «Mis modelos»' })).toBeNull();
  });

  it('muestra el error si no se puede exportar', async () => {
    const user = userEvent.setup();
    experiments.trainings.mockResolvedValue({
      ok: true,
      data: [
        training({
          job: job({}),
          result: {
            final_epoch: 2,
            final_step: 44,
            start_epoch: 1,
            resumed: false,
            device: 'cpu',
            model_file: 'model_2e_44s.pth',
            model_size_bytes: 1,
            index_file: null,
            started_at: '',
            finished_at: '',
          },
        }),
      ],
    });
    trainings.exportModel.mockResolvedValue({
      ok: false,
      status: 409,
      message: 'Este entrenamiento ya está en «Mis modelos».',
    });
    render(<TrainingPanel />);
    await user.click(await screen.findByRole('button', { name: 'Exportar a «Mis modelos»' }));
    expect(await screen.findByText('Este entrenamiento ya está en «Mis modelos».')).toBeTruthy();
  });

  it('formatea tamaños', () => {
    expect(formatBytes(55_164_649)).toBe('53 MB');
    expect(formatBytes(1.5 * 1024 ** 3)).toBe('1,5 GB');
  });
});
