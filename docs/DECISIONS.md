# Decisiones de arquitectura

## 2026-11-27 - Arquitectura inicial

- Electron + React + TypeScript para la aplicacion de escritorio.
- Un servicio Python local con FastAPI, Pydantic v2, SQLAlchemy 2, Alembic y SQLite.
- Applio/RVC y Piper se ejecutaran aislados en entornos propios.
- La comunicacion local entre Electron y Python se limitara a `127.0.0.1` y usara un token aleatorio por arranque.
- Los datos del usuario se almacenaran fuera del codigo.

Estas decisiones registran la arquitectura definida en la guia; no implican que los componentes esten implementados o validados.

## 2026-11-27 - Lint y TypeScript 7

- Se fija TypeScript 7.0.2, la ultima version estable seleccionada para el proyecto.
- `typescript-eslint` 8.74.0 declara soporte de TypeScript menor que 6.1.0; por eso ESLint analiza los archivos JavaScript de configuracion y `tsc` valida los archivos TypeScript/TSX. Prettier revisa todos los archivos compatibles.
- La interfaz usa fuentes del sistema y no carga recursos remotos, para conservar el funcionamiento sin internet.

## 2026-12-01 - Applio v3.7.2 en modo CPU

- Se fija Applio v3.7.2 (commit `445b0f6`), Python 3.12 en venv propio.
- Se instala solo `requirements-engine.txt` (sin Gradio) y sin paquetes NVIDIA; `onnxruntime` CPU en lugar de `onnxruntime-gpu`; PyTorch CPU. La aceleracion AMD queda para el Paso 12.
- Detalles en `docs/ENGINE_DECISION.md`.
