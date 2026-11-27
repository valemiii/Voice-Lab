import { spawn } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const projectDir = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const electronViteCli = resolve(projectDir, 'node_modules/electron-vite/bin/electron-vite.js');
const environment = Object.fromEntries(
  Object.entries(process.env).filter(([name]) => name.toUpperCase() !== 'ELECTRON_RUN_AS_NODE'),
);

const child = spawn(process.execPath, [electronViteCli, 'dev', ...process.argv.slice(2)], {
  cwd: projectDir,
  env: environment,
  stdio: 'inherit',
});

child.once('error', (error) => {
  console.error(`No se pudo iniciar electron-vite: ${error.message}`);
  process.exitCode = 1;
});

child.once('exit', (code, signal) => {
  process.exitCode = code ?? (signal ? 1 : 0);
});
