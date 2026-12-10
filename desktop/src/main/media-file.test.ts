// @vitest-environment node
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterAll, describe, expect, it } from 'vitest';
import { audioMimeType, fileResponse, parseRange } from './media-file';

const dir = mkdtempSync(join(tmpdir(), 'voicelab-media-'));
const file = join(dir, 'voz.wav');
writeFileSync(file, Buffer.from('0123456789'));

afterAll(() => rmSync(dir, { recursive: true, force: true }));

describe('archivos de audio con Range (saltar en la barra)', () => {
  it('interpreta los tramos admitidos', () => {
    expect(parseRange(null, 10)).toBeNull();
    expect(parseRange('bytes=0-', 10)).toEqual({ start: 0, end: 9 });
    expect(parseRange('bytes=2-5', 10)).toEqual({ start: 2, end: 5 });
    expect(parseRange('bytes=4-100', 10)).toEqual({ start: 4, end: 9 });
    expect(parseRange('bytes=-3', 10)).toEqual({ start: 7, end: 9 });
    expect(parseRange('bytes=-30', 10)).toEqual({ start: 0, end: 9 });
    for (const bad of [
      'bytes=10-',
      'bytes=5-2',
      'bytes=-',
      'bytes=-0',
      'items=0-1',
      'bytes=0-1,3-4',
    ]) {
      expect(parseRange(bad, 10)).toBe('invalid');
    }
  });

  it('responde 206 con el tramo pedido', async () => {
    const response = await fileResponse(file, 'bytes=2-5');
    expect(response.status).toBe(206);
    expect(response.headers.get('Content-Range')).toBe('bytes 2-5/10');
    expect(response.headers.get('Content-Length')).toBe('4');
    expect(response.headers.get('Accept-Ranges')).toBe('bytes');
    expect(response.headers.get('Content-Type')).toBe('audio/wav');
    expect(await response.text()).toBe('2345');
  });

  it('sin Range envía el archivo completo y anuncia que admite tramos', async () => {
    const response = await fileResponse(file, null);
    expect(response.status).toBe(200);
    expect(response.headers.get('Accept-Ranges')).toBe('bytes');
    expect(await response.text()).toBe('0123456789');
  });

  it('un tramo fuera del archivo es 416', async () => {
    const response = await fileResponse(file, 'bytes=20-');
    expect(response.status).toBe(416);
    expect(response.headers.get('Content-Range')).toBe('bytes */10');
  });

  it('tipo según la extensión', () => {
    expect(audioMimeType('a.MP3')).toBe('audio/mpeg');
    expect(audioMimeType('a.flac')).toBe('audio/flac');
    expect(audioMimeType('a.m4a')).toBe('audio/mp4');
    expect(audioMimeType('a.txt')).toBe('application/octet-stream');
  });
});
