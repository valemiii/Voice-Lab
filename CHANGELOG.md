# Cambios

Los cambios importantes del proyecto se registran aqui.

## Sin publicar

### Agregado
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
