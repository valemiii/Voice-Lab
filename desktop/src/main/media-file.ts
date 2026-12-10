import { createReadStream } from 'node:fs';
import { stat } from 'node:fs/promises';
import { extname } from 'node:path';
import { Readable } from 'node:stream';

/**
 * Respuesta HTTP de un archivo de audio con soporte de `Range` (206), para que el reproductor
 * pueda saltar a cualquier punto de la barra. Solo lo usa el protocolo voicelab-media, después
 * de que el servicio haya validado el id y la ruta.
 */

const MIME_TYPES: Record<string, string> = {
  '.wav': 'audio/wav',
  '.mp3': 'audio/mpeg',
  '.flac': 'audio/flac',
  '.m4a': 'audio/mp4',
};

export interface ByteRange {
  start: number;
  end: number;
}

/**
 * Interpreta una cabecera `Range` de un solo tramo (`bytes=a-b`, `bytes=a-`, `bytes=-n`).
 * null = sin cabecera (archivo completo); 'invalid' = no satisfacible (416).
 */
export function parseRange(header: string | null, size: number): ByteRange | null | 'invalid' {
  if (header === null || header.trim() === '') return null;
  const match = /^bytes=(\d*)-(\d*)$/.exec(header.trim());
  if (!match || (match[1] === '' && match[2] === '') || size === 0) return 'invalid';
  if (match[1] === '') {
    const suffix = Number(match[2]);
    if (suffix === 0) return 'invalid';
    return { start: Math.max(0, size - suffix), end: size - 1 };
  }
  const start = Number(match[1]);
  const end = match[2] === '' ? size - 1 : Math.min(Number(match[2]), size - 1);
  if (start >= size || end < start) return 'invalid';
  return { start, end };
}

export function audioMimeType(path: string): string {
  return MIME_TYPES[extname(path).toLowerCase()] ?? 'application/octet-stream';
}

export async function fileResponse(path: string, rangeHeader: string | null): Promise<Response> {
  const { size } = await stat(path);
  const range = parseRange(rangeHeader, size);
  const headers = new Headers({ 'Accept-Ranges': 'bytes', 'Content-Type': audioMimeType(path) });
  if (range === 'invalid') {
    headers.set('Content-Range', `bytes */${size}`);
    return new Response(null, { status: 416, headers });
  }
  const { start, end } = range ?? { start: 0, end: size - 1 };
  headers.set('Content-Length', String(size === 0 ? 0 : end - start + 1));
  if (range) headers.set('Content-Range', `bytes ${start}-${end}/${size}`);
  const body =
    size === 0
      ? null
      : (Readable.toWeb(createReadStream(path, { start, end })) as ReadableStream<Uint8Array>);
  return new Response(body, { status: range ? 206 : 200, headers });
}
