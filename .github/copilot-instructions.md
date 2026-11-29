# Voice Lab - instrucciones permanentes para Copilot

Responde siempre en espanol.

## Producto

App de escritorio local para Windows (GPU AMD) que permite:
- Subir grabaciones de voz propias y entrenar un modelo de voz (RVC).
- Funcion A: texto -> TTS (Piper) -> conversion al modelo del usuario -> audio.
- Funcion B: audio externo -> conversion al modelo del usuario -> audio.
Todo funciona sin internet una vez instalado.

## Arquitectura (no cambiar sin registrarlo en docs/DECISIONS.md)

- `desktop/`: Electron + React + TypeScript, creado con electron-vite.
  - `contextIsolation=true`, `nodeIntegration=false`, `sandbox=true`.
  - El renderer solo habla con el proceso main por IPC (preload con API minima y tipada). El renderer NUNCA llama directamente a Python.
  - El main arranca y detiene el servicio Python y reenvia llamadas HTTP a `127.0.0.1` con un token aleatorio generado en cada arranque.
- `ai-service/`: Python + FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic + SQLite. Es duenio de la base de datos, los archivos y la cola de trabajos.
  - Escucha SOLO en `127.0.0.1`, puerto configurable.
  - Trabajos largos: devuelven `job_id`; se ejecutan en procesos/hilos fuera del hilo de la API; estados `queued`, `running`, `succeeded`, `failed`, `cancelled`; progreso real o "indeterminado".
- `engines/applio/`: Applio instalado en su propio venv (NO en el de ai-service). Se ejecuta como subproceso con lista de argumentos (nunca un string de shell). Commit fijado en `docs/VERSIONS.md`.
- `engines/piper/`: Piper y voces en espanol, aislado igual.
- Adaptadores en `ai-service/app/engines/`: `VoiceConversionEngine`, `VoiceTrainingEngine`, `TextToSpeechEngine`, `ComputeBackend`.
- Datos del usuario en una carpeta configurable FUERA del codigo (por defecto `%APPDATA%/VoiceLab/storage` en Windows, `./storage-dev` en desarrollo). Subcarpetas: datasets, experiments, models, inputs, outputs, temp, logs, db.
- FFmpeg/ffprobe para leer, convertir y analizar audio.

## Reglas obligatorias

1. Nunca modificar los audios originales: trabajar sobre copias.
2. No subir audios, modelos, datasets, venvs, node_modules ni secretos a git. Revisar `.gitignore` antes de cada commit.
3. No inventar resultados: si no ejecutaste una prueba, dilo.
4. No decir que se uso GPU si el calculo fue en CPU.
5. No mostrar barras de progreso falsas.
6. No descargar pesos de modelos sin registrar URL oficial, licencia y SHA-256 en `THIRD_PARTY_NOTICES.md`.
7. No cambiar versiones de dependencias sin actualizar `docs/VERSIONS.md`.
8. No borrar ni reescribir funciones que ya funcionan sin explicarlo.
9. Validar todas las rutas de archivo (sin path traversal) y entradas.
10. Cada paso termina con: codigo, pruebas que pasan (pytest / vitest), README o docs actualizados, entrada en `CHANGELOG.md` y `HANDOFF.md` actualizado. Luego proponer el mensaje de commit.

## Al empezar cualquier tarea

Leer `HANDOFF.md`, `docs/VERSIONS.md` y el bloque correspondiente de `docs/GUIA_COPILOT.txt`. Ejecutar las pruebas existentes antes de tocar codigo y reportar si alguna falla.

Si `HANDOFF.md` tiene una seccion "LEER PRIMERO" con una prueba pendiente de la usuaria, empezar por ahi: cuando diga "continuemos" o "sigue", guiarla paso a paso para hacer esa prueba y no avanzar de paso hasta que confirme el resultado.

## Cuando un paso diga [TU PRUEBA]

Detenerte, explicarle a la usuaria exactamente que ejecutar en su PC y que resultado esperar, y esperar a que pegue la salida antes de continuar.
