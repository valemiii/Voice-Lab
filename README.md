# Voice Lab

Voice Lab sera una aplicacion de escritorio local para Windows que permitira
organizar grabaciones de voz propias, entrenar un modelo RVC y generar o
convertir audio sin depender de internet una vez instalados sus motores.

## Alcance

El producto contempla dos funciones principales:

- Texto a voz con Piper y conversion al modelo de voz del usuario.
- Conversion de audio externo al modelo de voz del usuario.

Los audios originales no se modifican. Los datos de usuario se guardaran fuera
del codigo y no deben agregarse al repositorio.

## Estructura

- `desktop/`: aplicacion Electron, React y TypeScript.
- `ai-service/`: servicio local Python y API.
- `engines/`: motores aislados, como Applio y Piper.
- `scripts/`: scripts de diagnostico y mantenimiento.
- `docs/`: versiones, decisiones, guias e informes.
- `tests/`: pruebas del proyecto.
- `.github/`: instrucciones para GitHub Copilot.

## Desarrollo de escritorio

Se requiere Node.js 22.23.5. Desde la carpeta del proyecto:

```powershell
Set-Location .\desktop
npm ci
npm run dev
```

Comandos de validacion:

```powershell
npm run lint
npm test
npm run build
```

El renderer se comunica con Electron mediante el preload tipado. La conexion
con el servicio Python ya está preparada: Electron inicia el proceso local,
comprueba `/health` y muestra su estado en Inicio. El servicio está en
`ai-service/` y requiere un entorno Python 3.11 aislado.

Para preparar el servicio en Windows, instala Python 3.11 y ejecuta desde la
raíz del repositorio:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_ai_service.ps1
```

El script crea `ai-service/.venv` e instala las dependencias fijadas. En un
entorno de desarrollo Electron lo detecta automáticamente. `VOICELAB_PYTHON`
permite indicar otro intérprete y `VOICELAB_AI_PORT` cambiar el puerto local.
`/diagnostics` exige el token generado al arrancar; el renderer no recibe ese
token ni hace solicitudes HTTP directas. Consulta
[`docs/IPC_SECURITY.md`](docs/IPC_SECURITY.md) para los límites de IPC.

Todavía no están implementados los motores de voz, la gestión de proyectos ni
la persistencia de modelos. No se descargan pesos ni recursos de IA al abrir
la aplicación.

Consulta [HANDOFF.md](HANDOFF.md) para el estado comprobado y
[docs/VERSIONS.md](docs/VERSIONS.md) para las versiones exactas.

## Licencia

El código de Voice Lab se distribuye bajo la licencia MIT (ver `LICENSE`).
Los motores de terceros (Applio, Piper y sus voces) no forman parte de este
código, se instalan aparte y conservan sus propias licencias; ver
`THIRD_PARTY_NOTICES.md`. Piper es GPL-3.0 y Voice Lab lo ejecuta como
programa independiente.
