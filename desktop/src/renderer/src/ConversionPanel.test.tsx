import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type {
  Conversion,
  ConversionCapabilities,
  Job,
  VoiceModel,
} from '../../shared/voice-lab-api';
import { ConversionPanel, fileName } from './ConversionPanel';

const MODEL_ID = '11111111-1111-4111-8111-111111111111';
const OTHER_ID = '55555555-5555-4555-8555-555555555555';
const CONVERSION_ID = '66666666-6666-4666-8666-666666666666';

function job(overrides: Partial<Job> = {}): Job {
  return {
    id: '22222222-2222-4222-8222-222222222222',
    type: 'convert_audio',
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
    name: 'Ashley v1',
    project_id: '33333333-3333-4333-8333-333333333333',
    training_run_id: null,
    engine: 'applio',
    engine_version: '3.7.2',
    status: 'ready',
    problem: null,
    created_at: '',
    job: null,
    sample_rate: 40000,
    embedder: 'contentvec',
    metadata: null,
    ...overrides,
  };
}

function conversion(overrides: Partial<Conversion> = {}): Conversion {
  return {
    id: CONVERSION_ID,
    model_id: MODEL_ID,
    model_name: 'Ashley v1',
    original_name: 'cancion.mp3',
    parameters: {
      pitch: 5,
      f0_method: 'rmvpe',
      index_rate: 0.3,
      protect: 0.33,
      volume_envelope: 1,
    },
    job: job(),
    created_at: '2026-12-02T20:00:00',
    output_path: 'outputs/x/cancion - Ashley v1.wav',
    duration_seconds: 12.34,
    device: 'cpu',
    result: {
      device: 'cpu',
      engine_version: '3.7.2',
      output: { file: 'cancion - Ashley v1.wav', duration_seconds: 12.34, sample_rate: 40000 },
      input: { original_name: 'cancion.mp3', duration_seconds: 12.3 },
      engine_seconds: 20.5,
      total_seconds: 41.2,
    },
    ...overrides,
  };
}

const capabilities: ConversionCapabilities = {
  engine: 'applio',
  engine_version: '3.7.2',
  device: 'cpu',
  device_detail: 'PyTorch 2.11.0+cpu sin soporte de GPU: Applio usa la CPU',
  output_format: 'WAV',
  parameters: {
    pitch: { min: -24, max: 24, default: 0 },
    f0_method: { choices: ['rmvpe', 'fcpe', 'crepe'], default: 'rmvpe' },
    index_rate: { min: 0, max: 1, default: 0.3 },
    protect: { min: 0, max: 0.5, default: 0.33 },
    volume_envelope: { min: 0, max: 1, default: 1 },
  },
};

let conversions: Record<string, ReturnType<typeof vi.fn>>;
let jobs: Record<string, ReturnType<typeof vi.fn>>;

function setup(modelList: VoiceModel[], history: Conversion[] = []) {
  conversions = {
    capabilities: vi.fn().mockResolvedValue({ ok: true, data: capabilities }),
    chooseAudio: vi.fn().mockResolvedValue('C:\\Audios\\cancion.mp3'),
    droppedPath: vi.fn().mockReturnValue('D:\\Voz\\nota.m4a'),
    start: vi.fn(),
    list: vi.fn().mockResolvedValue({ ok: true, data: history }),
    get: vi.fn(),
    fileUrl: vi.fn((id: string, which: string) => `voicelab-media://conversion/${id}/${which}`),
    showResult: vi.fn().mockResolvedValue({ ok: true, data: null }),
  };
  jobs = { get: vi.fn().mockReturnValue(new Promise(() => undefined)), cancel: vi.fn() };
  const models = { list: vi.fn().mockResolvedValue({ ok: true, data: modelList }) };
  Object.defineProperty(window, 'voiceLab', {
    configurable: true,
    value: {
      presets: { list: vi.fn().mockResolvedValue({ ok: true, data: [] }) },
      models,
      conversions,
      jobs,
    },
  });
}

describe('pantalla Convertir audio', () => {
  beforeEach(() => setup([model(), model({ id: OTHER_ID, name: 'Rota', status: 'invalid' })]));
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('pide un modelo listo si no hay ninguno', async () => {
    setup([model({ status: 'invalid' })]);
    render(<ConversionPanel />);
    expect(await screen.findByText('Aún no hay modelos listos')).toBeTruthy();
  });

  it('elige audio y modelo, ajusta parámetros y lanza la conversión', async () => {
    const user = userEvent.setup();
    conversions.start.mockResolvedValue({
      ok: true,
      data: conversion({
        job: job({ status: 'running', progress: null, current_stage: 'Convirtiendo' }),
      }),
    });
    render(<ConversionPanel />);

    const convertButton = await screen.findByRole('button', { name: 'Convertir' });
    expect(screen.getByText(/Se calcula en CPU/)).toBeTruthy();
    // Solo se ofrecen modelos listos.
    expect(screen.getAllByRole('option', { name: 'Ashley v1' })).toHaveLength(1);
    expect(screen.queryByRole('option', { name: 'Rota' })).toBeNull();
    expect((convertButton as HTMLButtonElement).disabled).toBe(true);

    await user.click(screen.getByRole('button', { name: 'Elegir audio…' }));
    expect(await screen.findByText('Audio elegido: cancion.mp3')).toBeTruthy();
    // Escribir "-" (valor vacío en el navegador) no salta a 0; luego "-7" se aplica.
    const pitch = screen.getByLabelText('Tono (semitonos)') as HTMLInputElement;
    fireEvent.change(pitch, { target: { value: '' } });
    expect(pitch.value).toBe('');
    fireEvent.change(pitch, { target: { value: '-7' } });
    fireEvent.change(pitch, { target: { value: '30' } });
    fireEvent.blur(pitch);
    expect(pitch.value).toBe('-7');
    await user.selectOptions(screen.getByLabelText('Método de tono'), 'fcpe');
    fireEvent.change(screen.getByLabelText('Intensidad del índice'), { target: { value: '0.75' } });

    await user.click(convertButton);
    expect(conversions.start).toHaveBeenCalledWith({
      model_id: MODEL_ID,
      source_path: 'C:\\Audios\\cancion.mp3',
      pitch: -7,
      f0_method: 'fcpe',
      index_rate: 0.75,
      protect: 0.33,
      volume_envelope: 1,
    });
    // La conversión en curso bloquea otra y se sigue con su trabajo.
    expect(await screen.findByText('Hay una conversión en curso.')).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Convertir' }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    expect(jobs.get).toHaveBeenCalled();
  });

  it('acepta un audio arrastrado y rechaza otros formatos', async () => {
    render(<ConversionPanel />);
    const zone = await screen.findByTestId('convert-drop-zone');
    const file = new File(['x'], 'nota.m4a');
    fireEvent.drop(zone, { dataTransfer: { files: [file] } });
    expect(conversions.droppedPath).toHaveBeenCalledWith(file);
    expect(await screen.findByText('Audio elegido: nota.m4a')).toBeTruthy();

    conversions.droppedPath.mockReturnValue('D:\\Voz\\video.mkv');
    fireEvent.drop(zone, { dataTransfer: { files: [new File(['x'], 'video.mkv')] } });
    expect(await screen.findByText(/Formato no admitido/)).toBeTruthy();
    expect(screen.getByText('Audio elegido: nota.m4a')).toBeTruthy();
  });

  it('muestra el resultado: escuchar original y resultado, y abrir su carpeta', async () => {
    const user = userEvent.setup();
    setup([model()], [conversion()]);
    render(<ConversionPanel />);

    expect(await screen.findByText('cancion.mp3 → Ashley v1')).toBeTruthy();
    expect(
      screen.getByText(/Resultado de 12\.3 s · 40 kHz · tardó 41 s en CPU · tono \+5/),
    ).toBeTruthy();
    const original = screen.getByLabelText('Original: cancion.mp3') as HTMLAudioElement;
    const output = screen.getByLabelText('Resultado: cancion - Ashley v1.wav') as HTMLAudioElement;
    expect(original.getAttribute('src')).toBe(`voicelab-media://conversion/${CONVERSION_ID}/input`);
    expect(output.getAttribute('src')).toBe(`voicelab-media://conversion/${CONVERSION_ID}/output`);

    await user.click(screen.getByRole('button', { name: 'Abrir carpeta del resultado' }));
    expect(conversions.showResult).toHaveBeenCalledWith(CONVERSION_ID);
  });

  it('muestra fallos de la conversión y del servicio', async () => {
    const user = userEvent.setup();
    setup(
      [model()],
      [
        conversion({
          job: job({ status: 'failed', error_message: 'Applio no pudo convertir el audio.' }),
          result: null,
          output_path: null,
        }),
      ],
    );
    conversions.start.mockResolvedValue({
      ok: false,
      status: 409,
      message: 'El modelo no está listo.',
    });
    render(<ConversionPanel />);

    expect(await screen.findByText('Applio no pudo convertir el audio.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Abrir carpeta del resultado' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Elegir audio…' }));
    await user.click(screen.getByRole('button', { name: 'Convertir' }));
    expect(await screen.findByText('El modelo no está listo.')).toBeTruthy();
  });

  it('obtiene el nombre del archivo de rutas de Windows y POSIX', () => {
    expect(fileName('C:\\Audios\\voz.wav')).toBe('voz.wav');
    expect(fileName('/home/x/voz.wav')).toBe('voz.wav');
  });
});
