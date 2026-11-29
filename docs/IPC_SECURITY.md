# Electron y servicio local

## IPC permitido

El renderer tiene `contextIsolation`, `sandbox` y `nodeIntegration=false`. El
preload expone exclusivamente:

- `getAppVersion()` para consultar la versión visible.
- `getAiServiceStatus()` para leer el estado del servicio.
- `onAiServiceStatus(callback)` para recibir cambios de estado; devuelve una
  función para retirar la suscripción.
- `projects.list/get/create/remove` y `datasets.list/get/create/remove`. El
  proceso principal exige UUID en los identificadores, copia solo los campos
  conocidos y reenvía la llamada a `/v1` con el token. Devuelven
  `{ ok: true, data }` o `{ ok: false, status, message, errors? }`; nunca
  exponen la URL ni el token.
- `jobs.list/get/cancel/startTest`. Los identificadores deben ser UUID y la
  duración del trabajo de prueba está limitada a 0-120 s.
- `datasets.files/chooseAndImport/importDropped/removeFile/fileUrl`. El
  renderer nunca envía rutas escritas a mano: `importDropped` recibe objetos
  `File` del arrastre y el preload obtiene su ruta con `webUtils.getPathForFile`
  (un `File` creado por la página no tiene ruta); `chooseAndImport` usa el
  diálogo nativo del proceso principal. El proceso principal exige rutas
  absolutas y comprueba la extensión; Python valida el contenido con ffprobe.
- `voicelab-media://dataset-file/<datasetId>/<fileId>` reproduce la copia
  interna: el proceso principal pide la ruta al servicio y solo la sirve si está
  dentro de la carpeta de datos actual.
- Soltar archivos fuera de una zona de importación no navega la ventana.
- `settings.getStorage/chooseDataDir/resetDataDir/cleanupTemp`. La carpeta
  solo se elige con el diálogo nativo del proceso principal (el renderer no
  envía rutas); se rechaza si está dentro del programa o no admite escritura.

No se exponen `ipcRenderer`, acceso a archivos, shell, Node.js ni el token de
sesión. Las ventanas nuevas y la navegación a sitios externos se bloquean.
La aplicación no solicita permisos del sistema.

## Servicio Python

El proceso principal genera un token aleatorio de 256 bits en cada inicio y lo
pasa al proceso Python mediante `VOICELAB_SESSION_TOKEN`. Python escucha solo
en `127.0.0.1`; `/health` es público para comprobar el arranque y
`/diagnostics` y todas las rutas `/v1` exigen `X-VoiceLab-Token`. Para dar el
servicio por listo, el proceso principal comprueba que `/diagnostics` acepte su
token (en Windows el `python.exe` del venv es un lanzador con otro PID). El renderer no llama a HTTP ni conoce
el token. El proceso principal evita instancias duplicadas y termina el hijo
al cerrar la aplicación.

El puerto predeterminado es `47831` y puede cambiarse con
`VOICELAB_AI_PORT`. Para desarrollo, el intérprete aislado debe existir en
`ai-service/.venv`; `VOICELAB_PYTHON` permite indicar otro intérprete de forma
explícita. Los datos del usuario no se guardan dentro de ese entorno.
