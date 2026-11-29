import { mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { readDataDirConfig, validateDataDir, writeDataDirConfig } from './data-dir';

let sandbox: string;

beforeEach(() => {
  sandbox = mkdtempSync(join(tmpdir(), 'voicelab-datadir-'));
});
afterEach(() => rmSync(sandbox, { recursive: true, force: true }));

describe('validateDataDir', () => {
  it('acepta una carpeta nueva fuera del programa y no deja archivos de prueba', () => {
    const target = join(sandbox, 'datos');
    expect(validateDataDir(target, [join(sandbox, 'programa')])).toBeNull();
    expect(readdirSync(target)).toEqual([]);
  });

  it('rechaza rutas relativas y carpetas dentro del programa', () => {
    expect(validateDataDir('datos', [])).toMatch(/ruta completa/);
    const program = join(sandbox, 'programa');
    expect(validateDataDir(program, [program])).toMatch(/programa/);
    expect(validateDataDir(join(program, 'storage'), [program])).toMatch(/programa/);
  });

  it('no confunde carpetas con prefijo parecido', () => {
    const program = join(sandbox, 'programa');
    expect(validateDataDir(join(sandbox, 'programa-datos'), [program])).toBeNull();
  });

  it('rechaza una ruta que es un archivo', () => {
    const file = join(sandbox, 'archivo.txt');
    writeFileSync(file, 'x');
    expect(validateDataDir(file, [])).toMatch(/no puede escribir/);
  });
});

describe('configuración guardada', () => {
  it('guarda y lee la carpeta elegida', () => {
    const dataDir = join(sandbox, 'datos');
    writeDataDirConfig(sandbox, { dataDir });
    expect(readDataDirConfig(sandbox)).toEqual({ dataDir });
    writeDataDirConfig(sandbox, {});
    expect(readDataDirConfig(sandbox)).toEqual({});
  });

  it('ignora archivos dañados o rutas relativas', () => {
    writeFileSync(join(sandbox, 'voicelab-config.json'), '{roto');
    expect(readDataDirConfig(sandbox)).toEqual({});
    writeFileSync(join(sandbox, 'voicelab-config.json'), JSON.stringify({ dataDir: 'rel' }));
    expect(readDataDirConfig(sandbox)).toEqual({});
  });
});
