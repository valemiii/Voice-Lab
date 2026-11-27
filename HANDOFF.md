# HANDOFF - estado real de Voice Lab

Ultimo bloque/paso implementado: Bloque A / Paso 4 (validacion pendiente)
Commit / etiqueta: pendiente
Fecha: 2026-11-27

## Mi equipo

Windows: Windows 11 Home (build 26200) | CPU: AMD Ryzen 5 5500U | GPU: AMD Radeon(TM) Graphics | VRAM: 2.00 GB informados por WMI, pendiente confirmar | Driver AMD: 31.0.21024.2004 | Backend validado: ninguno

## Que funciona de verdad (probado)

- Estructura y documentos iniciales del repositorio.
- Reglas `.gitignore` para excluir audios, modelos, datos locales y entornos.
- Diagnostico ejecutado por la usuaria y datos registrados en `docs/HARDWARE_REPORT.md`.
- Aplicacion Electron + React que muestra Inicio y permite navegar por las ocho pantallas.
- Preload tipado con `contextIsolation=true`, `nodeIntegration=false` y `sandbox=true`.
- Cierre de la ventana probado por la usuaria; la instancia de desarrollo termino sin procesos residuales.

## Implementado en el Paso 4 (validacion parcial)

- Servicio FastAPI con `/health` publico y `/diagnostics` protegido por token de sesion.
- Electron genera el token al iniciar, lanza el Python aislado, comprueba que `/health` pertenece al proceso hijo y comunica el estado a Inicio.
- El proceso principal termina el servicio al cerrar la aplicacion; una falla de Python deja la ventana abierta y muestra el motivo.
- Entorno instalable mediante `scripts/setup_ai_service.ps1`; pruebas API escritas en `ai-service/tests/test_api.py`.
- El preload no expone el token, HTTP, archivos ni Node.js. Ventanas emergentes y navegacion externa quedan bloqueadas.
- `npm run dev` usa `desktop/scripts/start-dev.mjs`, que elimina `ELECTRON_RUN_AS_NODE` del entorno hijo para evitar iniciar Electron en modo Node.

## Que esta simulado o pendiente

- El servicio Python, su inicio/cierre y la indicacion visual estan implementados. La API aun no se pudo ejecutar localmente.
- Se requiere Python 3.11 instalado y ejecutar `scripts/setup_ai_service.ps1`; el equipo reporta Python 3.15 y no se debe reutilizar para este venv.
- El lanzador `py.exe` y el alias `python.exe` de WindowsApps no pudieron ejecutarse desde este entorno; no existe `ai-service/.venv`.
- Electron quedó instalado con `npm ci` normal, pero Windows bloquea el sandbox de Chromium al leer `node_modules/electron/dist`, incluso tras conceder lectura al SID ALL APPLICATION PACKAGES en esa carpeta.
- Esta sesión define `ELECTRON_RUN_AS_NODE=1`; al quitarlo solo para el comando, el error de `ipcMain` desaparece y se revela el bloqueo AppContainer descrito arriba.
- Motores de voz, gestion de proyectos, almacenamiento y funciones de IA siguen pendientes.
- La VRAM de 2.00 GB es el valor reportado por WMI y no se ha confirmado independientemente.
- Compatibilidad de CPU, DirectML, ROCm y ZLUDA pendiente de evidencia.

## Como instalar y ejecutar (comandos exactos)

```powershell
Set-Location .
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_ai_service.ps1
Set-Location .\ai-service
.\.venv\Scripts\python.exe -m pytest
Set-Location ..
Set-Location .\desktop
npm ci
npm run lint
npm test
npm run build
npm run dev
```

## Pruebas ejecutadas y resultado

| Prueba | Comando | Resultado |
|---|---|---|
| Pruebas existentes antes del Paso 1 | No habia suite ni configuracion de pruebas | No disponible; no habia pruebas que ejecutar |
| Pruebas existentes antes del Paso 3 | No habia manifiesto ni suite TypeScript | No disponible; no habia pruebas que ejecutar |
| Patrones de exclusion | `git check-ignore --no-index -v -- sample.wav sample.mp3 sample.flac sample.m4a model.pth model.index model.onnx model.ckpt venv/pyvenv.cfg .venv/pyvenv.cfg node_modules/package.json engines/applio/runtime/file storage-dev/file` | Aprobado; todos los ejemplos quedaron ignorados |
| Estado del repositorio | `git status --short` | Aprobado; no aparecen audios, modelos ni entornos |
| Sintaxis del script de diagnostico | Parser de PowerShell | Aprobada |
| Diagnostico de hardware [TU PRUEBA] | `.\scripts\diagnose_hardware.ps1` | Ejecutado por la usuaria; informe recibido y registrado |
| Lint, formato y tipos | `npm run lint` | Aprobado con Node 22.23.5 |
| Pruebas de interfaz | `npm test` | Aprobadas; 3 pruebas |
| Build | `npm run build` | Aprobado con Node 22.23.5 |
| Vitest tras el Paso 4 | `npm.cmd test` (Node 26.3.0) | Aprobado; 3 pruebas |
| Lint y tipos tras el Paso 4 | `npm.cmd run lint` (Node 26.3.0) | Aprobado |
| Build tras el Paso 4 | `npm.cmd run build` (Node 26.3.0) | Aprobado; no valida el binario de Electron ni el proceso Python |
| Pruebas de API | `ai-service/.venv/Scripts/python.exe -m pytest` | No ejecutadas; Python 3.11 y el entorno virtual no están disponibles |
| Arranque/cierre con Electron | `npm.cmd run dev` | El wrapper quitó `ELECTRON_RUN_AS_NODE`; Windows bloqueó el proceso AppContainer al leer `node_modules/electron/dist`. La concesión temporal de lectura no resolvió el bloqueo y se revirtió; no se desactivó el sandbox |
| Preparación del venv | `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_ai_service.ps1` | Bloqueada: `py.exe` no pudo ejecutarse; no se creó el venv |
| Ventana y cierre | `npm run dev`; cerrar la ventana | La ventana mostro Inicio; proceso dev termino con codigo 0 y no quedaron procesos Electron/electron-vite |
| Servicio FastAPI / Electron (Paso 4) | No ejecutado en esta entrega | Pendiente; no se instaló Python 3.11 ni dependencias |

## Errores conocidos

- Los archivos `.github/copilot-instructions.md`, `docs/GUIA_COPILOT.txt` y `HANDOFF.md` no existian al comenzar el Paso 1; los dos primeros se incorporaron en este paso.
- ESLint analiza configuraciones JavaScript; TypeScript 7 se valida con `tsc` porque typescript-eslint 8.74.0 aun no declara soporte de TypeScript 7.
- Las validaciones nuevas de escritorio se ejecutaron con Node 26.3.0, no con el Node 22.23.5 fijado; repetirlas con la versión objetivo cuando esté disponible.

## Motores y pesos externos (version, URL, licencia)

- No se han instalado motores ni descargado pesos.

## Siguiente paso

Preparar el venv Python 3.11 y ejecutar los comandos anteriores; confirmar que abrir/cerrar la app inicia/detiene el proceso Python. Si todo pasa, continuar con el PASO 5.
