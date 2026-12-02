import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Dataset, DatasetFile, Project } from '../../shared/voice-lab-api';
import { formatDuration, ProjectsPanel } from './ProjectsPanel';

const PROJECT: Project = {
  id: '11111111-1111-4111-8111-111111111111',
  name: 'Mi voz',
  description: null,
  created_at: '2026-11-28T10:00:00',
  updated_at: '2026-11-28T10:00:00',
};
const DATASET: Dataset = {
  id: '22222222-2222-4222-8222-222222222222',
  project_id: PROJECT.id,
  name: 'Sesión 1',
  status: 'draft',
  total_duration_seconds: 0,
  created_at: '2026-11-28T10:00:00',
};

function file(overrides: Partial<DatasetFile>): DatasetFile {
  return {
    id: '33333333-3333-4333-8333-333333333333',
    dataset_id: DATASET.id,
    original_name: 'toma.wav',
    format: 'wav',
    duration_seconds: 90,
    sample_rate: 44100,
    channels: 1,
    validation_status: 'accepted',
    warnings: [],
    checksum: 'abc',
    ...overrides,
  };
}

let api: {
  projects: Record<string, ReturnType<typeof vi.fn>>;
  datasets: Record<string, ReturnType<typeof vi.fn>>;
};

beforeEach(() => {
  api = {
    projects: {
      list: vi.fn().mockResolvedValue({ ok: true, data: [] }),
      create: vi.fn(),
      remove: vi.fn(),
      get: vi.fn(),
    },
    datasets: {
      list: vi.fn().mockResolvedValue({ ok: true, data: [] }),
      create: vi.fn(),
      remove: vi.fn(),
      get: vi.fn(),
      files: vi.fn().mockResolvedValue({ ok: true, data: [] }),
      chooseAndImport: vi.fn(),
      importDropped: vi.fn(),
      removeFile: vi.fn(),
      fileUrl: vi.fn((d: string, f: string) => `voicelab-media://dataset-file/${d}/${f}`),
      prepare: vi.fn(),
      experiments: vi.fn().mockResolvedValue({ ok: true, data: [] }),
    },
  };
  Object.defineProperty(window, 'voiceLab', { configurable: true, value: api });
});

afterEach(() => cleanup());

describe('Mis proyectos de voz', () => {
  it('formatea duraciones', () => {
    expect(formatDuration(0)).toBe('0:00');
    expect(formatDuration(125.4)).toBe('2:05');
    expect(formatDuration(null)).toBe('—');
  });

  it('crea un proyecto y un dataset', async () => {
    const user = userEvent.setup();
    api.projects.create.mockResolvedValue({ ok: true, data: PROJECT });
    api.datasets.create.mockResolvedValue({ ok: true, data: DATASET });
    render(<ProjectsPanel />);

    expect(await screen.findByText('Crea tu primer proyecto de voz.')).toBeTruthy();
    api.projects.list.mockResolvedValue({ ok: true, data: [PROJECT] });
    await user.type(screen.getByPlaceholderText('Nombre del proyecto'), 'Mi voz');
    await user.click(screen.getByRole('button', { name: 'Crear proyecto' }));

    expect(api.projects.create).toHaveBeenCalledWith({ name: 'Mi voz' });
    expect(await screen.findByRole('heading', { name: 'Mi voz' })).toBeTruthy();

    api.datasets.list.mockResolvedValue({ ok: true, data: [DATASET] });
    await user.type(screen.getByPlaceholderText('Nombre del dataset'), 'Sesión 1');
    await user.click(screen.getByRole('button', { name: 'Crear dataset' }));

    expect(api.datasets.create).toHaveBeenCalledWith({ project_id: PROJECT.id, name: 'Sesión 1' });
    expect(await screen.findByText('Arrastra aquí tus grabaciones')).toBeTruthy();
  });

  it('muestra el error de validación al crear un proyecto', async () => {
    const user = userEvent.setup();
    api.projects.create.mockResolvedValue({
      ok: false,
      status: 422,
      message: 'Datos inválidos',
      errors: [{ field: 'name', message: 'No puede estar vacío' }],
    });
    render(<ProjectsPanel />);
    await user.type(await screen.findByPlaceholderText('Nombre del proyecto'), '   x');
    await user.click(screen.getByRole('button', { name: 'Crear proyecto' }));
    expect((await screen.findByRole('alert')).textContent).toContain('No puede estar vacío');
  });

  describe('con un dataset', () => {
    beforeEach(() => {
      api.projects.list.mockResolvedValue({ ok: true, data: [PROJECT] });
      api.datasets.list.mockResolvedValue({ ok: true, data: [DATASET] });
    });

    it('importa archivos, resume y lista los excluidos', async () => {
      const user = userEvent.setup();
      const good = file({ original_name: 'uno.wav', duration_seconds: 120 });
      const noisy = file({
        id: '44444444-4444-4444-8444-444444444444',
        original_name: 'dos.mp3',
        format: 'mp3',
        duration_seconds: 60,
        validation_status: 'warning',
        warnings: [
          'Posible saturación (clipping): 50 muestras al máximo. Graba con menos ganancia.',
        ],
      });
      api.datasets.chooseAndImport.mockResolvedValue([
        { name: 'uno.wav', result: { ok: true, data: good } },
        { name: 'dos.mp3', result: { ok: true, data: noisy } },
        {
          name: 'notas.wav',
          result: {
            ok: false,
            status: 422,
            message: 'El archivo está dañado o no es un audio válido.',
          },
        },
      ]);
      render(<ProjectsPanel />);

      const choose = await screen.findByRole('button', { name: 'Elegir archivos…' });
      api.datasets.files.mockResolvedValue({ ok: true, data: [good, noisy] });
      await user.click(choose);

      expect(await screen.findByRole('cell', { name: 'uno.wav' })).toBeTruthy();
      expect(screen.getByText(/Posible saturación/)).toBeTruthy();
      expect(screen.getByText('MP3 · 44.1 kHz · mono')).toBeTruthy();
      const summary = screen.getByRole('region', { name: 'Resumen del dataset' });
      expect(within(summary).getByText('3.0')).toBeTruthy();
      expect(within(summary).getAllByText('1')).toHaveLength(3);
      expect(screen.getByText('notas.wav')).toBeTruthy();
      expect(screen.getByText(/no es un audio válido/)).toBeTruthy();
    });

    it('importa lo que se suelta en la zona', async () => {
      api.datasets.importDropped.mockResolvedValue([]);
      render(<ProjectsPanel />);
      const zone = await screen.findByTestId('drop-zone');
      const dropped = new File(['x'], 'toma.wav');

      fireEvent.drop(zone, { dataTransfer: { files: [dropped] } });

      expect(api.datasets.importDropped).toHaveBeenCalledWith(DATASET.id, [dropped]);
    });

    it('reproduce y quita una grabación', async () => {
      const user = userEvent.setup();
      const take = file({});
      api.datasets.files.mockResolvedValue({ ok: true, data: [take] });
      api.datasets.removeFile.mockResolvedValue({ ok: true, data: null });
      render(<ProjectsPanel />);

      await user.click(await screen.findByRole('button', { name: 'Escuchar toma.wav' }));
      const audio = document.querySelector('audio');
      expect(audio?.getAttribute('src')).toBe(
        `voicelab-media://dataset-file/${DATASET.id}/${take.id}`,
      );

      api.datasets.files.mockResolvedValue({ ok: true, data: [] });
      await user.click(screen.getByRole('button', { name: 'Quitar toma.wav' }));

      expect(api.datasets.removeFile).toHaveBeenCalledWith(DATASET.id, take.id);
      expect(await screen.findByText('Este dataset aún no tiene grabaciones')).toBeTruthy();
      expect(document.querySelector('audio')).toBeNull();
    });
  });
});
