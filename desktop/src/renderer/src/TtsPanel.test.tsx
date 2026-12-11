import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Job, TtsSynthesis, TtsVoices, VoiceModel } from '../../shared/voice-lab-api';
import { TtsPanel } from './TtsPanel';

const ID = '33333333-3333-4333-8333-333333333333';
const MODEL_ID = '11111111-1111-4111-8111-111111111111';

function model(overrides: Partial<VoiceModel> = {}): VoiceModel {
  return {
    id: MODEL_ID,
    name: 'Ashley v2',
    project_id: '22222222-2222-4222-8222-222222222222',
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

function job(overrides: Partial<Job> = {}): Job {
  return {
    id: '44444444-4444-4444-8444-444444444444',
    type: 'synthesize_text',
    status: 'succeeded',
    progress: 100,
    current_stage: 'Terminado',
    message: 'Completado',
    error_code: null,
    error_message: null,
    created_at: '',
    started_at: null,
    finished_at: null,
    ...overrides,
  };
}

const VOICES: TtsVoices = {
  engine: 'piper',
  engine_version: '1.8.0',
  device: 'cpu',
  voices: [
    {
      id: 'es_ES-davefx-medium',
      label: 'Davefx (España)',
      language: 'es_ES',
      license: 'CC0',
      quality: 'medium',
      sample_rate: 22050,
      speakers: 1,
      installed: true,
      problem: null,
    },
    {
      id: 'es_MX-ald-medium',
      label: 'Ald (México)',
      language: 'es_MX',
      license: 'Unlicense',
      quality: null,
      sample_rate: null,
      speakers: 1,
      installed: false,
      problem: 'Voz no descargada: ejecuta scripts/setup_piper.ps1.',
    },
  ],
};

function synthesis(overrides: Partial<TtsSynthesis> = {}): TtsSynthesis {
  return {
    id: ID,
    engine: 'piper',
    voice_id: 'es_ES-davefx-medium',
    text: 'Hola, mundo.',
    parameters: {
      speaker: 0,
      length_scale: null,
      sentence_silence: 0.2,
      voice_label: 'Davefx (España)',
    },
    job: job(),
    model_id: null,
    model_name: null,
    failed_stage: null,
    created_at: '2026-12-05T10:00:00',
    output_path: `outputs/tts/${ID}/speech.wav`,
    duration_seconds: 1.6,
    result: {
      engine_version: '1.8.0',
      device: 'cpu',
      voice: {
        id: 'es_ES-davefx-medium',
        label: 'Davefx (España)',
        language: 'es_ES',
        license: 'CC0',
      },
      output: { file: 'speech.wav', duration_seconds: 1.6, sample_rate: 22050 },
      engine_seconds: 2.1,
      total_seconds: 2.4,
    },
    ...overrides,
  };
}

let tts: Record<string, ReturnType<typeof vi.fn>>;

function withModel(overrides: Partial<TtsSynthesis> = {}): TtsSynthesis {
  const base = synthesis();
  return synthesis({
    model_id: MODEL_ID,
    model_name: 'Ashley v2',
    parameters: {
      ...base.parameters,
      conversion: {
        pitch: 7,
        f0_method: 'rmvpe',
        index_rate: 0.3,
        protect: 0.33,
        volume_envelope: 1,
      },
    },
    output_path: `outputs/tts/${ID}/Hola mundo - Ashley v2.wav`,
    result: {
      ...base.result!,
      output: { file: 'Hola mundo - Ashley v2.wav', duration_seconds: 12.4, sample_rate: 40000 },
      chunks: 3,
      base: { file: 'speech.wav', duration_seconds: 12.4, sample_rate: 22050 },
      conversion: {
        device: 'cpu',
        parameters: {
          pitch: 7,
          f0_method: 'rmvpe',
          index_rate: 0.3,
          protect: 0.33,
          volume_envelope: 1,
          embedder: 'contentvec',
        },
        model: { id: MODEL_ID, name: 'Ashley v2' },
        engine_seconds: 40,
      },
      total_seconds: 61,
    },
    ...overrides,
  });
}

function setup(list: TtsSynthesis[] = [], modelList: VoiceModel[] = []) {
  tts = {
    voices: vi.fn().mockResolvedValue({ ok: true, data: VOICES }),
    list: vi.fn().mockResolvedValue({ ok: true, data: list }),
    start: vi.fn(),
    get: vi.fn(),
    fileUrl: vi.fn((id: string, which?: string) =>
      which === 'base' ? `voicelab-media://tts/${id}/base` : `voicelab-media://tts/${id}`,
    ),
    showResult: vi.fn().mockResolvedValue({ ok: true, data: null }),
  };
  const jobs = { get: vi.fn().mockReturnValue(new Promise(() => undefined)), cancel: vi.fn() };
  const models = { list: vi.fn().mockResolvedValue({ ok: true, data: modelList }) };
  Object.defineProperty(window, 'voiceLab', {
    configurable: true,
    value: {
      presets: { list: vi.fn().mockResolvedValue({ ok: true, data: [] }) },
      tts,
      jobs,
      models,
    },
  });
}

describe('Texto a voz', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('solo ofrece voces instaladas y dice cuáles faltan y su licencia', async () => {
    setup();
    render(<TtsPanel />);
    const select = (await screen.findByRole('combobox', { name: 'Voz base' })) as HTMLSelectElement;
    expect(Array.from(select.options).map((option) => option.textContent)).toEqual([
      'Davefx (España)',
    ]);
    expect(screen.getByText(/licencia: CC0/)).toBeTruthy();
    expect(screen.getByText(/Sin instalar: Ald \(México\)/)).toBeTruthy();
  });

  it('no deja generar sin texto y cuenta los caracteres', async () => {
    const user = userEvent.setup();
    setup();
    render(<TtsPanel />);
    const generate = (await screen.findByRole('button', { name: 'Generar' })) as HTMLButtonElement;
    expect(generate.disabled).toBe(true);
    await user.type(screen.getByRole('textbox', { name: 'Texto' }), 'Hola');
    expect(screen.getByText('4 / 5000')).toBeTruthy();
    expect(generate.disabled).toBe(false);
  });

  it('envía texto, voz y ajustes y sigue el trabajo', async () => {
    const user = userEvent.setup();
    setup();
    tts.start.mockResolvedValue({
      ok: true,
      data: synthesis({
        job: job({ status: 'running', progress: null, current_stage: 'Generando' }),
        result: null,
      }),
    });
    render(<TtsPanel />);
    await user.type(await screen.findByRole('textbox', { name: 'Texto' }), 'Hola, mundo.');
    await user.selectOptions(screen.getByRole('combobox', { name: 'Velocidad' }), 'Más lenta');
    await user.click(screen.getByRole('button', { name: 'Generar' }));
    expect(tts.start).toHaveBeenCalledWith({
      text: 'Hola, mundo.',
      voice_id: 'es_ES-davefx-medium',
      speaker: 0,
      length_scale: 1.35,
      sentence_silence: 0.2,
      model_id: null,
      conversion: null,
    });
    expect(await screen.findByText('Generando audio…')).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Generar' }) as HTMLButtonElement).disabled).toBe(
      true,
    );
  });

  it('muestra el resultado con reproductor y abre su carpeta', async () => {
    const user = userEvent.setup();
    setup([synthesis()]);
    render(<TtsPanel />);
    const player = (await screen.findByLabelText(
      'Audio generado con Davefx (España)',
    )) as HTMLAudioElement;
    expect(player.getAttribute('src')).toBe(`voicelab-media://tts/${ID}`);
    expect(screen.getByText(/1.6 s de audio/)).toBeTruthy();
    expect(screen.getByText(/en CPU/)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: 'Abrir carpeta del audio' }));
    expect(tts.showResult).toHaveBeenCalledWith(ID);
  });

  it('muestra el motivo de un fallo', async () => {
    setup([
      synthesis({
        job: job({
          status: 'failed',
          error_message: 'es_ES-davefx-medium.onnx no coincide con el SHA-256 publicado.',
        }),
        result: null,
      }),
    ]);
    render(<TtsPanel />);
    expect(await screen.findByText(/no coincide con el SHA-256/)).toBeTruthy();
  });

  it('avisa si Piper no está instalado', async () => {
    setup();
    tts.voices.mockResolvedValue({ ok: false, status: 503, message: 'Piper no está instalado.' });
    render(<TtsPanel />);
    expect(await screen.findByText('Piper no está instalado.')).toBeTruthy();
  });
  it('sin modelos listos solo ofrece la voz base y lo explica', async () => {
    setup([], [model({ status: 'invalid', name: 'Roto' })]);
    render(<TtsPanel />);
    expect(await screen.findByText(/Aún no tienes modelos listos/)).toBeTruthy();
    const select = screen.getByRole('combobox', { name: 'Tu modelo' }) as HTMLSelectElement;
    expect(Array.from(select.options).map((option) => option.textContent)).toEqual([
      'Ninguno: solo la voz base',
    ]);
    expect(
      (screen.getByRole('spinbutton', { name: 'Tono (semitonos)' }) as HTMLInputElement).disabled,
    ).toBe(true);
  });

  it('con un modelo listo lo elige y envía modelo y tono', async () => {
    const user = userEvent.setup();
    setup(
      [],
      [
        model(),
        model({
          id: '55555555-5555-4555-8555-555555555555',
          status: 'processing',
          name: 'En curso',
        }),
      ],
    );
    tts.start.mockResolvedValue({
      ok: true,
      data: withModel({
        job: job({ status: 'running', progress: null, current_stage: 'Convirtiendo' }),
        result: null,
      }),
    });
    render(<TtsPanel />);
    const select = (await screen.findByRole('combobox', {
      name: 'Tu modelo',
    })) as HTMLSelectElement;
    await screen.findByRole('option', { name: 'Ashley v2' });
    expect(Array.from(select.options).map((option) => option.textContent)).toEqual([
      'Ashley v2',
      'Ninguno: solo la voz base',
    ]);
    expect(select.value).toBe(MODEL_ID);
    await user.type(screen.getByRole('textbox', { name: 'Texto' }), 'Hola, mundo.');
    const pitch = screen.getByRole('spinbutton', { name: 'Tono (semitonos)' });
    await user.clear(pitch);
    await user.type(pitch, '7');
    await user.click(screen.getByRole('button', { name: 'Generar' }));
    expect(tts.start).toHaveBeenCalledWith({
      text: 'Hola, mundo.',
      voice_id: 'es_ES-davefx-medium',
      speaker: 0,
      length_scale: null,
      sentence_silence: 0.2,
      model_id: MODEL_ID,
      conversion: {
        pitch: 7,
        f0_method: 'rmvpe',
        index_rate: 0.3,
        protect: 0.33,
        volume_envelope: 1,
      },
    });
  });

  it('elegir «Ninguno» genera solo la voz base', async () => {
    const user = userEvent.setup();
    setup([], [model()]);
    tts.start.mockResolvedValue({ ok: true, data: synthesis() });
    render(<TtsPanel />);
    await screen.findByRole('option', { name: 'Ashley v2' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Tu modelo' }), '');
    await user.type(screen.getByRole('textbox', { name: 'Texto' }), 'Hola');
    await user.click(screen.getByRole('button', { name: 'Generar' }));
    expect(tts.start.mock.calls[0]?.[0]).toMatchObject({ model_id: null, conversion: null });
  });

  it('muestra tu voz y la voz base para comparar', async () => {
    setup([withModel()]);
    render(<TtsPanel />);
    const mine = (await screen.findByLabelText('Audio con tu voz (Ashley v2)')) as HTMLAudioElement;
    expect(mine.getAttribute('src')).toBe(`voicelab-media://tts/${ID}`);
    const base = screen.getByLabelText('Voz base Davefx (España)') as HTMLAudioElement;
    expect(base.getAttribute('src')).toBe(`voicelab-media://tts/${ID}/base`);
    expect(screen.getByText(/Tu voz con «Ashley v2»/)).toBeTruthy();
    expect(screen.getByText(/3 fragmentos/)).toBeTruthy();
    expect(screen.getByText(/en CPU/)).toBeTruthy();
    expect(screen.getByText(/modelo «Ashley v2» \(tono \+7\)/)).toBeTruthy();
  });

  it('si falla la conversión lo dice y no ofrece ningún audio como tu voz', async () => {
    setup([
      withModel({
        job: job({
          status: 'failed',
          error_code: 'conversion:convert_failed',
          error_message: 'Falló la conversión con tu modelo (Applio): Applio terminó con error.',
        }),
        failed_stage: 'conversion',
        output_path: null,
        result: null,
      }),
    ]);
    render(<TtsPanel />);
    expect(await screen.findByText(/Falló la conversión con tu modelo/)).toBeTruthy();
    expect(screen.getByText(/no se pudo pasar a tu voz/)).toBeTruthy();
    expect(screen.queryByLabelText(/Audio con tu voz/)).toBeNull();
    expect(screen.queryByLabelText(/Voz base Davefx/)).toBeNull();
  });
});
