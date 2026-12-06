"""Tipos de trabajo conocidos. Los motores (entrenamiento, conversión, TTS) se añadirán aquí."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.jobs.convert import convert_audio_job
from app.jobs.diagnostics import hardware_diagnostics_job
from app.jobs.export import export_model_job, verify_model_job
from app.jobs.extract import extract_features_job
from app.jobs.prepare import prepare_dataset_job
from app.jobs.train import train_model_job
from app.jobs.tts import synthesize_text_job, synthesize_with_model_job
from app.jobs.worker import JobContext, JobFailure, JobFunction


@dataclass(frozen=True)
class JobType:
    function: JobFunction
    # Los trabajos pesados (entrenar, convertir) comparten un límite de concurrencia.
    heavy: bool


def sleep_job(context: JobContext, params: dict[str, Any]) -> None:
    """Trabajo de prueba: espera `seconds` informando progreso real de 0 a 100."""
    seconds = float(params["seconds"])
    steps = max(1, int(seconds * 4))
    context.progress(0, "Esperando", f"Trabajo de prueba de {seconds:g} s")
    for step in range(1, steps + 1):
        context.wait(seconds / steps)
        context.progress(step * 100 / steps, "Esperando")
        context.log(f"Paso {step}/{steps}")
    if params.get("fail"):
        raise JobFailure("test_failure", "Fallo simulado del trabajo de prueba")
    context.progress(100, "Terminado", "Trabajo de prueba completado")


JOB_TYPES: dict[str, JobType] = {
    "sleep": JobType(function=sleep_job, heavy=True),
    "prepare_dataset": JobType(function=prepare_dataset_job, heavy=True),
    "extract_features": JobType(function=extract_features_job, heavy=True),
    "train_model": JobType(function=train_model_job, heavy=True),
    # Copiar y leer metadatos tarda segundos: no esperan a que termine un entrenamiento de horas.
    "export_model": JobType(function=export_model_job, heavy=False),
    "verify_model": JobType(function=verify_model_job, heavy=False),
    # Convertir usa toda la CPU: espera su turno como entrenar.
    "convert_audio": JobType(function=convert_audio_job, heavy=True),
    # Mide conversiones reales: también ocupa la CPU.
    "hardware_diagnostics": JobType(function=hardware_diagnostics_job, heavy=True),
    # Piper tarda segundos: no espera a que termine un entrenamiento de horas.
    "synthesize_text": JobType(function=synthesize_text_job, heavy=False),
    # Paso 19: la conversión con Applio usa toda la CPU, como convertir audio.
    "synthesize_with_model": JobType(function=synthesize_with_model_job, heavy=True),
}
