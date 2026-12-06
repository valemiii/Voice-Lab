# Versiones y dependencias

Las versiones exactas se anotaran al instalar o crear cada componente. En el
Paso 3 se instalaron dependencias de escritorio con versiones fijadas; no se
instalaron motores de voz ni se descargaron pesos. El diagnostico usa PowerShell
y cmdlets CIM incluidos en Windows; la version observada se registro en
`docs/HARDWARE_REPORT.md`.

| Componente | Version o criterio | Estado |
|---|---|---|
| Windows | Windows 11 Home, version 10.0.26200 (64 bits) | Detectado en el equipo; build 26200 |
| Node.js del proyecto | 22.23.5 (`desktop/.nvmrc`; `engines` 22.x) | Fijado; validaciones ejecutadas con Node 22 aislado |
| Node.js global del equipo | 26.3.0 | Detectado al iniciar el Paso 3; no es la version objetivo del proyecto |
| Electron | 45.5.0 | Fijado en `desktop/package.json` |
| electron-vite | 6.0.0 | Fijado en `desktop/package.json` |
| Vite | 8.4.0 | Fijado en `desktop/package.json` |
| @vitejs/plugin-react | 6.3.0 | Fijado en `desktop/package.json` |
| React / React DOM | 19.3.1 / 19.3.1 | Fijados en `desktop/package.json` |
| TypeScript | 7.0.2 | Fijado; comprobacion de tipos con `tsc` |
| ESLint / @eslint/js | 10.15.0 / 10.0.1 | Fijados en `desktop/package.json` |
| Prettier | 3.10.1 | Fijado en `desktop/package.json` |
| Vitest | 5.1.2 | Fijado en `desktop/package.json` |
| jsdom | 31.0.1 | Fijado en `desktop/package.json` |
| Testing Library React / user-event | 16.3.3 / 14.6.13 | Fijados en `desktop/package.json` |
| Tipos Node / React / React DOM | 26.6.11 / 19.3.3 / 19.3.0 | Fijados en `desktop/package.json` |
| Python detectado en el equipo | 3.15.0 (`python` y `py`) | Detectado; no es la version objetivo del ai-service |
| Python (ai-service) | 3.11.9 (instalado con `py install 3.11`) | Instalado; `ai-service/.venv` creado |
| FastAPI | 0.135.1 | Fijado en `ai-service/requirements.txt`; instalado y probado |
| SQLAlchemy | 2.1.9 | Fijado en `ai-service/requirements.txt`; instalado y probado |
| Alembic | 1.20.1 | Fijado en `ai-service/requirements.txt`; migración `0001` aplicada |
| Pydantic | 2.12.5 | Fijado en `ai-service/requirements.txt`; instalado y probado |
| Uvicorn | 0.41.0 | Fijado en `ai-service/requirements.txt`; instalado y probado |
| HTTPX | 0.28.1 | Fijado en `ai-service/requirements-dev.txt` para pruebas |
| Pytest | 8.4.2 | Fijado en `ai-service/requirements-dev.txt`; 10 pruebas aprobadas |
| Python (Applio) | 3.12 (`py install 3.12`), venv `engines/applio/.venv` | Instalado (Paso 9) |
| Applio | v3.7.2, commit `445b0f628ad2481415871325b7012d01cc9b52bc` | Instalado con `scripts/setup_applio.ps1`; `core.py --help` probado |
| PyTorch / torchaudio (Applio) | 2.11.0+cpu / 2.11.0+cpu | Instalados en modo CPU; resto de dependencias segun `requirements-engine.txt` del commit fijado |
| onnxruntime (Applio) | 1.22.0 CPU (sustituye a `onnxruntime-gpu`) | Instalado |
| Python (Piper) | 3.12, venv `engines/piper/.venv` | Instalado (Paso 18) |
| Piper (`piper-tts`) | 1.8.0 (GPL-3.0); `onnxruntime==1.22.0` CPU, `pathvalidate==3.3.1` | Instalado con `scripts/setup_piper.ps1`; `--help` en docs/ENGINE_DECISION.md |
| Voces Piper | es_ES-davefx-medium y es_MX-ald-medium, revision `0e65c26a` de rhasspy/piper-voices | Descargadas con SHA-256 comprobado (`engines/piper/voices.json`) |
| FFmpeg | 9.1-full_build-www.gyan.dev; ffprobe 9.1-full_build-www.gyan.dev | Detectado en el equipo; no fijado como dependencia del proyecto |
| pytest | Herramienta de pruebas Python | Pendiente |
| vitest | Herramienta de pruebas TypeScript | Pendiente |
| Playwright | Solo si hace falta para la interfaz | Pendiente |
| PowerShell | 5.1.26100.9818; cmdlets CIM integrados de Windows | Detectado en el equipo; usado para el diagnostico |
