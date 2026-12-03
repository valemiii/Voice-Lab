# Informe de integración (Paso 17)

Prueba de extremo a extremo de la Función B: grabaciones propias → modelo → convertir un audio externo.
Si algo de esto no funciona, no se pasa al Bloque E.

Equipo: Windows 11 Home (26200), AMD Ryzen 5 5500U, 14 GB de RAM, Radeon Vega integrada (gfx90c).
Cálculo: CPU (la GPU no tiene una vía oficial en Applio 3.7.2; ver docs/HARDWARE_REPORT.md).

## 1. Pruebas automáticas (`tests/integration/`)

Arrancan el servicio de verdad (uvicorn en 127.0.0.1, como Electron) con una carpeta de datos
temporal. Applio va simulado; con `VOICELAB_E2E_REAL=1` usa el Applio instalado (lento, CPU).

```powershell
ai-service\.venv\Scripts\python.exe -m pytest tests\integration
```

| Prueba | Qué comprueba | Resultado (2026-12-03, Claude) |
|---|---|---|
| `test_full_flow_survives_restart` | proyecto → importar WAV/MP3/M4A → preparar → extraer → entrenar → exportar → Listo → convertir FLAC externo; audio corrupto rechazado al importar y al convertir; cerrar y abrir el servicio: proyecto, copias (SHA-256), modelo Listo, historial de conversiones y resultado siguen igual; originales intactos (SHA-256, tamaño y fecha); modelo alterado → «Comprobar» lo marca No válido y no deja convertir (409) | Aprobada (Applio simulado) |
| `test_cancel_and_kill_leave_no_processes` | cancelar un entrenamiento → «Cancelado» y el proceso de Applio desaparece; matar el proceso Python a mano con un entrenamiento en curso → Windows termina a Applio (Job Object); al reabrir el trabajo sale como interrumpido y se puede continuar desde la última época guardada; original intacto | Aprobada (Applio simulado) |
| `test_service_pid_is_the_real_process` | el PID de `/health` es el del servicio (no el lanzador del venv) y no queda vivo al cerrar | Aprobada |

Con Applio real (por separado, en `ai-service/tests`): preparar, extraer, entrenar, exportar y
convertir pasaron el 2026-12-02/03 (`test_*_with_real_applio`). El recorrido completo con
`VOICELAB_E2E_REAL=1` está pendiente: tarda y no se lanza mientras la usuaria entrena.

## 2. Prueba de la usuaria en la app [TU PRUEBA obligatoria]

Rellenar con lo que pase de verdad (fecha, tiempos, mensajes). «Pendiente» = no probado aún.

| # | Paso | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Abrir la app (`npm run dev` en `desktop/`) | Inicio; servicio «Disponible» | Aprobado (2026-12-03) |
| 2 | Crear proyecto y dataset | Aparecen en «Mis proyectos de voz» | Aprobado: proyectos «Ashley» y «Negro», un dataset cada uno |
| 3 | Importar grabaciones (reparadas con Audacity) | En la tabla, «Sin avisos» o con aviso | Aprobado: «muestra negro.wav» reparada de saturación en Audacity y aceptada |
| 4 | Preparar grabaciones | «Completado»; número de segmentos y minutos | Aprobado: «Negro» 247 segmentos, 10:32 de voz, 40 kHz; «Ashley» 79 segmentos |
| 5 | Extraer características (RMVPE) | «Completado» | Aprobado: 247/247 (RMVPE, contentvec, CPU) |
| 6 | Entrenar (épocas, lote, tiempo por época) | Progreso real; se puede cancelar y continuar | Aprobado: «Ashley v2» continuó de la época 2 a la 10, lote 4, 6:24–6:42 por época (56 min, CPU); «Negro» cancelado en la época 3 y retomado desde la 3 |
| 7 | Exportar a «Mis modelos» | Modelo «Listo» con sus datos | Aprobado: «Ashley v2» Listo y comprobado |
| 8 | Convertir un audio externo con ese modelo | «Completado»; se escucha original y resultado | Aprobado: 7 conversiones de «callatebarril.mp3» (2 s) con tono +16/+24 e índice 0,75–1; ~41 s cada una en CPU |
| 9 | Abrir la carpeta del resultado y escucharlo fuera de la app | El `.wav` suena en el reproductor de Windows | Pendiente |
| 10 | Cerrar la app y volver a abrirla | El modelo y las conversiones siguen ahí | Pendiente |
| 11 | Originales intactos | Los archivos de la usuaria siguen en su sitio y suenan igual | Pendiente |
| 12 | Audio corrupto: importar un texto renombrado a `.wav` | Rechazado con el motivo; no se copia | Pendiente |
| 13 | Modelo inválido: renombrar `model.index` en `models/<id>/` y pulsar «Comprobar modelo» | «No válido» con el motivo; al devolver el nombre y comprobar, «Listo» | Pendiente |
| 14 | Cancelar un trabajo (por ejemplo una conversión) | «Cancelado»; la app sigue respondiendo | Pendiente |
| 15 | Matar el proceso Python a mano (Administrador de tareas) con un trabajo en curso | La app avisa de que el servicio terminó; al reabrir, el trabajo sale como interrumpido | Pendiente |

## 3. Conclusión

Pendiente de la prueba de la usuaria. Al aprobarla: etiqueta git `bloque-D`.
