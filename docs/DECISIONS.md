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

## 2026-12-01 - Preparación del dataset (Paso 13)

- Nueva tabla `experiments` (migración `0002`): cada preparación vive en `experiments/<id>/` y su detalle en `manifest.json`. El estado sale del trabajo; el proceso hijo no escribe en la base.
- Applio escribe en `experiments/<id>/applio` mediante su variable `APPLIO_LOGS_DIR`; el nombre de modelo interno es siempre `model`.
- Las grabaciones se convierten a WAV float antes de Applio porque su preprocesado no lee M4A.
- Trazabilidad: Applio nombra los segmentos `<sid>_<idx0>_<idx1>.wav`, con `idx0` = orden de `os.walk` sobre `input/`; Voice Lab calcula ese mismo orden y lo guarda en el manifiesto.
- Applio puede salir con código 0 aunque falle: se considera fallo si no hay segmentos.
- Se usa la mitad de los núcleos de CPU para que el equipo siga respondiendo.

## 2026-12-01 - Extracción de características (Paso 14)

- Solo se ofrece el extractor `contentvec` (el único descargado y verificado); métodos de tono rmvpe (por defecto), fcpe y crepe, tal como los lista `core.py extract --help`.
- No repetir: `extraction.json` guarda una huella SHA-256 de (hashes de segmentos + parámetros + commit de Applio). Si coincide y los archivos siguen ahí, la API responde 200 sin crear trabajo.
- Se ejecuta en CPU (`--gpu` no se pasa; Applio usa CPU por defecto y PyTorch está instalado en versión CPU). `extraction.json` registra `device: cpu`.

## 2026-12-03 - Aceleración AMD (Paso 12)

- `ai-service/app/engines/compute.py`: `ComputeBackend` (CPU, GPU AMD ROCm/ZLUDA, DirectML), `detect_hardware()` (WMI + PyTorch del venv de Applio) y `list_supported_backends()`; `run_diagnostics()` es el trabajo `hardware_diagnostics` (`app/jobs/diagnostics.py`), pesado.
- Una GPU solo puede estar "available" si el PyTorch de Applio la soporta; hoy está instalado `2.11.0+cpu`. La GPU de la usuaria (gfx90c) se marca "unsupported" con el motivo (ver docs/HARDWARE_REPORT.md). No se instaló ni ROCm ni ZLUDA.
- Diagnóstico: la misma conversión real (10 s de tono con vibrato generado con FFmpeg, parámetros por defecto, modelo Listo más antiguo) en cada backend disponible; resultado en `<datos>/hardware_report.json`. Un backend que falla queda "failed" y no se puede elegir.
- El backend elegido se guarda en `app_settings.compute_backend` (por defecto `cpu`); si deja de estar disponible se vuelve a la CPU. Como solo la CPU funciona, convertir y entrenar no cambian.

## 2026-12-02 - Conversión de voz (Paso 10)

- Adaptador `ApplioConversionEngine` (`ai-service/app/engines/conversion/applio_adapter.py`). Parámetros expuestos: `--pitch` (-24..24), `--f0-method` (rmvpe, fcpe, crepe; los "hybrid" del --help no se ofrecen), `--index-rate` (0..1), `--protect` (0..0,5), `--volume-envelope` (0..1). Valores por defecto los de `core.py` (0, rmvpe, 0,3, 0,33, 1). El embedder es el que registra el modelo en `model.json`. Salida siempre WAV.
- La entrada se copia a `inputs/<id>/` y FFmpeg la pasa a WAV antes de Applio: Applio lee con soundfile, que no abre M4A.
- Éxito = código 0 + la línea "Conversion completed at ... in X seconds" + archivo no vacío + ffprobe lo valida. Applio falla con excepción (código 1).
- Dispositivo: Applio elige CUDA si PyTorch la tiene; si no, CPU. Voice Lab lee `torch/version.py` del venv de Applio: sin CUDA/HIP/ROCm/XPU registra `cpu`; si hubiera soporte de GPU registra `unknown` hasta validarlo (Paso 12).
- Applio 3.7.2 cambia "trained" por "added" en toda la ruta del índice: si la ruta contiene "trained" la conversión se rechaza con un mensaje claro.
- Convertir es trabajo pesado: espera a que termine un entrenamiento (comparten el límite de concurrencia).
- `conversions.voice_model_id` pasa a ser opcional con `ON DELETE SET NULL`: borrar un modelo no borra el historial (el nombre del modelo queda en `parameters_json`). No se puede borrar un modelo con una conversión en marcha.

## 2026-12-02 - Exportar modelo (Paso 16)

- El modelo exportado es el peso de inferencia `model_<e>e_<s>s.pth` que Applio guarda al entrenar (procedimiento oficial), copiado como `models/<id>/model.pth` tras comprobar su SHA-256 contra `training.json`. Nunca se usa un checkpoint G_/D_.
- Índice: el que creó `core.py train`; solo si falta se ejecuta `core.py index`.
- `model.json` guarda lo que devuelve `core.py model-information` sobre la copia exportada (épocas, frecuencia, etc.) y el SHA-256 de cada archivo; si épocas o frecuencia no coinciden con el entrenamiento, la exportación falla.
- Estado ready/invalid: sale del último trabajo de exportar o comprobar y de que los archivos sigan en su sitio. "Comprobar" no convierte audio: la conversión (Pasos 10-12) aún no está integrada, así que "probar con audio" queda pendiente.
- Borrar un modelo borra solo `models/<id>/`; el entrenamiento de origen se conserva y se puede volver a exportar.

## 2026-12-02 - Entrenamiento (Paso 15)

- Se entrena en CPU pasando `--gpu -` de forma explícita (en `rvc/train/train.py`, "-" = CPU). No hay backend de GPU validado (Pasos 10-12 pendientes); `training.json` registra `device: cpu`.
- Preentrenados HiFi-GAN por defecto de Applio (`--pretrained`, ya descargados y con SHA-256 en `THIRD_PARTY_NOTICES.md`). Vocoder `HiFi-GAN`, índice `Auto`.
- `--save-only-latest`: un solo checkpoint G_/D_ (~1,24 GB medido a 40 kHz). Applio siempre guarda además los pesos de inferencia `model_<e>e_<s>s.pth` (~53 MB) en cada guardado (`--save-every-weights` es un flag con valor por defecto True).
- Progreso: la barra de Applio incluye `epoch=N | step=S | ... batch=n/total`; el porcentaje es ((época-1) + lote/total) / épocas. Al continuar, empieza en las épocas ya hechas (es real: épocas completadas / total). Mientras Applio crea el índice el progreso es indeterminado.
- Continuar: `training_state.json` guarda la huella de la extracción con la que se creó el checkpoint y la última época guardada. Solo se puede continuar con la misma extracción; si no, se empieza de cero con `--cleanup` (y Voice Lab borra pesos e índice sueltos de intentos anteriores).
- Resultado: al terminar bien, los `model_*e_*s.pth` se mueven (sin renombrar) a `experiments/<id>/trainings/<run>/` y el índice se copia. El Paso 16 exportará desde ahí.
- `TrainingRun.status/started_at/finished_at` se copian del trabajo al consultarlo; la verdad es el trabajo.
- Lote sugerido: 2 con 8 GB de RAM o menos, 4 con más (en CPU el lote vive en la RAM). Máximo 16 en la app (Applio admite 50).
