# HANDOFF - estado real de Voice Lab

Ultimo bloque/paso implementado: Bloque B / Paso 8 (subir y revisar grabaciones) - codigo listo, falta la prueba de la usuaria
Rama: `feature/bloque-b` | Paso 5 `cb462ab`, Paso 6 `107973b`, Paso 7 `8502e26`, Paso 8 en el commit siguiente
Fecha: 2026-11-28

---

## >>> LEER PRIMERO: PENDIENTE DE LA USUARIA (prueba del Paso 8 con sus grabaciones) <<<

**Para quien continue (Claude Code, Copilot u otra persona):** cuando la usuaria diga
"continuemos", "sigue" o similar, NO empieces el Paso 9. Primero dile que falta la prueba
del Paso 8 con sus propias grabaciones y guiala paso a paso con las instrucciones de abajo.
Hablale en espanol, con pasos cortos y concretos. Espera a que te cuente el resultado.
Solo cuando confirme que funciona: anota el resultado en este archivo, haz commit, crea la
etiqueta `bloque-B` y pasa al Bloque C (Paso 9, Applio).

### Que necesita la usuaria

- Al menos **3 grabaciones de su propia voz**, idealmente en **formatos distintos**
  (por ejemplo una WAV, una MP3 y una M4A o FLAC). Sirven las del celular (las notas de voz
  de iPhone son M4A; muchas apps Android graban M4A o MP3).
- Para probar los avisos es util, si quiere, una grabacion **con problemas**: muy baja de
  volumen, con mucho silencio, o gritando muy cerca del microfono (saturacion).
- Opcional: un archivo que NO sea audio renombrado a `.wav` (por ejemplo un `.txt`
  renombrado) para ver que se rechaza.
- Sus originales no se modifican: Voice Lab copia cada archivo a la carpeta de datos.

### Instrucciones para darle (paso a paso)

1. Copiar sus grabaciones a una carpeta facil de encontrar, por ejemplo `Documentos\Muestras voz`.
2. Abrir la app: en PowerShell, `cd "C:\Users\Lenovo\Desktop\ninini\Voice Lab\desktop"` y
   luego `npm run dev`. Esperar a que Inicio muestre "Servicio de IA: Disponible".
3. Ir a **Mis proyectos de voz** (menu de la izquierda, o boton "Crear proyecto" en Inicio).
4. Escribir un nombre (por ejemplo "Mi voz") y pulsar **Crear proyecto**.
5. Escribir un nombre de dataset (por ejemplo "Sesion 1") y pulsar **Crear dataset**.
6. Importar las grabaciones de una de dos formas:
   - **Arrastrarlas** desde el Explorador de archivos a la zona punteada
     "Arrastra aqui tus grabaciones", o
   - pulsar **Elegir archivos...** y seleccionarlas (Ctrl+clic para varias).
7. Revisar que:
   - cada archivo aparece en la tabla con duracion, formato, kHz y mono/estereo correctos;
   - los avisos tienen sentido (por ejemplo, la grabacion baja dice "Volumen muy bajo");
   - el resumen de arriba muestra minutos totales, aceptados, con avisos y excluidos;
   - un archivo que no es audio aparece en "Excluidos en esta sesion" con el motivo;
   - **Escuchar** reproduce la grabacion;
   - **Quitar** la elimina de la tabla (su archivo original sigue en su carpeta).
8. Contarte que paso: que archivos uso, que avisos salieron, si algo no le parecio correcto.
   Si algo falla, pedirle el texto de la terminal donde corre `npm run dev`.

### Que revisar si algo falla

- "Servicio no disponible": ver la salida de `npm run dev`; el venv debe existir en
  `ai-service/.venv` (ver "Como instalar y ejecutar").
- "No se encontro ffprobe/ffmpeg": FFmpeg debe estar en el PATH (`ffmpeg -version`).
- Escuchar no suena: el audio se sirve por el protocolo `voicelab-media://` desde
  `desktop/src/main/index.ts` (`serveMedia`); esa ruta NO tiene prueba automatica.
- Arrastrar no importa: el preload obtiene la ruta con `webUtils.getPathForFile`; tampoco
  hay prueba automatica con un arrastre real (solo con datos simulados).
- La carpeta de datos actual de la usuaria es la que eligio en Configuracion
  (el 2026-11-28 era `C:\Users\Lenovo\Documents\prueba`); ahi quedan las copias, en
  `datasets/<id>/originals/`.

---

## Mi equipo

Windows: Windows 11 Home (build 26200) | CPU: AMD Ryzen 5 5500U | GPU: AMD Radeon(TM) Graphics | VRAM: 2.00 GB informados por WMI, pendiente confirmar | Driver AMD: 31.0.21024.2004 | Backend validado: ninguno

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
- El preload solo envia rutas de archivos realmente arrastrados (`webUtils.getPathForFile`) o elegidos en el dialogo nativo; el proceso principal exige rutas absolutas. Soltar un archivo fuera de la zona no navega la ventana.

## Que esta simulado o pendiente

- **[TU PRUEBA] Paso 8 con las grabaciones de la usuaria: ver la seccion "LEER PRIMERO" arriba.**
- Sin prueba automatica: reproduccion por `voicelab-media://`, arrastre real de archivos y dialogo nativo de seleccion.
- Los archivos excluidos solo se listan durante la sesion (no se guardan en la base).
- La importacion es secuencial y sincrona por archivo: muchos archivos largos tardan sin progreso por archivo (solo "Analizando e importando...").
- Los umbrales de los avisos (`ai-service/app/audio_analysis.py`) son orientativos y no se han calibrado con grabaciones reales.
- No hay prueba automatica de un trabajo que ignore la cancelacion (terminacion forzada tras 5 s) ni de un proceso que se caiga.
- Las fechas se guardan en UTC, pero SQLite las devuelve sin zona horaria.
- Los trabajos no guardan sus parametros: los que quedan en cola al cerrar pasan a failed.
- Motores de voz pendientes. Compatibilidad de CPU, DirectML, ROCm y ZLUDA pendiente de evidencia. VRAM no confirmada.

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

`npm run dev` se ejecuta dentro de `desktop/` (en la raiz no hay `package.json`).

Migraciones desde la CLI (opcional; el servicio las aplica solo al arrancar):

```powershell
Set-Location .\ai-service
$env:PYTHONPATH='.'; .\.venv\Scripts\python.exe -m alembic upgrade head
```

## Pruebas ejecutadas y resultado

| Prueba | Comando | Resultado |
|---|---|---|
| Pruebas API (2026-11-28) | `ai-service/.venv/Scripts/python.exe -m pytest` | Aprobadas; 59 pruebas (Pasos 5-8: base, almacenamiento, ffprobe real, cola, Job Objects, analisis de audio e importacion) |
| Migracion vs modelos | `alembic upgrade head` + `alembic check` en carpeta temporal | Aprobado; sin diferencias |
| Servicio real | uvicorn en 127.0.0.1 + `/health` y `/diagnostics` con token | Aprobado; Python 3.11.9, FFmpeg detectado, hardware "CPU" |
| Lint, formato y tipos | `npm run lint` (Node 26.3.0) | Aprobado |
| Pruebas de escritorio | `npm test` (Node 26.3.0) | Aprobadas; 33 pruebas (interfaz, proyectos/grabaciones, Configuracion, JobStatus, IPC, carpeta de datos) |
| Trabajos con uvicorn real | trabajo de 2 s y matar el servicio con uno de 60 s en curso | 2 s: succeeded 100 %; tras matar: 0 procesos restantes |
| Build | `npm run build` (Node 26.3.0) | Aprobado |
| Arranque con Electron | `npm run dev` durante 35 s (Paso 8) | Servicio arrancado con la carpeta de la usuaria; sin errores; sin procesos residuales |
| Patrones de exclusion | `git check-ignore` con ejemplos de audio, modelo y entornos | Aprobado (Paso 1) |
| Diagnostico de hardware [TU PRUEBA] | `.\scripts\diagnose_hardware.ps1` | Ejecutado por la usuaria (Paso 2) |

## Errores conocidos

- ESLint analiza configuraciones JavaScript; TypeScript 7 se valida con `tsc` porque typescript-eslint 8.74.0 aun no declara soporte de TypeScript 7.
- Las validaciones de escritorio se ejecutaron con Node 26.3.0, no con el Node 22.23.5 fijado.
- Pytest muestra un aviso de Starlette sobre `httpx` en `TestClient`; no afecta al resultado.
- Corregidos en esta rama: deteccion del servicio por PID en Windows (el venv usa un lanzador), trabajos huerfanos al matar el servicio, y rutas `C:\...` rechazadas al importar (lo detecto una prueba antes de llegar a la usuaria).

## Motores y pesos externos (version, URL, licencia)

- No se han instalado motores ni descargado pesos.

## Siguiente paso

1. [TU PRUEBA] del Paso 8 (seccion "LEER PRIMERO"). Al confirmarla: anotarla aqui, commit y etiqueta `git tag bloque-B`.
2. Bloque C, PASO 9: instalar Applio aislado en `engines/applio/` con su propio venv, commit fijado en `docs/VERSIONS.md`, licencia y SHA-256 de pesos en `THIRD_PARTY_NOTICES.md` [TU PRUEBA].
