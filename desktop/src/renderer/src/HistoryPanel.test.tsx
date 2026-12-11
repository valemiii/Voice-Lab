import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Conversion, Job, TtsSynthesis, VoiceModel } from '../../shared/voice-lab-api';
import { parseServiceDate } from './dates';
import { HistoryPanel } from './HistoryPanel';

const CONV_ID = '11111111-1111-4111-8111-111111111111';
const TTS_ID = '22222222-2222-4222-8222-222222222222';
const BASE_ID = '33333333-3333-4333-8333-333333333333';
const MODEL_ID = '44444444-4444-4444-8444-444444444444';
const PARAMS = {
  pitch: -2,
  f0_method: 'rmvpe' as const,
  index_rate: 0.3,
  protect: 0.33,
  volume_envelope: 1,
};

function job(overrides: Partial<Job> = {}): Job {
  return {
    id: '55555555-5555-4555-8555-555555555555',
    type: 'convert_audio',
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

const MODEL: VoiceModel = {
  id: MODEL_ID,
  name: 'Ashley v2',
  project_id: MODEL_ID,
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
};

function conversion(overrides: Partial<Conversion> = {}): Conversion {
  return {
    id: CONV_ID,
    model_id: MODEL_ID,
    model_name: 'Ashley v2',
    original_name: 'cancion.mp3',
    parameters: PARAMS,
    job: job(),
    created_at: '2026-12-03 15:00:00',
    output_path: `outputs/${CONV_ID}/cancion - Ashley v2.wav`,
    duration_seconds: 12,
    device: 'cpu',
    result: null,
    ...overrides,
  };
}

function tts(overrides: Partial<TtsSynthesis> = {}): TtsSynthesis {
  return {
    id: TTS_ID,
    engine: 'piper',
    voice_id: 'es_ES-davefx-medium',
    text: 'Hola soy la Ashley',
    parameters: {
      speaker: 0,
      length_scale: null,
      sentence_silence: 0.2,
      voice_label: 'Davefx (España)',
      conversion: { ...PARAMS, pitch: 5 },
    },
    job: job({ type: 'synthesize_with_model' }),
    model_id: MODEL_ID,
    model_name: 'Ashley v2',
    failed_stage: null,
    created_at: '2026-12-06 23:08:05',
    output_path: `outputs/tts/${TTS_ID}/Hola - Ashley v2.wav`,
    duration_seconds: 1.5,
    result: {
      engine_version: '1.8.0',
      device: 'cpu',
      voice: {
        id: 'es_ES-davefx-medium',
        label: 'Davefx (España)',
        language: 'es_ES',
        license: 'CC0',
      },
      output: { file: 'Hola - Ashley v2.wav', duration_seconds: 1.5, sample_rate: 40000 },
      base: { file: 'speech.wav', duration_seconds: 1.5, sample_rate: 22050 },
      engine_seconds: 1,
      total_seconds: 40,
    },
    ...overrides,
  };
}

const baseOnly = tts({
  id: BASE_ID,
  text: 'Solo la voz base',
  model_id: null,
  model_name: null,
  parameters: { speaker: 0, length_scale: null, sentence_silence: 0.2 },
  created_at: '2026-12-05 10:00:00',
  result: { ...tts().result!, base: undefined },
});

let api: {
  conversions: Record<string, ReturnType<typeof vi.fn>>;
  tts: Record<string, ReturnType<typeof vi.fn>>;
  models: Record<string, ReturnType<typeof vi.fn>>;
};

function setup(conversions: Conversion[], syntheses: TtsSynthesis[]) {
  api = {
    conversions: {
      list: vi.fn().mockResolvedValue({ ok: true, data: conversions }),
      fileUrl: vi.fn((id: string, which: string) => `voicelab-media://conversion/${id}/${which}`),
      showResult: vi.fn().mockResolvedValue({ ok: true, data: null }),
      repeat: vi.fn().mockResolvedValue({ ok: true, data: conversion() }),
      remove: vi.fn().mockResolvedValue({ ok: true, data: null }),
    },
    tts: {
      list: vi.fn().mockResolvedValue({ ok: true, data: syntheses }),
      fileUrl: vi.fn((id: string, which?: string) =>
        which === 'base' ? `voicelab-media://tts/${id}/base` : `voicelab-media://tts/${id}`,
      ),
      showResult: vi.fn().mockResolvedValue({ ok: true, data: null }),
      start: vi.fn().mockResolvedValue({ ok: true, data: tts() }),
      remove: vi.fn().mockResolvedValue({ ok: true, data: null }),
    },
    models: { list: vi.fn().mockResolvedValue({ ok: true, data: [MODEL] }) },
  };
  const jobs = { get: vi.fn().mockReturnValue(new Promise(() => undefined)), cancel: vi.fn() };
  Object.defineProperty(window, 'voiceLab', { configurable: true, value: { ...api, jobs } });
}

function items() {
  return screen.getAllByRole('listitem');
}

describe('Historial', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('las fechas del servicio (UTC sin zona) se leen como UTC', () => {
    expect(parseServiceDate('2026-12-06 23:08:05').toISOString()).toBe('2026-12-06T23:08:05.000Z');
    expect(parseServiceDate('2026-12-06T23:08:05+00:00').toISOString()).toBe(
      '2026-12-06T23:08:05.000Z',
    );
  });

  it('junta conversiones y textos, del más reciente al más antiguo, con su reproductor', async () => {
    setup([conversion()], [tts(), baseOnly]);
    render(<HistoryPanel />);
    await screen.findByText('cancion.mp3');
    const titles = items().map((item) => item.querySelector('strong')?.textContent);
    expect(titles).toEqual(['«Hola soy la Ashley»', '«Solo la voz base»', 'cancion.mp3']);

    // Texto con modelo: voz base y tu voz para alternar.
    const first = items()[0]!;
    expect(within(first).getByRole('radio', { name: 'Voz base' })).toBeTruthy();
    expect(within(first).getByRole('radio', { name: 'Tu voz' })).toBeTruthy();
    expect(first.querySelector('audio')?.getAttribute('src')).toBe(
      `voicelab-media://tts/${TTS_ID}`,
    );
    expect(within(first).getByText(/tono \+5/)).toBeTruthy();
    // Solo voz base: un único audio, sin alternar.
    expect(within(items()[1]!).queryByRole('radio')).toBeNull();
    expect(within(items()[1]!).getByText('Sin modelo (solo voz base)')).toBeTruthy();
    // Conversión: original y resultado.
    const last = items()[2]!;
    expect(within(last).getByRole('radio', { name: 'Original' })).toBeTruthy();
    expect(last.querySelector('audio')?.getAttribute('src')).toBe(
      `voicelab-media://conversion/${CONV_ID}/output`,
    );
  });

  it('filtra por tipo, modelo y fecha', async () => {
    const user = userEvent.setup();
    setup([conversion()], [tts(), baseOnly]);
    render(<HistoryPanel />);
    await screen.findByText('cancion.mp3');

    await user.selectOptions(screen.getByRole('combobox', { name: 'Tipo' }), 'conversion');
    expect(items()).toHaveLength(1);
    await user.selectOptions(screen.getByRole('combobox', { name: 'Tipo' }), 'all');

    await user.selectOptions(
      screen.getByRole('combobox', { name: 'Filtrar por modelo' }),
      '__none__',
    );
    expect(items().map((item) => item.querySelector('strong')?.textContent)).toEqual([
      '«Solo la voz base»',
    ]);
    await user.selectOptions(
      screen.getByRole('combobox', { name: 'Filtrar por modelo' }),
      'Ashley v2',
    );
    expect(items()).toHaveLength(2);
    await user.selectOptions(screen.getByRole('combobox', { name: 'Filtrar por modelo' }), '');

    await user.type(screen.getByLabelText('Desde'), '2026-12-04');
    await user.type(screen.getByLabelText('Hasta'), '2026-12-05');
    expect(items().map((item) => item.querySelector('strong')?.textContent)).toEqual([
      '«Solo la voz base»',
    ]);
    await user.clear(screen.getByLabelText('Desde'));
    await user.type(screen.getByLabelText('Desde'), '2026-12-10');
    await user.clear(screen.getByLabelText('Hasta'));
    expect(screen.getByText('Ningún registro coincide con los filtros.')).toBeTruthy();
  });

  it('repite una conversión con otro tono desde la copia guardada', async () => {
    const user = userEvent.setup();
    setup([conversion()], []);
    render(<HistoryPanel />);
    await user.click(await screen.findByRole('button', { name: 'Repetir con otros ajustes' }));
    const pitch = screen.getByRole('spinbutton', { name: 'Tono (semitonos)' });
    expect((pitch as HTMLInputElement).value).toBe('-2');
    await user.clear(pitch);
    await user.type(pitch, '4');
    await user.click(screen.getByRole('button', { name: 'Repetir' }));
    expect(api.conversions.repeat).toHaveBeenCalledWith(CONV_ID, {
      ...PARAMS,
      pitch: 4,
      model_id: MODEL_ID,
    });
    expect(await screen.findByText(/trabajo nuevo con estos ajustes/)).toBeTruthy();
    expect(api.conversions.list).toHaveBeenCalledTimes(2);
  });

  it('repite un texto a voz con el mismo texto y voz', async () => {
    const user = userEvent.setup();
    setup([], [tts()]);
    render(<HistoryPanel />);
    await user.click(await screen.findByRole('button', { name: 'Repetir con otros ajustes' }));
    await user.click(screen.getByRole('button', { name: 'Repetir' }));
    expect(api.tts.start).toHaveBeenCalledWith({
      text: 'Hola soy la Ashley',
      voice_id: 'es_ES-davefx-medium',
      speaker: 0,
      length_scale: null,
      sentence_silence: 0.2,
      model_id: MODEL_ID,
      conversion: { ...PARAMS, pitch: 5 },
    });
  });

  it('borra un registro solo tras confirmar', async () => {
    const user = userEvent.setup();
    setup([conversion()], [tts()]);
    const confirm = vi
      .spyOn(window, 'confirm')
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true);
    render(<HistoryPanel />);
    await screen.findByText('cancion.mp3');
    const button = within(items()[1]!).getByRole('button', { name: 'Borrar' });
    await user.click(button);
    expect(api.conversions.remove).not.toHaveBeenCalled();
    await user.click(button);
    expect(confirm.mock.calls[1]?.[0]).toMatch(/el modelo y tus archivos originales no se tocan/);
    expect(api.conversions.remove).toHaveBeenCalledWith(CONV_ID);
    expect(await screen.findByText('Registro borrado.')).toBeTruthy();
    await user.click(within(items()[0]!).getByRole('button', { name: 'Abrir carpeta' }));
    expect(api.tts.showResult).toHaveBeenCalledWith(TTS_ID);
  });

  it('un fallo de conversión lo dice y no ofrece audio; uno en curso no se puede borrar', async () => {
    setup(
      [conversion({ job: job({ status: 'running', progress: null }), output_path: null })],
      [
        tts({
          job: job({ status: 'failed', error_code: 'conversion:convert_failed' }),
          failed_stage: 'conversion',
          output_path: null,
          result: null,
        }),
      ],
    );
    render(<HistoryPanel />);
    expect(await screen.findByText(/Falló la conversión con tu modelo/)).toBeTruthy();
    expect(items()[0]!.querySelector('audio')).toBeNull();
    const running = items().find((item) => item.textContent?.includes('cancion.mp3'))!;
    expect(
      (within(running).getByRole('button', { name: 'Borrar' }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it('historial vacío', async () => {
    setup([], []);
    render(<HistoryPanel />);
    expect(await screen.findByText('Aún no hay nada en el historial')).toBeTruthy();
  });
});
