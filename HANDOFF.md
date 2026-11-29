# HANDOFF - estado real de Voice Lab

Ultimo bloque/paso implementado: Bloque B / Paso 6 (almacenamiento de archivos)
Rama: `feature/bloque-b` | Paso 5 en `cb462ab`; Paso 6 en el commit siguiente
Fecha: 2026-11-28

## Mi equipo

Windows: Windows 11 Home (build 26200) | CPU: AMD Ryzen 5 5500U | GPU: AMD Radeon(TM) Graphics | VRAM: 2.00 GB informados por WMI, pendiente confirmar | Driver AMD: 31.0.21024.2004 | Backend validado: ninguno

## Que funciona de verdad (probado)

- Estructura, documentos iniciales y `.gitignore` (audios, modelos, datos locales y entornos excluidos).
- Diagnostico de hardware ejecutado por la usuaria (`docs/HARDWARE_REPORT.md`).
- Aplicacion Electron + React con Inicio y ocho pantallas; preload tipado con `contextIsolation=true`, `nodeIntegration=false` y `sandbox=true`.
- Python 3.11.9 instalado con `py install 3.11`; `ai-service/.venv` creado con `scripts/setup_ai_service.ps1`.
- Servicio FastAPI: `/health` publico; `/diagnostics` y `/v1/*` protegidos por token. Probado con pytest y arrancado de verdad con uvicorn.
- `npm run dev` (2026-11-28): Electron arranco, lanzo Python, el servicio aplico la migracion en `storage-dev/db/voicelab.db` y respondio `/health` y `/diagnostics` con el token. Tras cerrar no quedaron procesos uvicorn.
- Paso 5: SQLite + SQLAlchemy 2 + Alembic. La migracion `0001` crea Project, Dataset, DatasetFile, TrainingRun, VoiceModel, Job, Conversion, AudioAsset y AppSetting; `alembic check` no detecta diferencias con los modelos.
- Rutas `/v1/projects` y `/v1/datasets` (crear, listar, ver, borrar; filtro `?project_id=`). Los datos sobreviven a reiniciar el servicio (prueba automatica).
- Datos invalidos devuelven 422 `{"detail": "Datos inválidos", "errors": [{"field", "message"}]}` en español.
- Borrar un proyecto con datasets, o un dataset con grabaciones, devuelve 409 (no se dejan archivos huerfanos).
- Paso 6: `safe_path()` contra path traversal (incluye uniones de Windows), copias con nombre uuid que nunca sobrescriben, SHA-256 y rutas relativas. Dos archivos con el mismo nombre conviven (prueba automatica).
- Validacion de audio con ffprobe real: WAV, FLAC, MP3 y M4A generados con FFmpeg se leen; un MP3 renombrado a .wav, un texto renombrado, un archivo vacio y un .mkv se rechazan.
- Limpieza de `temp/` al arrancar y desde Configuracion; no toca datasets, models, outputs ni db, y quita una union sin borrar su destino (prueba automatica).
- Pantalla Configuracion con carpeta de datos, cambio por dialogo nativo, vuelta a la predeterminada y limpieza de temporales.
- [TU PRUEBA] 2026-11-28: la usuaria eligio otra carpeta desde Configuracion y se crearon las subcarpetas de datos en ella.
- Electron expone proyectos y datasets por IPC (`window.voiceLab.projects` / `.datasets`) con identificadores validados como UUID.

## Que esta simulado o pendiente

- [TU PRUEBA] Abrir la app con `npm run dev`, comprobar que Inicio muestra "Servicio de IA disponible" y que al cerrar la ventana no queda `python.exe` de uvicorn en el Administrador de tareas. La prueba automatica se corto a los 40 s; la ventana no fue vista por una persona.
- Aun no hay pantalla que use proyectos/datasets ni importacion de audio: llega en el Paso 8 (usara `store_copy` y `probe_audio`).
- Las fechas se guardan en UTC, pero SQLite las devuelve sin zona horaria.
- Motores de voz y cola de trabajos (Paso 7) pendientes.
- Compatibilidad de CPU, DirectML, ROCm y ZLUDA pendiente de evidencia. VRAM no confirmada.

## Como instalar y ejecutar (comandos exactos)

```powershell
py install 3.11
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_ai_service.ps1
Set-Location .\ai-service
.\.venv\Scripts\python.exe -m pytest
Set-Location ..\desktop
npm ci
npm run lint
npm test
npm run build
npm run dev
```

Migraciones desde la CLI (opcional; el servicio las aplica solo al arrancar):

```powershell
Set-Location .\ai-service
$env:PYTHONPATH='.'; .\.venv\Scripts\python.exe -m alembic upgrade head
```

## Pruebas ejecutadas y resultado

| Prueba | Comando | Resultado |
|---|---|---|
| Pruebas API (2026-11-28) | `ai-service/.venv/Scripts/python.exe -m pytest` | Aprobadas; 36 pruebas (Paso 5 + safe_path, copias, limpieza, uniones, ffprobe con audio real) |
| Migracion vs modelos | `alembic upgrade head` + `alembic check` en carpeta temporal | Aprobado; sin diferencias |
| Servicio real | uvicorn en 127.0.0.1 + `/health` y `/diagnostics` con token | Aprobado; Python 3.11.9, FFmpeg detectado, hardware "CPU" |
| Lint, formato y tipos | `npm run lint` (Node 26.3.0) | Aprobado |
| Pruebas de escritorio | `npm test` (Node 26.3.0) | Aprobadas; 18 pruebas (interfaz, Configuracion, IPC/servicio, carpeta de datos) |
| Build | `npm run build` (Node 26.3.0) | Aprobado |
| Arranque con Electron | `npm run dev` durante 35-40 s (Pasos 5 y 6) | Servicio arrancado, verificado por token y temp limpiado; sin procesos residuales |
| Patrones de exclusion | `git check-ignore` con ejemplos de audio, modelo y entornos | Aprobado (Paso 1) |
| Diagnostico de hardware [TU PRUEBA] | `.\scripts\diagnose_hardware.ps1` | Ejecutado por la usuaria (Paso 2) |

## Errores conocidos

- ESLint analiza configuraciones JavaScript; TypeScript 7 se valida con `tsc` porque typescript-eslint 8.74.0 aun no declara soporte de TypeScript 7.
- Las validaciones de escritorio se ejecutaron con Node 26.3.0, no con el Node 22.23.5 fijado.
- Pytest muestra un aviso de Starlette sobre `httpx` en `TestClient`; no afecta al resultado.
- Corregido en esta entrega: Electron comparaba el PID de `/health` con el del hijo, pero en Windows el `python.exe` del venv es un lanzador con otro PID y el servicio nunca se marcaba como disponible.

## Motores y pesos externos (version, URL, licencia)

- No se han instalado motores ni descargado pesos.

## Siguiente paso

PASO 7: cola de trabajos (JobManager en procesos aparte, `/v1/jobs/{id}`, cancelar, huerfanos a failed, trabajo "sleep" y componente JobStatus).
