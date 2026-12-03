"""VoiceConversionEngine con Applio v3.7.2 (`core.py infer` y `core.py model-information`).

- Solo usa argumentos que aparecen en el `--help` real (docs/ENGINE_DECISION.md).
- Siempre llama a Applio como subproceso con lista de argumentos y el Python de su venv.
- El dispositivo NO se supone: se lee de la versión de PyTorch instalada en el venv de Applio.
  Si ese PyTorch no tiene soporte de GPU (CUDA/HIP/ROCm/XPU), Applio solo puede usar la CPU.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.engines.applio import (
    APPLIO_VERSION,
    ApplioCancelled,
    ApplioRuntime,
    run_core,
)
from app.engines.conversion import (
    CancelCheck,
    ConversionCancelled,
    ConversionFailed,
    ConversionParams,
    ConversionResult,
    LineCallback,
    VoiceConversionEngine,
)

# Rangos copiados del `core.py infer --help` de Applio 3.7.2; valores por defecto de core.py.
PITCH_RANGE = (-24, 24)
INDEX_RATE_RANGE = (0.0, 1.0)
PROTECT_RANGE = (0.0, 0.5)
VOLUME_ENVELOPE_RANGE = (0.0, 1.0)
# El --help también admite combinaciones "hybrid[...]"; Voice Lab ofrece las tres básicas.
F0_METHODS = ("rmvpe", "fcpe", "crepe")
EMBEDDERS = ("contentvec", "spin", "spin-v2", "chinese-hubert-base", "japanese-hubert-base", "korean-hubert-base")

# Etiquetas que imprime rvc/train/process/model_information.py (Applio 3.7.2).
_TEXT_FIELDS = {
    "Model Name": "model_name",
    "Model Creator": "author",
    "Vocoder": "vocoder",
    "Dataset Length": "dataset_length",
    "Creation Date": "creation_date",
    "Embedder Model": "embedder",
}
_INT_FIELDS = {"Epochs": "epochs", "Steps": "steps", "Sampling Rate": "sample_rate"}
_COMPLETED = re.compile(r"Conversion completed at .* in ([0-9.]+) seconds")
_GPU_FIELDS = ("cuda", "hip", "rocm", "xpu")


def parse_model_information(text: str) -> dict[str, Any]:
    """Convierte la salida de `core.py model-information` en un diccionario.

    Applio 3.7.2 imprime "Max Speakers ID: 1Hash: <hash>" en la misma línea (falta un salto),
    por eso esos dos campos se buscan aparte. "None" se guarda como None.
    """
    info: dict[str, Any] = {}
    for label, key in {**_TEXT_FIELDS, **_INT_FIELDS}.items():
        match = re.search(rf"^{re.escape(label)}: (.*)$", text, re.MULTILINE)
        value = match.group(1).strip() if match else None
        if value in (None, "", "None"):
            info[key] = None
        elif key in _INT_FIELDS.values():
            info[key] = int(value) if value.isdigit() else None
        else:
            info[key] = value
    speakers = re.search(r"Max Speakers ID: (\d+)", text)
    info["speakers"] = int(speakers.group(1)) if speakers else None
    model_hash = re.search(r"Hash: ([0-9a-fA-F]+)", text)
    info["applio_hash"] = model_hash.group(1).lower() if model_hash else None
    return info


def torch_device(runtime: ApplioRuntime) -> tuple[str, str]:
    """("cpu", detalle) si el PyTorch del venv de Applio no tiene GPU; ("unknown", detalle) si no se sabe.

    Lee `torch/version.py` del venv (no importa torch: sería lento y cargaría otro Python).
    """
    candidates = list(runtime.python.parent.parent.glob("Lib/site-packages/torch/version.py")) + list(
        runtime.python.parent.parent.glob("lib/python*/site-packages/torch/version.py")
    )
    if not candidates:
        return "unknown", "No se encontró PyTorch en el entorno de Applio"
    text = candidates[0].read_text(encoding="utf-8", errors="replace")
    version = re.search(r"^__version__ = '([^']+)'", text, re.MULTILINE)
    label = f"PyTorch {version.group(1)}" if version else "PyTorch"
    gpu = [
        field
        for field in _GPU_FIELDS
        if (m := re.search(rf"^{field}(?:: [^=]+)? = (.+)$", text, re.MULTILINE)) and m.group(1).strip() != "None"
    ]
    if gpu:
        return "unknown", f"{label} con soporte {', '.join(gpu).upper()} (no validado en Voice Lab)"
    return "cpu", f"{label} sin soporte de GPU: Applio usa la CPU"


class ApplioConversionEngine(VoiceConversionEngine):
    name = "applio"

    def __init__(self, runtime: ApplioRuntime) -> None:
        self.runtime = runtime

    def get_capabilities(self) -> dict[str, Any]:
        device, detail = torch_device(self.runtime)
        defaults = ConversionParams()
        return {
            "engine": self.name,
            "engine_version": APPLIO_VERSION,
            "device": device,
            "device_detail": detail,
            "output_format": "WAV",
            "parameters": {
                "pitch": {"min": PITCH_RANGE[0], "max": PITCH_RANGE[1], "default": defaults.pitch},
                "f0_method": {"choices": list(F0_METHODS), "default": defaults.f0_method},
                "index_rate": {"min": INDEX_RATE_RANGE[0], "max": INDEX_RATE_RANGE[1], "default": defaults.index_rate},
                "protect": {"min": PROTECT_RANGE[0], "max": PROTECT_RANGE[1], "default": defaults.protect},
                "volume_envelope": {
                    "min": VOLUME_ENVELOPE_RANGE[0],
                    "max": VOLUME_ENVELOPE_RANGE[1],
                    "default": defaults.volume_envelope,
                },
            },
        }

    def inspect_model(self, model_path: Path, *, on_line: LineCallback, should_cancel: CancelCheck) -> dict[str, Any]:
        lines: list[str] = []

        def collect(line: str) -> None:
            lines.append(line)
            on_line(line)

        try:
            code = run_core(
                self.runtime,
                ["model-information", "--pth-path", str(model_path)],
                model_path.parent,
                on_line=collect,
                should_cancel=should_cancel,
            )
        except ApplioCancelled:
            raise ConversionCancelled() from None
        info = parse_model_information("\n".join(lines))
        if code != 0 or info["epochs"] is None or info["sample_rate"] is None or info["vocoder"] is None:
            raise ConversionFailed("invalid_model", "Applio no puede leer este archivo como un modelo de voz (RVC).")
        return info

    def convert_audio(
        self,
        input_wav: Path,
        output_wav: Path,
        model_path: Path,
        index_path: Path,
        params: ConversionParams,
        *,
        embedder: str,
        on_line: LineCallback,
        should_cancel: CancelCheck,
    ) -> ConversionResult:
        _validate(params, embedder)
        # Applio 3.7.2 (rvc/infer/infer.py) cambia "trained" por "added" en TODA la ruta del índice.
        if "trained" in str(index_path):
            raise ConversionFailed(
                "unsupported_path", "La ruta del índice contiene «trained» y Applio la cambiaría: usa otra carpeta de datos."
            )
        if output_wav.suffix.lower() != ".wav":
            raise ValueError("La salida debe ser .wav")
        device, _ = torch_device(self.runtime)
        arguments = [
            "infer",
            "--input-path", str(input_wav),
            "--output-path", str(output_wav),
            "--pth-path", str(model_path),
            "--index-path", str(index_path),
            "--pitch", str(params.pitch),
            "--index-rate", _number(params.index_rate),
            "--volume-envelope", _number(params.volume_envelope),
            "--protect", _number(params.protect),
            "--f0-method", params.f0_method,
            "--export-format", "WAV",
            "--embedder-model", embedder,
        ]  # fmt: skip
        engine_seconds: float | None = None

        def watch(line: str) -> None:
            nonlocal engine_seconds
            if match := _COMPLETED.search(line):
                engine_seconds = float(match.group(1))
            on_line(line)

        on_line("Applio: core.py " + " ".join(arguments))
        try:
            code = run_core(self.runtime, arguments, output_wav.parent, on_line=watch, should_cancel=should_cancel)
        except ApplioCancelled:
            output_wav.unlink(missing_ok=True)
            raise ConversionCancelled() from None
        # Si Applio falla lanza una excepción (código != 0); además se exige el archivo y su aviso final.
        if code != 0 or engine_seconds is None or not output_wav.is_file() or output_wav.stat().st_size == 0:
            output_wav.unlink(missing_ok=True)
            raise ConversionFailed("convert_failed", "Applio no pudo convertir el audio. Revisa el log del trabajo.")
        return ConversionResult(output_path=output_wav, device=device, engine_seconds=engine_seconds)


def _number(value: float) -> str:
    return f"{value:g}"


def _validate(params: ConversionParams, embedder: str) -> None:
    """Defensa extra: la API ya valida, pero nunca se pasa a Applio nada fuera del --help."""
    if not (PITCH_RANGE[0] <= params.pitch <= PITCH_RANGE[1]) or isinstance(params.pitch, bool):
        raise ValueError("pitch fuera de rango")
    for value, (low, high) in (
        (params.index_rate, INDEX_RATE_RANGE),
        (params.protect, PROTECT_RANGE),
        (params.volume_envelope, VOLUME_ENVELOPE_RANGE),
    ):
        if not low <= value <= high:
            raise ValueError("parámetro fuera de rango")
    if params.f0_method not in F0_METHODS:
        raise ValueError("método de tono no admitido")
    if embedder not in EMBEDDERS:
        raise ConversionFailed("unsupported_model", f"El modelo usa un embedder que Voice Lab no admite: {embedder}.")
