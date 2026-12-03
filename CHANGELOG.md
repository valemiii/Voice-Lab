# Cambios

Los cambios importantes del proyecto se registran aqui.

## Sin publicar

### Agregado
- Paso 17 (parte automática): `tests/integration/` arranca el servicio real (uvicorn, como Electron) y recorre el flujo completo: importar, preparar, extraer, entrenar, exportar, convertir un audio externo, cerrar y abrir (todo sigue; originales intactos por SHA-256), audio corrupto, modelo alterado, cancelar y matar el proceso Python sin dejar procesos de Applio. `docs/INTEGRATION_REPORT.md` con la tabla de la prueba de la usuaria.
- Paso 12: aceleración. `ComputeBackend` con `detect_hardware()` (CPU, RAM, GPU por WMI con arquitectura por id PCI, PyTorch de Applio), `list_supported_backends()` (CPU siempre; GPU AMD ROCm/ZLUDA y DirectML con estado y motivo) y diagnóstico `hardware_diagnostics` que mide la misma conversión real en cada backend disponible y guarda `hardware_report.json`. Rutas `GET /v1/compute`, `POST /v1/compute/backend` (rechaza backends no disponibles o fallidos) y `POST /v1/compute/diagnostics`. Tarjeta "Aceleración" en Configuración. Investigación: la GPU de esta máquina (Vega integrada gfx90c) no tiene vía oficial en Applio 3.7.2 para Windows; se sigue en CPU (docs/HARDWARE_REPORT.md).
- Paso 11: pantalla "Convertir audio". Arrastrar o elegir un audio (WAV/MP3/FLAC/M4A), elegir un modelo Listo, ajustar tono, método de tono, intensidad del índice, protección de consonantes y envolvente de volumen, Convertir, seguir el trabajo (cancelable), escuchar el original y el resultado y abrir la carpeta del resultado en el Explorador. Últimas 10 conversiones con su estado. `GET /v1/conversions/{id}/files/{input|output}`; IPC `conversions:*` con validación de rangos en el proceso principal; el protocolo `voicelab-media://conversion/<id>/input|output` solo sirve archivos de la carpeta de datos.
- Paso 10: conversión de voz. Interfaz `VoiceConversionEngine` (`app/engines/conversion/`) y `ApplioConversionEngine` con `get_capabilities()`, `inspect_model()` (`core.py model-information`) y `convert_audio()` (`core.py infer` con tono, método de tono rmvpe/fcpe/crepe, intensidad del índice, protección de consonantes y envolvente de volumen; rangos del `--help`). El dispositivo se lee del PyTorch del venv de Applio (hoy: CPU). Trabajo `convert_audio` (pesado): comprueba el SHA-256 del modelo, pasa la copia a WAV con FFmpeg, convierte, valida el resultado con ffprobe y deja `outputs/<id>/<audio> - <modelo>.wav` + `conversion.json`; si falla o se cancela no queda nada a medias. Rutas `GET /v1/conversion/capabilities`, `POST/GET /v1/conversions`, `GET /v1/conversions/{id}`. Migración `0006` (`conversions.original_name/device`; borrar un modelo deja sus conversiones en el historial). La lectura de metadatos de la exportación (Paso 16) usa ahora el adaptador (mismo comportamiento).
- Paso 16: exportar y registrar el modelo. `POST /v1/trainings/{id}/export` lanza el trabajo `export_model`: comprueba el SHA-256 del peso de inferencia que generó Applio (`model_<e>e_<s>s.pth`, nunca un checkpoint G_/D_), usa el índice del entrenamiento o lo crea con `core.py index`, copia a `models/<id>/` `model.pth` y `model.index` y escribe `model.json` (metadatos reales de `core.py model-information` + SHA-256) y `README.txt`. `GET /v1/models`, `GET /v1/models/{id}`, `POST /v1/models/{id}/verify` (trabajo `verify_model`: vuelve a comprobar hashes y que Applio lea el modelo; estado ready/invalid) y `DELETE /v1/models/{id}` (no toca el entrenamiento). Columnas `voice_models.training_run_id/job_id` (migración `0005`). Pantalla "Mis modelos" (nombre, fecha, motor, estado, comprobar, borrar con confirmación) y botón "Exportar a «Mis modelos»" en Entrenamiento.
- Paso 15: entrenamiento. `GET /v1/experiments/{id}/training-plan` (resumen previo: minutos, segmentos, backend CPU, memoria, lote sugerido, espacio estimado y libre, si se puede continuar), `POST/GET /v1/experiments/{id}/trainings` y `GET /v1/trainings/{id}`. Trabajo `train_model` (`core.py train` con `--gpu -`, HiFi-GAN preentrenado, `--save-only-latest`): progreso real leído del log de Applio (época y lote), tiempo restante calculado con la velocidad medida, cancelar y continuar desde el último checkpoint (`training_state.json`). Al terminar, los pesos y el índice pasan a `experiments/<id>/trainings/<run>/` con `training.json` (SHA-256 del modelo). Columnas `training_runs.name/experiment_id/job_id` (migración `0004`). Pantalla "Entrenamiento" con formulario, revisión y confirmación, progreso e historial.
- Paso 14: extracción de características. `POST /v1/experiments/{id}/extract` (rmvpe/fcpe/crepe + contentvec) lanza el trabajo `extract_features` (`core.py extract`); comprueba el SHA-256 de cada segmento antes, borra restos de extracciones anteriores y guarda `extraction.json` con parámetros, dispositivo y una huella de segmentos + parámetros: si no cambian, responde 200 sin repetir. Columna `experiments.extract_job_id` (migración `0003`). Bloque "Extraer características" en la app.
- Paso 13: preparar un dataset para entrenar. `POST/GET /v1/datasets/{id}/experiments` y `GET /v1/experiments/{id}`; trabajo `prepare_dataset` que copia las grabaciones incluidas a `experiments/<id>/input` (WAV con FFmpeg, comprobando el SHA-256 de cada copia), ejecuta `core.py preprocess` de Applio con `APPLIO_LOGS_DIR` dentro de la carpeta de datos y escribe `manifest.json` (incluidos, excluidos, configuración, hashes y origen de cada segmento). Tabla `experiments` (migración `0002`). Sección "Preparar para entrenar" en "Mis proyectos de voz": elegir grabaciones, calidad (32/40/48 kHz), progreso y resultado por archivo.
- Paso 9: `scripts/setup_applio.ps1` instala Applio v3.7.2 (commit fijado) en `engines/applio/runtime` con su propio venv Python 3.12 en modo CPU y, con `-Prerequisites`, descarga sus modelos auxiliares. `docs/ENGINE_DECISION.md` con la ayuda real de `core.py`.
- Paso 8: pantalla "Mis proyectos de voz" para crear proyectos y datasets, arrastrar o elegir grabaciones WAV/MP3/FLAC/M4A, escucharlas, quitarlas y ver el resumen (minutos, aceptados, con avisos, excluidos) con consejos de grabación.
- `POST /v1/audio/analyze` y análisis con FFmpeg (`volumedetect` + `silencedetect`): avisos de saturación, volumen muy bajo o muy alto, silencio excesivo, sin sonido, frecuencia de muestreo baja y grabación muy corta.
- `GET/POST /v1/datasets/{id}/files` y `DELETE /v1/datasets/{id}/files/{file_id}`: copia a `datasets/<id>/originals`, rechazo de duplicados por SHA-256 y de archivos inválidos sin copiarlos; quitar borra solo la copia interna.
- Protocolo `voicelab-media://` para reproducir copias internas sin dar acceso a archivos al renderer.
- `CLAUDE.md` y sección "LEER PRIMERO" en `HANDOFF.md` con la prueba pendiente de la usuaria y cómo guiarla.
- Paso 7: `JobManager` (`ai-service/app/jobs/`) que ejecuta cada trabajo en un proceso aparte (spawn), guarda estado, progreso, etapa y mensaje en `jobs` y un log por trabajo en `logs/jobs/<id>.log`. Un solo trabajo pesado a la vez (`VOICELAB_MAX_HEAVY_JOBS`).
- `GET /v1/jobs`, `GET /v1/jobs/{id}`, `POST /v1/jobs/{id}/cancel` y el trabajo de prueba `POST /v1/jobs/sleep` con progreso real.
- Cada trabajo vive en un Job Object de Windows con "matar al cerrar": si el servicio muere, Windows termina el trabajo y todos sus subprocesos; cancelar termina el árbol completo si el trabajo no se detiene en 5 s.
- Al iniciar, los trabajos que quedaron en curso o en cola pasan a `failed` con un mensaje que lo explica.
- Componente React `JobStatus` (consulta cada segundo, porcentaje solo si es real, cancelar) y tarjeta "Prueba de trabajos" en Configuración.
- Paso 6: `ai-service/app/storage.py` con `safe_path()` (rechaza `..`, rutas absolutas, unidades, UNC, nulos y uniones que salen de la carpeta), copias con nombre uuid en modo exclusivo, SHA-256 y rutas relativas con `/`.
- Validación de audio por extensión y por contenido real con ffprobe (WAV, MP3, FLAC, M4A); rechaza archivos vacíos, dañados o con extensión que no corresponde.
- Limpieza de `temp/` al iniciar el servicio y bajo demanda (`POST /v1/storage/temp/cleanup`); no sigue enlaces ni uniones de Windows. `GET /v1/storage` informa carpeta y tamaño de temporales.
- Pantalla Configuración: muestra la carpeta de datos, permite elegir otra (validada fuera del programa y con permiso de escritura), volver a la predeterminada y limpiar temporales. La elección se guarda en `voicelab-config.json` de Electron y reinicia el servicio.
- Paso 5: SQLAlchemy 2.1.9 + Alembic 1.20.1 sobre SQLite en `<datos>/db/voicelab.db`; migración inicial `0001` con las nueve tablas de la especificación.
- Rutas `/v1/projects` y `/v1/datasets` (crear, listar, ver, borrar) protegidas por token; errores 422 en español con campo y motivo.
- Electron pasa `VOICELAB_DATA_DIR` (`storage-dev` en desarrollo, `%APPDATA%/VoiceLab/storage` instalada) y expone proyectos y datasets por IPC con argumentos validados.
- Python 3.11.9 instalado con el administrador `py`; `ai-service/.venv` creado y pruebas API ejecutadas.

### Corregido
- Electron ya no compara el PID de `/health` con el del hijo: en Windows el `python.exe` del venv es un lanzador con otro PID y la app nunca marcaba el servicio como disponible. Ahora verifica que el servicio acepte el token de sesión.
- Servicio FastAPI local con `/health`, diagnósticos protegidos por token y registros estructurados.
- Arranque/cierre del servicio desde Electron, comprobación de disponibilidad y estado visible en Inicio.
- Entorno Python aislado preparable con `scripts/setup_ai_service.ps1`; dependencias fijadas y pruebas API escritas.
- Límites del preload, bloqueo de navegación externa y documentación `docs/IPC_SECURITY.md`.
- Corrección de tipos del preload y pruebas del renderer ajustadas para el estado del servicio.
- Vitest (3 pruebas), lint y build de escritorio aprobados con Node 26.3.0; validación de Python y Electron pendiente.
- `npm ci` normal instaló Electron; el inicio manual quedó bloqueado por AppContainer y Python no pudo arrancar en el entorno actual.
- El lanzador de desarrollo ahora elimina `ELECTRON_RUN_AS_NODE` para que Electron no herede el modo Node de la sesión.
- Estructura inicial del repositorio y documentos base del Paso 1.
- Reglas de Git para excluir datos de usuario, entornos, modelos y audio.
- Copias de la especificacion original y la guia de construccion en `docs/`.
- Repositorio Git inicializado y patrones de exclusion comprobados.
- Script PowerShell para recopilar datos del equipo y generar `docs/HARDWARE_REPORT.md`.
- Informe inicial de hardware con CPU, DirectML, ROCm y ZLUDA pendientes de prueba.
- Registro de PowerShell como herramienta del diagnostico; no se instalaron dependencias.
- Resultado del diagnostico ejecutado por la usuaria y correccion de las etiquetas de herramientas en el informe generado.
- Aplicacion Electron + React/TypeScript con preload tipado, navegacion lateral y componentes reutilizables.
- Comandos de desarrollo, build, lint y Vitest; Electron se instala durante `npm ci`.
- Pruebas de navegacion y progreso indeterminado, y versiones exactas fijadas en `desktop/package-lock.json`.
