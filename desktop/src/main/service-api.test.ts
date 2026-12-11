import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  callService,
  guardIpc,
  InvalidIpcArgument,
  requireId,
  requireSeconds,
  toAbsolutePaths,
  toBackendChoice,
  toConversionInput,
  isAudioPath,
  toDatasetInput,
  toExtractInput,
  toModelExportInput,
  toPrepareInput,
  toProjectInput,
  toTrainingInput,
  toConversionRepeatInput,
  toTtsInput,
  trainingPlanQuery,
  toExportFormat,
  toExportTarget,
  toPresetInput,
} from './service-api';

const connection = { baseUrl: 'http://127.0.0.1:1', token: 'secreto' };
const ID = '3f2b8c1e-5d4a-4e6f-9a1b-2c3d4e5f6a7b';

afterEach(() => vi.unstubAllGlobals());

describe('validación de argumentos IPC', () => {
  it('valida repetir una conversión del historial', () => {
    const good = {
      model_id: '11111111-1111-4111-8111-111111111111',
      pitch: -3,
      f0_method: 'fcpe',
      index_rate: 0.5,
      protect: 0.33,
      volume_envelope: 1,
      source_path: 'C:\no\se\envia.wav',
    };
    expect(toConversionRepeatInput(good)).toEqual({
      model_id: good.model_id,
      pitch: -3,
      f0_method: 'fcpe',
      index_rate: 0.5,
      protect: 0.33,
      volume_envelope: 1,
    });
    for (const bad of [{ model_id: 'x' }, { pitch: 30 }, { f0_method: 'otro' }, { protect: 1 }]) {
      expect(() => toConversionRepeatInput({ ...good, ...bad })).toThrow(InvalidIpcArgument);
    }
  });

  it('valida el texto a voz (mismos límites que el servicio)', () => {
    const good = {
      text: 'Hola, ¿qué tal?',
      voice_id: 'es_ES-davefx-medium',
      speaker: 0,
      length_scale: null,
      sentence_silence: 0.2,
      otro: 'se ignora',
    };
    expect(toTtsInput(good)).toEqual({
      text: 'Hola, ¿qué tal?',
      voice_id: 'es_ES-davefx-medium',
      speaker: 0,
      length_scale: null,
      sentence_silence: 0.2,
      model_id: null,
      conversion: null,
    });
    expect(toTtsInput({ ...good, length_scale: 1.35 }).length_scale).toBe(1.35);
    // Paso 19: con modelo, los parámetros de conversión se validan como en «Convertir audio».
    const conversion = {
      pitch: 7,
      f0_method: 'rmvpe',
      index_rate: 0.3,
      protect: 0.33,
      volume_envelope: 1,
    };
    const withModel = { ...good, model_id: '11111111-1111-4111-8111-111111111111', conversion };
    expect(toTtsInput(withModel)).toMatchObject({ model_id: withModel.model_id, conversion });
    expect(toTtsInput({ ...good, conversion }).conversion).toBeNull();
    for (const bad of [
      { model_id: '../modelo' },
      { conversion: null },
      { conversion: { ...conversion, pitch: 25 } },
      { conversion: { ...conversion, f0_method: 'otro' } },
      { conversion: { ...conversion, index_rate: 2 } },
    ]) {
      expect(() => toTtsInput({ ...withModel, ...bad })).toThrow(InvalidIpcArgument);
    }
    for (const bad of [
      { text: '   ' },
      { text: 'x'.repeat(5001) },
      { text: 5 },
      { voice_id: '../voces' },
      { voice_id: '' },
      { speaker: -1 },
      { speaker: 0.5 },
      { length_scale: 3 },
      { length_scale: undefined },
      { sentence_silence: 2.5 },
    ]) {
      expect(() => toTtsInput({ ...good, ...bad })).toThrow(InvalidIpcArgument);
    }
  });

  it('valida la elección de backend', () => {
    expect(toBackendChoice('amd_gpu')).toEqual({ backend: 'amd_gpu' });
    for (const bad of ['', 'CPU', '../x', 'a'.repeat(41), 5, null]) {
      expect(() => toBackendChoice(bad)).toThrow(InvalidIpcArgument);
    }
  });

  it('valida los parámetros de conversión (rangos del --help de Applio)', () => {
    const good = {
      model_id: ID,
      source_path: 'C:/Audios/voz.m4a',
      pitch: -12,
      f0_method: 'fcpe',
      index_rate: 0.5,
      protect: 0.33,
      volume_envelope: 1,
      otro: 'se ignora',
    };
    expect(toConversionInput(good)).toEqual({
      model_id: ID,
      source_path: 'C:/Audios/voz.m4a',
      pitch: -12,
      f0_method: 'fcpe',
      index_rate: 0.5,
      protect: 0.33,
      volume_envelope: 1,
    });
    for (const bad of [
      { source_path: 'voz.wav' },
      { source_path: 'C:/Audios/voz.ogg' },
      { model_id: 'x' },
      { pitch: 25 },
      { pitch: 1.5 },
      { f0_method: 'hybrid[crepe+rmvpe]' },
      { index_rate: 1.1 },
      { protect: 0.6 },
      { volume_envelope: Number.NaN },
    ]) {
      expect(() => toConversionInput({ ...good, ...bad })).toThrow(InvalidIpcArgument);
    }
  });

  it('valida la extracción de características', () => {
    expect(toExtractInput({ f0_method: 'rmvpe', otro: 1 })).toEqual({ f0_method: 'rmvpe' });
    expect(() => toExtractInput({ f0_method: 'harvest' })).toThrow(InvalidIpcArgument);
    expect(() => toExtractInput(null)).toThrow(InvalidIpcArgument);
  });

  it('valida la exportación de un modelo', () => {
    expect(toModelExportInput({ name: 'Ashley', otro: 1 })).toEqual({ name: 'Ashley' });
    expect(toModelExportInput({})).toEqual({ name: '' });
    expect(() => toModelExportInput({ name: 5 })).toThrow(InvalidIpcArgument);
    expect(() => toModelExportInput('Ashley')).toThrow(InvalidIpcArgument);
  });

  it('valida los parámetros de entrenamiento', () => {
    const valid = {
      name: 'Mi voz',
      total_epoch: 20,
      batch_size: 2,
      save_every_epoch: 5,
      resume: false,
    };
    expect(toTrainingInput({ ...valid, extra: 1 })).toEqual(valid);
    expect(() => toTrainingInput({ ...valid, total_epoch: 0 })).toThrow(InvalidIpcArgument);
    expect(() => toTrainingInput({ ...valid, batch_size: 2.5 })).toThrow(InvalidIpcArgument);
    expect(() => toTrainingInput({ ...valid, batch_size: 17 })).toThrow(InvalidIpcArgument);
    expect(() => toTrainingInput({ ...valid, resume: 'si' })).toThrow(InvalidIpcArgument);
    expect(() => toTrainingInput({ ...valid, name: 3 })).toThrow(InvalidIpcArgument);
    expect(trainingPlanQuery(20, 5)).toBe('total_epoch=20&save_every_epoch=5');
    expect(() => trainingPlanQuery('20&x=1', 5)).toThrow(InvalidIpcArgument);
  });

  it('valida la preparación para entrenar', () => {
    expect(toPrepareInput({ sample_rate: 40000, excluded_file_ids: [ID], extra: 1 })).toEqual({
      sample_rate: 40000,
      excluded_file_ids: [ID],
    });
    expect(() => toPrepareInput({ sample_rate: 44100, excluded_file_ids: [] })).toThrow(
      InvalidIpcArgument,
    );
    expect(() => toPrepareInput({ sample_rate: 40000, excluded_file_ids: ['../x'] })).toThrow(
      InvalidIpcArgument,
    );
    expect(() => toPrepareInput({ sample_rate: 40000 })).toThrow(InvalidIpcArgument);
  });

  it('acepta solo UUID como identificador', () => {
    expect(requireId(ID)).toBe(ID);
    expect(() => requireId('../../etc')).toThrow(InvalidIpcArgument);
    expect(() => requireId(42)).toThrow(InvalidIpcArgument);
  });

  it('acepta solo rutas absolutas y quita duplicados', () => {
    expect(
      toAbsolutePaths(['C:\\voz\\a.wav', 'C:\\voz\\a.wav', 'relativa.wav', 5, '/home/x.flac']),
    ).toEqual(['C:\\voz\\a.wav', '/home/x.flac']);
    expect(() => toAbsolutePaths('C:\\a.wav')).toThrow(InvalidIpcArgument);
    expect(isAudioPath('C:\\voz\\A.WAV')).toBe(true);
    expect(isAudioPath('C:\\voz\\video.mkv')).toBe(false);
  });

  it('limita la duración del trabajo de prueba', () => {
    expect(requireSeconds(10)).toBe(10);
    for (const bad of [0, -1, 121, Number.NaN, '10', undefined]) {
      expect(() => requireSeconds(bad)).toThrow(InvalidIpcArgument);
    }
  });

  it('copia solo los campos conocidos', () => {
    expect(toProjectInput({ name: 'Voz', admin: true })).toEqual({
      name: 'Voz',
      description: null,
    });
    expect(toDatasetInput({ project_id: ID, name: 'D', extra: 1 })).toEqual({
      project_id: ID,
      name: 'D',
    });
    expect(() => toProjectInput('texto')).toThrow(InvalidIpcArgument);
    expect(() => toProjectInput({ name: 5 })).toThrow(InvalidIpcArgument);
  });

  it('convierte un argumento inválido en un error 400 sin llamar al servicio', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    const result = await guardIpc(() => callService(connection, 'GET', `/x/${requireId('mal')}`));
    expect(result).toEqual({ ok: false, status: 400, message: 'Identificador inválido' });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('callService', () => {
  it('envía el token y devuelve los datos', async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json([{ id: ID }]));
    vi.stubGlobal('fetch', fetchMock);

    const result = await callService(connection, 'GET', '/v1/projects');

    expect(result).toEqual({ ok: true, data: [{ id: ID }] });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('http://127.0.0.1:1/v1/projects');
    expect(init.headers).toEqual({ 'X-VoiceLab-Token': 'secreto' });
  });

  it('traslada los errores de validación del servicio', async () => {
    const body = {
      detail: 'Datos inválidos',
      errors: [{ field: 'name', message: 'Campo obligatorio' }],
    };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json(body, { status: 422 })));

    const result = await callService(connection, 'POST', '/v1/projects', {});

    expect(result).toEqual({
      ok: false,
      status: 422,
      message: 'Datos inválidos',
      errors: body.errors,
    });
  });

  it('responde 503 si el servicio no está listo o no contesta', async () => {
    expect(await callService(undefined, 'GET', '/v1/projects')).toMatchObject({
      ok: false,
      status: 503,
    });
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')));
    expect(await callService(connection, 'GET', '/v1/projects')).toMatchObject({
      ok: false,
      status: 503,
    });
  });

  it('acepta respuestas 204 sin cuerpo', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 204 })));
    expect(await callService(connection, 'DELETE', `/v1/projects/${ID}`)).toEqual({
      ok: true,
      data: null,
    });
  });
});

describe('exportar y perfiles (Paso 21)', () => {
  it('solo admite los tres formatos', () => {
    expect(toExportFormat('mp3')).toBe('mp3');
    expect(() => toExportFormat('exe')).toThrow(InvalidIpcArgument);
    expect(() => toExportFormat(undefined)).toThrow(InvalidIpcArgument);
  });

  it('solo permite sustituir la ruta que confirmó el diálogo', () => {
    expect(toExportTarget('C:/Audios/a.MP3', 'mp3')).toEqual({
      target_path: 'C:/Audios/a.MP3',
      overwrite: true,
    });
    expect(toExportTarget('C:/Audios/a.wav', 'mp3')).toEqual({
      target_path: 'C:/Audios/a.wav.mp3',
      overwrite: false,
    });
  });

  it('valida los parámetros del perfil y descarta campos desconocidos', () => {
    const parameters = {
      pitch: -5,
      f0_method: 'rmvpe',
      index_rate: 0.75,
      protect: 0.33,
      volume_envelope: 1,
    };
    expect(toPresetInput({ name: 'Joseph', parameters: { ...parameters, otro: 1 } })).toEqual({
      name: 'Joseph',
      parameters,
    });
    expect(() => toPresetInput({ name: 'x', parameters: { ...parameters, pitch: 30 } })).toThrow(
      InvalidIpcArgument,
    );
    expect(() => toPresetInput({ name: 'x' })).toThrow(InvalidIpcArgument);
  });
});
