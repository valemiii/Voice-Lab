import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { isAbsolute, join, relative, resolve } from 'node:path';
import { randomBytes } from 'node:crypto';

/**
 * La carpeta de datos se guarda en un archivo de Electron (userData), no en SQLite:
 * la base vive dentro de esa carpeta y no puede decir dónde está.
 */
export interface DataDirConfig {
  dataDir?: string;
}

const CONFIG_FILE = 'voicelab-config.json';

function isInside(child: string, parent: string): boolean {
  const rel = relative(resolve(parent), resolve(child));
  return rel === '' || (!rel.startsWith('..') && !isAbsolute(rel));
}

/** Devuelve un mensaje para la usuaria si la carpeta no sirve, o null si es válida. */
export function validateDataDir(candidate: string, forbiddenRoots: string[]): string | null {
  if (!candidate || !isAbsolute(candidate)) return 'Elige una carpeta con ruta completa.';
  const target = resolve(candidate);
  for (const root of forbiddenRoots) {
    if (isInside(target, root)) {
      return 'La carpeta de datos no puede estar dentro de la carpeta del programa.';
    }
  }
  try {
    mkdirSync(target, { recursive: true });
    const probe = join(target, `.voicelab-write-test-${randomBytes(6).toString('hex')}`);
    writeFileSync(probe, 'ok', { flag: 'wx' });
    rmSync(probe);
  } catch {
    return 'Voice Lab no puede escribir en esa carpeta.';
  }
  return null;
}

export function readDataDirConfig(configDir: string): DataDirConfig {
  try {
    const parsed: unknown = JSON.parse(readFileSync(join(configDir, CONFIG_FILE), 'utf8'));
    if (typeof parsed === 'object' && parsed !== null && 'dataDir' in parsed) {
      const { dataDir } = parsed as { dataDir: unknown };
      if (typeof dataDir === 'string' && isAbsolute(dataDir)) return { dataDir };
    }
  } catch {
    // Sin archivo o archivo dañado: se usa la carpeta predeterminada.
  }
  return {};
}

export function writeDataDirConfig(configDir: string, config: DataDirConfig): void {
  mkdirSync(configDir, { recursive: true });
  const target = join(configDir, CONFIG_FILE);
  const temporary = `${target}.tmp`;
  writeFileSync(temporary, JSON.stringify(config, null, 2));
  renameSync(temporary, target);
}
