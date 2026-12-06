import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Job, TtsSynthesis, TtsVoices } from '../../shared/voice-lab-api';
import { TtsPanel } from './TtsPanel';

const ID = '33333333-3333-4333-8333-333333333333';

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

function setup(list: TtsSynthesis[] = []) {
  tts = {
    voices: vi.fn().mockResolvedValue({ ok: true, data: VOICES }),
    list: vi.fn().mockResolvedValue({ ok: true, data: list }),
    start: vi.fn(),
    get: vi.fn(),
    fileUrl: vi.fn((id: string) => `voicelab-media://tts/${id}`),
    showResult: vi.fn().mockResolvedValue({ ok: true, data: null }),
  };
  const jobs = { get: vi.fn().mockReturnValue(new Promise(() => undefined)), cancel: vi.fn() };
  Object.defineProperty(window, 'voiceLab', { configurable: true, value: { tts, jobs } });
}

describe('Texto a voz (voz base)', () => {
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
});
