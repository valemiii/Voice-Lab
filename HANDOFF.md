# HANDOFF - estado real de Voice Lab

Ultimo bloque/paso implementado: Paso 21 hecho (falta la prueba de la usuaria; al aprobarla, commit y etiqueta `bloque-E`). Paso 20 cerrado. Paso 19 cerrado (Funcion A operativa). Paso 18 cerrado. Paso 17 cerrado; Bloque D cerrado (etiqueta `bloque-D`, Funcion B operativa). Bloque C cerrado (etiqueta `bloque-C`). Bloque B cerrado (etiqueta `bloque-B`)
Rama: `feature/bloque-b` | Paso 5 `cb462ab`, Paso 6 `107973b`, Paso 7 `8502e26`, Paso 8 `3b8643d` + cierre, Paso 9 `4880149`, Paso 13 `c5ba8dd`, Paso 14 `f53ffd3`, Paso 15 `d5e5c7d` + cierre, Pasos 16, 10, 11, 12 y 17 (ver git log)
Fecha: 2026-12-10

---

## >>> LEER PRIMERO: prueba pendiente de la usuaria (Paso 21) <<<

El Paso 21 NO tiene commit todavia. Guiarla, paso a paso:
1. Cerrar la app y abrirla: `cd desktop`, `npm run dev`. Inicio: ultimo modelo (Joseph v2), sus ultimos audios y FFmpeg/Applio/Piper «Listo».
2. Historial > una conversion > Formato MP3 > «Guardar como…»: elegir nombre y Escritorio; abrir el MP3 fuera de la app.
3. Convertir audio: poner ajustes, escribir un nombre y «Guardar perfil»; «Restablecer ajustes»; elegir otra vez el perfil (poner antes «Sin perfil») y ver que vuelven.
4. Texto a voz: con un modelo elegido, aparece el mismo perfil.
Al aprobar: anotar el resultado, quitar esta seccion, commit, etiqueta `bloque-E` y seguir con el Paso 22.

---

## Mi equipo

Windows: Windows 11 Home (build 26200) | CPU: AMD Ryzen 5 5500U | GPU: AMD Radeon(TM) Graphics (Vega integrada, gfx90c, id 1002:164C) | VRAM: 2.00 GB informados por WMI | Driver AMD: 31.0.21024.2004 | Backend validado: CPU (GPU sin via oficial en Applio 3.7.2, ver docs/HARDWARE_REPORT.md)

## Que funciona de verdad (probado)

- Estructura, documentos iniciales y `.gitignore` (audios, modelos, datos locales y entornos excluidos).
- Diagnostico de hardware ejecutado por la usuaria (`docs/HARDWARE_REPORT.md`).
- Aplicacion Electron + React con Inicio y ocho pantallas; preload tipado con `contextIsolation=true`, `nodeIntegration=false` y `sandbox=true`.
- Python 3.11.9 instalado con `py install 3.11`; `ai-service/.venv` creado con `scripts/setup_ai_service.ps1`.
- Servicio FastAPI: `/health` publico; `/diagnostics` y `/v1/*` protegidos por token. Probado con pytest y arrancado de verdad con uvicorn.
- `npm run dev`: Electron lanza Python, el servicio aplica las migraciones y queda verificado por token. Tras cerrar no quedan procesos. La usuaria ha usado la app (Pasos 6 y 7).
- Paso 5: SQLite + SQLAlchemy 2 + Alembic. La migracion `0001` crea Project, Dataset, DatasetFile, TrainingRun, VoiceModel, Job, Conversion, AudioAsset y AppSetting; `alembic check` no detecta diferencias con los modelos.
- Rutas `/v1/projects` y `/v1/datasets` (crear, listar, ver, borrar; filtro `?project_id=`). Los datos sobreviven a reiniciar el servicio (prueba automatica).
- Datos invalidos devuelven 422 `{"detail": "Datos inválidos", "errors": [{"field", "message"}]}` en español.
- Borrar un proyecto con datasets, o un dataset con grabaciones, devuelve 409.
- Paso 6: `safe_path()` contra path traversal (incluye uniones de Windows), copias con nombre uuid que nunca sobrescriben, SHA-256 y rutas relativas. Dos archivos con el mismo nombre conviven (prueba automatica).
- Validacion de audio con ffprobe real: WAV, FLAC, MP3 y M4A generados con FFmpeg se leen; un MP3 renombrado a .wav, un texto renombrado, un archivo vacio y un .mkv se rechazan.
- Limpieza de `temp/` al arrancar y desde Configuracion; no toca datasets, models, outputs ni db, y quita una union sin borrar su destino (prueba automatica).
- Pantalla Configuracion con carpeta de datos, cambio por dialogo nativo, vuelta a la predeterminada y limpieza de temporales.
- [TU PRUEBA] 2026-11-28: la usuaria eligio otra carpeta desde Configuracion y se crearon las subcarpetas de datos en ella.
- Paso 7: cola de trabajos en procesos aparte con progreso real, etapa, mensaje y log por trabajo. Probado con pytest: exito, fallo, cancelacion en curso (< 5 s) y en cola, un solo trabajo pesado a la vez, arranque del siguiente al liberarse el hueco y huerfanos -> failed tras reiniciar.
- Job Objects de Windows: prueba automatica de que cerrar o terminar el grupo mata hijo y nieto. Prueba manual con uvicorn real: tras matar el servicio con un trabajo de 60 s en curso quedaron 0 procesos.
- `JobStatus` en React probado con temporizadores simulados (consulta cada segundo, se detiene al terminar, no inventa porcentajes, cancela).
- [TU PRUEBA] 2026-11-28: la usuaria lanzo el trabajo de prueba, cambio de seccion y al volver seguia el progreso; tambien lo cancelo y quedo "Cancelado".
- Paso 8 (pruebas automaticas con audio real generado por FFmpeg): `POST /v1/audio/analyze` y analisis con `volumedetect` + `silencedetect`. Avisos probados: saturacion (clipping), volumen muy bajo, silencio excesivo, sin sonido, frecuencia de muestreo baja y grabacion muy corta; una grabacion limpia no tiene avisos. El analisis no modifica el archivo.
- Importacion `POST /v1/datasets/{id}/files`: analiza, copia a `datasets/<id>/originals` y registra; WAV + MP3 + FLAC importados con duracion total correcta; mismo nombre convive; audio identico (mismo SHA-256) se rechaza con 409; un archivo invalido se rechaza con 422 sin copiar nada; quitar borra solo la copia interna y actualiza la duracion total.
- Pantalla "Mis proyectos de voz": crear/borrar proyecto y dataset, zona para arrastrar, "Elegir archivos...", tabla con avisos, escuchar, quitar, resumen (minutos, aceptados, con avisos, excluidos), lista de excluidos con motivo y consejos de grabacion. Probada con datos simulados en Vitest.
- [TU PRUEBA] 2026-12-01: la usuaria abrio la app, creo proyecto y dataset e importo su WAV. Primero salio el aviso de saturacion (1378 muestras al maximo); lo reparo en Audacity (Reparar recorte + Normalizar) y el WAV reparado se importo "Sin avisos". Escuchar reproduce el audio.
- 2026-12-01 (Claude, servicio real en carpeta temporal): MP3 y WAV reales importados con duracion correcta y avisos de saturacion/volumen alto coherentes; OGG rechazado como formato no admitido; texto renombrado a .wav rechazado; duplicado rechazado con 409.
- El preload solo envia rutas de archivos realmente arrastrados (`webUtils.getPathForFile`) o elegidos en el dialogo nativo; el proceso principal exige rutas absolutas. Soltar un archivo fuera de la zona no navega la ventana.

- Paso 9 (2026-12-01, ejecutado por Claude en el equipo de la usuaria): `scripts/setup_applio.ps1` clono Applio v3.7.2 (commit `445b0f6`) en `engines/applio/runtime`, instalo Python 3.12 y creo `engines/applio/.venv` con PyTorch 2.11.0+cpu (sin paquetes NVIDIA). `core.py --version` = `Applio v3.7.2`; `core.py --help` y el `--help` de preprocess, extract, train, index, infer y model-information estan copiados literalmente en `docs/ENGINE_DECISION.md`. Importan torch, torchaudio, faiss, librosa, onnxruntime y transformers (torch sin CUDA, 6 hilos; onnxruntime con CPUExecutionProvider).
- Modelos auxiliares (HiFi-GAN 32k/40k/48k, RMVPE, FCPE, Swift, ContentVec; 1,91 GB) descargados con `core.py prerequisites`; los 11 SHA-256 coinciden con los publicados por Hugging Face (`THIRD_PARTY_NOTICES.md`).

- Paso 13 (2026-12-01): preparar dataset. Pytest con Applio simulado (trazabilidad de cada segmento, exclusiones, M4A convertida, originales intactos, fallo si Applio no genera nada, cancelacion, validaciones, 503 sin Applio, no borrar dataset con preparaciones) y **con Applio real** (`test_prepare_with_real_applio`: segmentos <= 3,5 s rastreados a su original). Vitest del panel (exclusiones, frecuencia, resultado, errores) y de la validacion IPC.
- Prueba manual de Claude con Applio real en carpeta temporal (2026-12-01): `preprocess` (13 s de audio, 24 s), `extract` rmvpe + contentvec en CPU (5 segmentos, 73 s) y `train` 2 epocas batch 2 a 40 kHz en CPU (2 min, ~6-9 s por paso; genero `model_2e_8s.pth` y `model.index`). Entrenar en CPU es posible pero lento.

- [TU PRUEBA] Paso 13 (2026-12-01): la usuaria preparo su dataset en la app: 1 grabacion (`muestra ashley.wav`) -> 79 segmentos, 180,9 s de voz (comprobado leyendo su `manifest.json`).
- Paso 14 (2026-12-01): pytest con Applio simulado (parametros registrados, no repetir con mismos segmentos y parametros, repetir con otro metodo, segmentos alterados -> fallo, Applio sin salida -> fallo, 409 sin preparacion, 422 metodo invalido) y **con Applio real** (`test_extract_with_real_applio`: caracteristicas para todos los segmentos, `filelist.txt` y `config.json`). Vitest del bloque de extraccion y de la validacion IPC.
- [TU PRUEBA] Paso 14 (2026-12-02): la usuaria reinicio la app y extrajo caracteristicas (RMVPE) de su preparacion: trabajo "Completado"; el log muestra 79/79 segmentos (extraccion en ~70 s en CPU) y se genero `filelist.txt`.

- Paso 15 (2026-12-02): pytest con Applio simulado (resumen previo, entrenamiento completo con pesos e indice movidos a `trainings/<run>/`, progreso por epoca leido del log, cancelar y continuar desde el checkpoint sin `--cleanup`, 422/409 de validacion, 409 con otro entrenamiento en marcha, fallo de Applio) y **con Applio real** (`test_train_with_real_applio`: 2 epocas, batch 2, 40 kHz, CPU, ~3 min; G_ 437,8 MB + D_ 857,1 MB, pesos 55,2 MB por guardado, indice creado). Vitest de la pantalla Entrenamiento (resumen y confirmacion, motivo si falta extraccion, continuar, resultado) y de la validacion IPC.
- [TU PRUEBA] Paso 15 (2026-12-02): la usuaria entreno su preparacion (79 segmentos) en la app con lote 4: ~4,5 min por epoca en CPU (22 lotes). La app se cerro en la epoca 2 y, al reabrir, el trabajo aparecio como interrumpido; tambien cancelo un entrenamiento de 20 epocas y continuo desde la epoca 1 guardada hasta terminar 2 epocas: `model_2e_44s.pth` (55,2 MB) e indice (28,4 MB) en `trainings/<run>/`.

- Paso 16 (2026-12-02): pytest con Applio simulado y **con Applio real** (`test_export_with_real_applio`); Vitest de "Mis modelos" y del boton de exportar.
- [TU PRUEBA] Paso 16 (2026-12-02): la usuaria exporto su entrenamiento de 2 epocas como "Ashley v1" (export_model en 16 s) y lo comprobo (verify_model OK): estado ready; `models/<id>/` con model.pth (55,2 MB), model.index (28,4 MB), model.json (Applio lee 2 epocas, 44 pasos, 40 kHz, contentvec, HiFi-GAN) y README.txt.

- Paso 10 (2026-12-02): pytest con Applio simulado (conversion completa con parametros y argumentos registrados, original intacto, copia en `inputs/`, resultado y `conversion.json`, fallos de Applio, Applio sin salida, indice alterado, cancelar, validaciones 404/409/422, borrar el modelo conserva el historial, deteccion de dispositivo) y **con Applio real** (`test_convert_with_real_applio`: modelo de 1 epoca, M4A de 3 s convertido a WAV de 40 kHz en CPU, original intacto).

- Paso 11 (2026-12-02): Vitest de la pantalla "Convertir audio" (solo modelos Listos, elegir y arrastrar audio, formato no admitido, parametros enviados, campo de tono que admite negativos, conversion en curso bloquea otra, reproductores de original y resultado, abrir carpeta, errores) y de la validacion IPC de rangos. pytest de la ruta de ubicacion de archivos. Sin probar aun con Electron real (la app de la usuaria estaba abierta).

- [TU PRUEBA] Pasos 10 y 11 (2026-12-03): la usuaria abrio la app (migracion 0006 aplicada) y convirtio 4 audios MP3 externos (1,9 s a 12 s) con "Ashley v1" desde "Convertir audio": todos "Completado" en CPU, resultado WAV 40 kHz, 24-42 s por conversion (12 s de audio en 42 s); una repetida con intensidad del indice 0,75. Escucho original y resultado, abrio la carpeta del resultado y confirmo que funciona.

- Paso 12 (2026-12-03): investigacion en el codigo de Applio 3.7.2 (solo ROCm y ZLUDA; sin DirectML) y en fuentes de AMD: la GPU de la usuaria (1002:164C, gfx90c) no tiene via oficial en Windows -> CPU. pytest (GPU por id PCI, Windows 11, ningun backend GPU sin validar, /v1/compute, eleccion rechazada 409/422, diagnostico con medicion, fallo -> "failed" y no elegible, sin modelo) y Vitest de la tarjeta "Aceleracion". Diagnostico real de Claude con Applio y una copia de "Ashley v1": 10 s en 56,5 s en CPU.

- Paso 18 (2026-12-05, Claude): `scripts/setup_piper.ps1` instalo piper-tts 1.8.0 en `engines/piper/.venv` (Python 3.12, onnxruntime 1.22.0 CPU) y descargo es_ES-davefx-medium y es_MX-ald-medium con SHA-256 correcto. Sintesis real: 4,2 s de audio en ~4 s; frase con enes y tildes en es_MX (6,5 s de audio en 2,6 s). pytest con Piper simulado (argumentos, texto por archivo y nunca como argumento, fallo, sin audio, voz alterada, cancelar, validaciones, 503) y **con Piper real** (las dos voces, 22 050 Hz mono). Vitest de la pantalla «Texto a voz» y de la validacion IPC.
- [TU PRUEBA] Paso 18 (2026-12-06): la usuaria uso «Texto a voz» en la app: frase con tildes y preguntas generada con «Davefx (Espana)» y con «Ald (Mexico)», tambien con velocidad «Mas lenta»; se entiende, y «Abrir carpeta del audio» abrio `outputs\tts\<id>\` con `speech.wav`. Confirmo que todo fue bien.
- Paso 19 (2026-12-06, Claude): pytest con Piper y Applio simulados (division por frases sin perder texto, 3 fragmentos leidos y convertidos y unidos con la pausa, parametros de conversion, voz base y resultado por separado, fallo de Piper -> `tts:`, fallo de Applio / sin salida / modelo alterado -> `conversion:` sin dejar audio, cancelar, validaciones 404/409/422, borrar el modelo conserva el historial). Vitest de la pantalla (modelos listos, «Ninguno», tono, dos reproductores, fallo de conversion sin reproductores) y de la validacion IPC. **Prueba real** con Piper y Applio sobre una copia de «Ashley v2» en una carpeta temporal: texto de 499 caracteres -> 2 fragmentos -> 28,6 s de audio a 40 kHz en 218 s en CPU (Piper 10,6 s; Applio 155 s; ~7,6 s por segundo de audio). Primer intento de la usuaria (2026-12-06): «Tu modelo» solo mostraba «Ninguno» porque abrio la seccion mientras el servicio arrancaba (reproducido por Claude con Electron real y depuracion remota). Corregido en App: las secciones que usan el servicio esperan a que este disponible; comprobado con Electron real (al entrar durante el arranque sale «Esperando al servicio de IA…» y luego negrov1, Ashley v2 y Ashley v1).
- [TU PRUEBA] Paso 19 (2026-12-06): la usuaria genero en la app 3 audios con su modelo, todos «Completado» en CPU con tono 0: «ola mundo» y «ola mundo soi negro» con negrov1 (1,06 s y 1,56 s) y «hola soy la ashley» con Ashley v2 (1,46 s). Descargo uno y pidio pasarlo a MP3 (lo hizo Claude con FFmpeg fuera de la app). Dijo «continua»; no comento la calidad del sonido. No probo textos largos (varios fragmentos) en la app: lo cubren pytest y la prueba real de Claude.
- Paso 20 (2026-12-06, Claude): pytest (repetir una conversion desde la copia guardada aunque el original ya no exista, con otro tono; 404/422; borrar conversion y texto a voz sin tocar el modelo ni el original; 409 si esta en marcha). Vitest del reproductor (reproducir/pausa, saltar, volumen, alternar en la misma posicion), del Historial (orden, reproductores, filtros por tipo/modelo/fecha, repetir, borrar con confirmacion, fallos, vacio, fechas UTC) y de `media-file` (Range 206/416). Sin probar con Electron real: la usuaria tenia la app abierta.
- Paso 20, uso de la usuaria (2026-12-10): pidio continuar sin informar punto por punto de la prueba. Su base de datos muestra 15 conversiones desde el 2026-12-07 (modelos negrov1, Joseph v1 y Joseph v2), todas «Completado», y un entrenamiento y una exportacion nuevos. NO consta que probara a mano la barra, los filtros, «Repetir» ni «Borrar» del Historial: lo cubren pytest y Vitest.
- Paso 21 (2026-12-10, Claude): pytest (`test_export_presets.py`), Vitest (`Step21.test.tsx`, App, IPC) y **Electron real** en una carpeta temporal: texto generado con Piper y exportado a MP3, FLAC y WAV (dialogo de guardar sustituido por una ruta fija), perfil guardado, Inicio/Historial/Texto a voz/Proyectos/Configuracion revisados con capturas. Sin comprobar por Claude: el dialogo nativo de Windows y el aspecto de «Convertir audio» con modelos (la carpeta temporal no tenia).

- [TU PRUEBA] Paso 17 (2026-12-03, cerrado 2026-12-05): la usuaria hizo con sus datos reales los puntos 1-8 de `docs/INTEGRATION_REPORT.md` (modelo «Ashley v2», 10 epocas a ~6,5 min/epoca en CPU, 7 conversiones de ~41 s). Los puntos 9-15 NO los probo a mano (decision suya); los cubren `tests/integration/` salvo escuchar fuera de la app y el aviso de Electron al matar Python. Etiqueta `bloque-D`.

- [TU PRUEBA] Paso 12 (2026-12-03): la usuaria vio la tarjeta Aceleracion (CPU disponible; GPU AMD gfx90c y DirectML no admitidas) y ejecuto el diagnostico en la app: 10 s de audio convertidos en 39,9 s en CPU (25,7 s de Applio; 3,99 s por segundo de audio) con "Ashley v1".

## Que esta simulado o pendiente

- Barra de Escuchar sin poder saltar (reportado 2026-12-01): corregido en el Paso 20 con respuestas `Range`/206 (`desktop/src/main/media-file.ts`); falta que la usuaria lo confirme en la app.
- Sin prueba automatica: reproduccion por `voicelab-media://`, arrastre real de archivos y dialogo nativo de seleccion.
- Los archivos excluidos solo se listan durante la sesion (no se guardan en la base).
- La importacion es secuencial y sincrona por archivo: muchos archivos largos tardan sin progreso por archivo (solo "Analizando e importando...").
- Los umbrales de los avisos (`ai-service/app/audio_analysis.py`) son orientativos y no se han calibrado con grabaciones reales.
- No hay prueba automatica de un trabajo que ignore la cancelacion (terminacion forzada tras 5 s) ni de un proceso que se caiga.
- Las fechas se guardan en UTC, pero SQLite las devuelve sin zona horaria.
- Los trabajos no guardan sus parametros: los que quedan en cola al cerrar pasan a failed.
- Applio: preprocess (Paso 13), extract (Paso 14) y train (Paso 15) integrados. Exportar/index (Paso 16) e infer (Pasos 10-11, con pantalla) integrados. Piper integrado (Paso 18) y Funcion A (Paso 19: Piper -> modelo de la usuaria). Cada fragmento de texto relanza Applio (carga el modelo cada vez): textos largos tardan mas; el Paso 22 puede optimizarlo.
- Piper es GPL-3.0: antes de empaquetarlo en el instalador (Paso 24) hay que cumplir sus condiciones (ver THIRD_PARTY_NOTICES.md).
- Entrenamiento: si se cancela justo mientras Applio guarda el checkpoint, este podria quedar a medias (no probado). El tiempo restante solo aparece tras la primera epoca. Sin prueba automatica de la pantalla con Electron real.
- La extraccion tampoco tiene porcentaje: indeterminado con contador de segmentos de Applio.
- La preparacion no tiene progreso en porcentaje (indeterminado con contador de archivos de Applio).
- Motores de voz pendientes (adaptadores). CPU validada; ROCm, ZLUDA y DirectML no admitidos en esta GPU (docs/HARDWARE_REPORT.md).
- Base de datos: el estado de `training_runs` no siempre coincide con su trabajo (visto 2026-12-13: «Nao v2» figuraba `queued` y sin `started_at` mientras su trabajo estaba `running`; «Negro v2» figuraba `running` con su trabajo `failed`). Revisar antes de la 1.0.

## Mejoras para despues de la version 1.0

- Limpieza de audios antes de preparar el dataset (decidido 2026-12-13). Mientras tanto la usuaria lo hace fuera de la app: UVR (separar voz e instrumental; modelos DeEcho-DeReverb para la reverberacion), Audacity (revisar y cortar) y despues importar en Voice Lab. Idea futura: paso opcional «Separar y limpiar voz» DENTRO de Voice Lab (no una app aparte), con el motor en su propio entorno Python como Applio, por ejemplo con la biblioteca `audio-separator`. Antes de integrarlo: revisar la licencia de cada modelo de separacion. Objetivo: una sola voz por dataset, sin reverberacion, coros ni voces dobladas (son causa habitual de saltos de tono en RVC). El extractor de tono ya es RMVPE por defecto.

## Como instalar y ejecutar (comandos exactos)

```powershell
py install 3.11
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_applio.ps1 -Prerequisites
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_piper.ps1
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

`npm run dev` se ejecuta dentro de `desktop/` (en la raiz no hay `package.json`).

Migraciones desde la CLI (opcional; el servicio las aplica solo al arrancar):

```powershell
Set-Location .\ai-service
$env:PYTHONPATH='.'; .\.venv\Scripts\python.exe -m alembic upgrade head
```

## Pruebas ejecutadas y resultado

| Prueba | Comando | Resultado |
|---|---|---|
| Pruebas API (2026-12-02) | `ai-service/.venv/Scripts/python.exe -m pytest` | Aprobadas; 95 pruebas: 90 sin Applio real tras el Paso 10 y la de conversion con Applio real (5 min 28 s); las 4 reales de los Pasos 13-16 pasaron antes del Paso 10 (Pasos 5-8: base, almacenamiento, ffprobe real, cola, Job Objects, analisis de audio e importacion) |
| Pruebas API (2026-12-03) | `ai-service/.venv/Scripts/python.exe -m pytest -k "not real_applio"` | Aprobadas; 96 pruebas (incluye Paso 12) |
| Extremo a extremo (2026-12-03) | `ai-service\.venv\Scripts\python.exe -m pytest tests\integration` | Aprobadas; 3 pruebas con el servicio real y Applio simulado (41 s) |
| Pruebas API (2026-12-05) | `ai-service/.venv/Scripts/python.exe -m pytest -k "not real_applio"` | Aprobadas; 96 pruebas (5 de Applio real no ejecutadas) |
| Extremo a extremo (2026-12-05) | `ai-service\.venv\Scripts\python.exe -m pytest tests\integration` | Aprobadas; 3 pruebas |
| Escritorio (2026-12-05) | `npm run lint` + `npm test` | Aprobados; 69 pruebas |
| Pruebas API (2026-12-06) | `ai-service/.venv/Scripts/python.exe -m pytest -k "not real_applio"` | Aprobadas; 107 pruebas tras corregir `test_database.py`, que aun esperaba la migracion 0006 y no la 0007 del Paso 18 (5 de Applio real no ejecutadas) |
| Escritorio (2026-12-06) | `npm run lint` + `npm test` | Aprobados; 76 pruebas |
| Pruebas API (2026-12-06, Paso 19) | `ai-service/.venv/Scripts/python.exe -m pytest -k "not real_applio"` | Aprobadas; 114 pruebas (5 de Applio real no ejecutadas) |
| Extremo a extremo (2026-12-06) | `ai-service\.venv\Scripts\python.exe -m pytest tests\integration` (desde la raiz) | Aprobadas; 3 pruebas |
| Escritorio (2026-12-06, Paso 19) | `npm run lint` + `npm test` + `npm run build` | Aprobados; 82 pruebas (incluye la espera al servicio) |
| Pruebas API (2026-12-06, Paso 20) | `ai-service/.venv/Scripts/python.exe -m pytest -k "not real_applio"` | Aprobadas; 118 pruebas (5 de Applio real no ejecutadas) |
| Extremo a extremo (2026-12-06, Paso 20) | `ai-service\.venv\Scripts\python.exe -m pytest tests\integration` (desde la raiz) | Aprobadas; 3 pruebas |
| Escritorio (2026-12-06, Paso 20) | `npm run lint` + `npm test` + `npm run build` | Aprobados; 100 pruebas |
| Pruebas API completas (2026-12-10) | `ai-service/.venv/Scripts/python.exe -m pytest` | Aprobadas; 123 pruebas, incluidas las 5 con Applio real (16 min) |
| Paso 21 (2026-12-10) | `pytest -k "not real_applio"`; `tests\integration`; `npm run lint` + `npm test` + `npm run build` | Aprobados; 130 + 3 + 111 pruebas (5 de Applio real no repetidas tras el Paso 21) |
| Migracion 0008 | `alembic upgrade head` + `alembic check` + `downgrade 0007` + `upgrade head` en carpeta temporal | Aprobado; sin diferencias |
| Migracion vs modelos | `alembic upgrade head` + `alembic check` en carpeta temporal | Aprobado; sin diferencias |
| Servicio real | uvicorn en 127.0.0.1 + `/health` y `/diagnostics` con token | Aprobado; Python 3.11.9, FFmpeg detectado, hardware "CPU" |
| Lint, formato y tipos | `npm run lint` (Node 26.3.0) | Aprobado |
| Pruebas de escritorio | `npm test` (Node 26.3.0) | Aprobadas; 69 pruebas (2026-12-03; interfaz, proyectos/grabaciones, Configuracion, JobStatus, IPC, carpeta de datos, Entrenamiento, Mis modelos, Convertir audio, Aceleracion) |
| Trabajos con uvicorn real | trabajo de 2 s y matar el servicio con uno de 60 s en curso | 2 s: succeeded 100 %; tras matar: 0 procesos restantes |
| Build | `npm run build` (Node 26.3.0) | Aprobado |
| Arranque con Electron | `npm run dev` durante 35 s (Paso 8) | Servicio arrancado con la carpeta de la usuaria; sin errores; sin procesos residuales |
| Patrones de exclusion | `git check-ignore` con ejemplos de audio, modelo y entornos | Aprobado (Paso 1) |
| Diagnostico de hardware [TU PRUEBA] | `.\scripts\diagnose_hardware.ps1` | Ejecutado por la usuaria (Paso 2) |

## Errores conocidos

- ESLint analiza configuraciones JavaScript; TypeScript 7 se valida con `tsc` porque typescript-eslint 8.74.0 aun no declara soporte de TypeScript 7.
- Las validaciones de escritorio se ejecutaron con Node 26.3.0, no con el Node 22.23.5 fijado.
- Pytest muestra un aviso de Starlette sobre `httpx` en `TestClient`; no afecta al resultado.
- Barra de reproduccion sin busqueda: corregida en el Paso 20 (pendiente de confirmar por la usuaria).
- Corregidos en esta rama: deteccion del servicio por PID en Windows (el venv usa un lanzador), trabajos huerfanos al matar el servicio, y rutas `C:\...` rechazadas al importar (lo detecto una prueba antes de llegar a la usuaria).

## Motores y pesos externos (version, URL, licencia)

- Piper (`piper-tts`) 1.8.0 (GPL-3.0) y voces es_ES-davefx-medium (CC0) y es_MX-ald-medium (Unlicense) de `huggingface.co/rhasspy/piper-voices`; detalles y SHA-256 en `THIRD_PARTY_NOTICES.md` y `docs/ENGINE_DECISION.md`.
- Applio v3.7.2 (MIT), commit `445b0f628ad2481415871325b7012d01cc9b52bc`; pesos auxiliares de `huggingface.co/IAHispano/Applio` (MIT declarada) con SHA-256 en `THIRD_PARTY_NOTICES.md`. Detalles en `docs/ENGINE_DECISION.md`.

## Siguiente paso

1. Prueba de la usuaria del Paso 21 (ver «LEER PRIMERO»), commit y etiqueta `bloque-E`.
2. PASO 22 (Bloque F): audios largos por segmentos con solapamiento y crossfade, limite configurable, progreso por segmento y cola por lotes. Probar 10 s, 2 min y 15 min.
3. Pendiente: mas grabacion de voz mejora los modelos.
