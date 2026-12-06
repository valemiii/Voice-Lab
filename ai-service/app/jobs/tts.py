"""Trabajo "synthesize_text" (Paso 18): texto -> WAV con una voz base de Piper.

- Comprueba la voz (SHA-256 contra engines/piper/voices.json) y llama al adaptador.
- outputs/tts/<síntesis>/ queda con speech.wav y tts.json (texto, voz, ajustes, motor,
  dispositivo y duración). Si algo falla o se cancela, esa carpeta no queda a medias.
- Paso 19 (`synthesize_with_model`): el texto se divide por frases en fragmentos, Piper lee
  cada uno (voz base), Applio convierte cada fragmento con el modelo de la usuaria y FFmpeg los
  une. Quedan speech.wav (voz base unida) y «<texto> - <modelo>.wav» (resultado). Si falla, el
  código de error empieza por «tts:» o «conversion:» para decir qué parte falló, y no queda
  ningún audio: nunca se ofrece como «tu voz» algo que no se convirtió.

Corre en el proceso hijo del trabajo: no usa la base de datos.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.engines.applio import APPLIO_COMMIT, APPLIO_VERSION, ApplioNotInstalled, locate_applio
from app.engines.conversion import ConversionCancelled, ConversionFailed, ConversionParams
from app.engines.conversion.applio_adapter import ApplioConversionEngine
from app.engines.tts import TtsCancelled, TtsFailed, TtsSettings
from app.engines.tts.piper_adapter import PiperNotInstalled, PiperTtsEngine, locate_piper, normalize_text
from app.jobs.convert import check_exported_model, model_summary, output_name
from app.jobs.export import INDEX_FILE, MODEL_FILE
from app.jobs.prepare import _ffmpeg
from app.jobs.train import write_json
from app.jobs.worker import JobCancelled, JobContext, JobFailure
from app.storage import AudioValidationError, probe_audio, safe_path, sha256_of

SPEECH_FILE = "speech.wav"
RESULT_FILE = "tts.json"
# Fragmentos de texto que se leen y convierten por separado (Applio carga el modelo en cada uno).
CHUNK_MAX_CHARS = 400
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
STAGE_PREFIX = {
    "tts": "Falló la voz base (Piper)",
    "conversion": "Falló la conversión con tu modelo (Applio)",
}


def split_text(text: str, max_chars: int = CHUNK_MAX_CHARS) -> list[str]:
    """Divide el texto por frases y las agrupa en fragmentos de hasta `max_chars` caracteres.

    Una frase más larga se corta en una coma o, si no hay, en un espacio. No se pierde ni se
    reordena texto: unir los fragmentos con un espacio devuelve el texto normalizado.
    """
    pieces: list[str] = []
    for sentence in _SENTENCE_END.split(normalize_text(text)):
        while len(sentence) > max_chars:
            cut = sentence.rfind(", ", 0, max_chars)
            if cut <= 0:
                cut = sentence.rfind(" ", 0, max_chars)
            cut = cut + 1 if cut > 0 else max_chars
            pieces.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            pieces.append(sentence)
    chunks: list[str] = []
    for piece in pieces:
        if chunks and len(chunks[-1]) + 1 + len(piece) <= max_chars:
            chunks[-1] = f"{chunks[-1]} {piece}"
        else:
            chunks.append(piece)
    return chunks


def join_wavs(ffmpeg: str, parts: list[Path], gap_seconds: float, target: Path) -> None:
    """Une WAV en uno solo (mono, 16 bits, frecuencia del primero) con `gap_seconds` de silencio entre ellos."""
    rate = probe_audio(parts[0]).sample_rate or 44100
    arguments = [ffmpeg, "-v", "error", "-nostdin", "-y"]
    filters = []
    for index, part in enumerate(parts):
        arguments += ["-i", str(part)]
        pad = f",apad=pad_dur={gap_seconds:g}" if gap_seconds > 0 and index < len(parts) - 1 else ""
        filters.append(f"[{index}:a]aresample={rate},aformat=sample_fmts=s16:channel_layouts=mono{pad}[a{index}]")
    labels = "".join(f"[a{index}]" for index in range(len(parts)))
    filters.append(f"{labels}concat=n={len(parts)}:v=0:a=1[out]")
    arguments += ["-filter_complex", ";".join(filters), "-map", "[out]", "-c:a", "pcm_s16le", str(target)]
    result = subprocess.run(
        arguments,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    if result.returncode != 0 or not target.is_file():
        raise JobFailure("join_failed", f"FFmpeg no pudo unir los fragmentos: {result.stderr.strip()[:300]}")


def file_title(text: str, max_chars: int = 40) -> str:
    """Comienzo del texto para el nombre del archivo, sin cortar palabras."""
    line = re.sub(r"[\\/]+", " ", normalize_text(text))
    if len(line) <= max_chars:
        return line
    cut = line.rfind(" ", 0, max_chars + 1)
    return line[: cut if cut > 0 else max_chars]


def _stage_failure(stage: str, code: str, message: str) -> JobFailure:
    return JobFailure(f"{stage}:{code}", f"{STAGE_PREFIX[stage]}: {message}")


def _audio_summary(path: Path) -> dict[str, Any]:
    probe = probe_audio(path)
    return {
        "file": path.name,
        "sha256": sha256_of(path),
        "size_bytes": path.stat().st_size,
        "duration_seconds": probe.duration_seconds,
        "sample_rate": probe.sample_rate,
    }


def synthesize_text_job(context: JobContext, params: dict[str, Any]) -> None:
    data_dir = Path(params["data_dir"])
    synthesis_id = str(params["synthesis_id"])
    settings = TtsSettings(**params["settings"])
    try:
        engine = PiperTtsEngine(locate_piper())
    except PiperNotInstalled as exc:
        raise JobFailure("piper_missing", str(exc)) from None

    target = safe_path(data_dir, "outputs", "tts", synthesis_id)
    if target.exists():
        raise JobFailure("already_exists", "Ya existe una carpeta para esta síntesis.")
    target.mkdir(parents=True)
    started = time.monotonic()
    try:
        context.progress(None, "Generando", "Piper está leyendo el texto")
        try:
            result = engine.synthesize_text(
                str(params["text"]),
                str(params["voice_id"]),
                settings,
                target / SPEECH_FILE,
                on_line=lambda line: context.log(f"[piper] {line}"),
                should_cancel=lambda: context.cancel_requested,
            )
        except TtsCancelled:
            raise JobCancelled() from None
        except TtsFailed as exc:
            raise JobFailure(exc.code, exc.message) from None

        context.progress(None, "Comprobando", "Comprobando el audio generado")
        try:
            probe = probe_audio(result.output_path)
        except AudioValidationError as exc:
            raise JobFailure("invalid_output", f"El audio generado no es válido: {exc}") from None
        voice = next(v for v in engine.list_voices() if v.id == params["voice_id"])
        summary = {
            "id": synthesis_id,
            "engine": engine.name,
            "engine_version": engine.version,
            "device": result.device,
            "voice": {"id": voice.id, "label": voice.label, "language": voice.language, "license": voice.license},
            "text": normalize_text(str(params["text"])),
            "settings": {
                "speaker": settings.speaker,
                "length_scale": settings.length_scale,
                "sentence_silence": settings.sentence_silence,
            },
            "output": {
                "file": SPEECH_FILE,
                "sha256": sha256_of(result.output_path),
                "size_bytes": result.output_path.stat().st_size,
                "duration_seconds": probe.duration_seconds,
                "sample_rate": probe.sample_rate,
            },
            "engine_seconds": result.engine_seconds,
            "total_seconds": round(time.monotonic() - started, 2),
            "finished_at": datetime.now(UTC).isoformat(),
        }
        write_json(target / RESULT_FILE, summary)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    seconds = summary["output"]["duration_seconds"] or 0
    context.progress(100, "Terminado", f"Audio generado ({seconds:.1f} s) en {summary['total_seconds']:.0f} s (CPU)")


def synthesize_with_model_job(context: JobContext, params: dict[str, Any]) -> None:
    """Función A: texto -> Piper (voz base) -> Applio con el modelo de la usuaria -> WAV final."""
    data_dir = Path(params["data_dir"])
    synthesis_id = str(params["synthesis_id"])
    model_id = str(params["model_id"])
    settings = TtsSettings(**params["settings"])
    conversion = ConversionParams(**params["conversion"])
    try:
        piper = PiperTtsEngine(locate_piper())
    except PiperNotInstalled as exc:
        raise _stage_failure("tts", "piper_missing", str(exc)) from None
    try:
        applio = ApplioConversionEngine(locate_applio())
    except ApplioNotInstalled as exc:
        raise _stage_failure("conversion", "applio_missing", str(exc)) from None
    ffmpeg = _ffmpeg()

    context.progress(None, "Comprobando", "Comprobando el modelo (SHA-256)")
    try:
        model_dir, record = check_exported_model(data_dir, model_id)
    except JobFailure as exc:
        raise _stage_failure("conversion", exc.code, exc.message) from None
    embedder = str(record.get("applio", {}).get("embedder") or "contentvec")
    chunks = split_text(str(params["text"]))
    if not chunks:
        raise _stage_failure("tts", "empty_text", "El texto está vacío.")

    target = safe_path(data_dir, "outputs", "tts", synthesis_id)
    if target.exists():
        raise JobFailure("already_exists", "Ya existe una carpeta para esta síntesis.")
    work = target / "work"
    work.mkdir(parents=True)
    started = time.monotonic()
    total = len(chunks)
    try:
        # 1. Voz base: Piper lee cada fragmento.
        base_parts: list[Path] = []
        piper_seconds = 0.0
        for number, chunk in enumerate(chunks, start=1):
            context.progress(None, "Voz base", f"Piper lee el fragmento {number} de {total}")
            context.log(f"Fragmento {number}/{total}: {len(chunk)} caracteres")
            try:
                result = piper.synthesize_text(
                    chunk,
                    str(params["voice_id"]),
                    settings,
                    work / f"base_{number:03d}.wav",
                    on_line=lambda line: context.log(f"[piper] {line}"),
                    should_cancel=lambda: context.cancel_requested,
                )
            except TtsCancelled:
                raise JobCancelled() from None
            except TtsFailed as exc:
                raise _stage_failure("tts", exc.code, exc.message) from None
            piper_seconds += result.engine_seconds
            base_parts.append(result.output_path)
        base = target / SPEECH_FILE
        try:
            join_wavs(ffmpeg, base_parts, settings.sentence_silence, base)
            base_summary = _audio_summary(base)
        except (JobFailure, AudioValidationError) as exc:
            raise _stage_failure("tts", "invalid_output", getattr(exc, "message", str(exc))) from None
        context.check_cancelled()

        # 2. Conversión: Applio pasa cada fragmento a la voz del modelo.
        converted: list[Path] = []
        device = "unknown"
        applio_seconds = 0.0
        for number, part in enumerate(base_parts, start=1):
            context.progress(
                None if total == 1 else (number - 1) * 100 / total,
                "Convirtiendo",
                f"Applio convierte el fragmento {number} de {total} con «{record.get('name')}»",
            )
            try:
                result = applio.convert_audio(
                    part,
                    work / f"converted_{number:03d}.wav",
                    model_dir / MODEL_FILE,
                    model_dir / INDEX_FILE,
                    conversion,
                    embedder=embedder,
                    on_line=lambda line: context.log(f"[applio] {line}"),
                    should_cancel=lambda: context.cancel_requested,
                )
            except ConversionCancelled:
                raise JobCancelled() from None
            except ConversionFailed as exc:
                raise _stage_failure("conversion", exc.code, exc.message) from None
            try:
                probe_audio(result.output_path)
            except AudioValidationError as exc:
                raise _stage_failure("conversion", "invalid_output", f"El audio convertido no es válido: {exc}") from None
            device = result.device
            applio_seconds += result.engine_seconds or 0.0
            converted.append(result.output_path)

        context.progress(None if total == 1 else 100, "Uniendo", "Uniendo los fragmentos convertidos")
        final = target / output_name(f"{file_title(str(params['text']))}.txt", str(record.get("name", "")))
        try:
            join_wavs(ffmpeg, converted, settings.sentence_silence, final)
            output_summary = _audio_summary(final)
        except (JobFailure, AudioValidationError) as exc:
            raise _stage_failure("conversion", "invalid_output", getattr(exc, "message", str(exc))) from None
        shutil.rmtree(work)

        voice = next(v for v in piper.list_voices() if v.id == params["voice_id"])
        summary = {
            "id": synthesis_id,
            "engine": piper.name,
            "engine_version": piper.version,
            "device": "cpu",
            "voice": {"id": voice.id, "label": voice.label, "language": voice.language, "license": voice.license},
            "text": normalize_text(str(params["text"])),
            "settings": {
                "speaker": settings.speaker,
                "length_scale": settings.length_scale,
                "sentence_silence": settings.sentence_silence,
            },
            "chunks": total,
            "base": base_summary,
            "conversion": {
                "engine": applio.name,
                "engine_version": APPLIO_VERSION,
                "engine_commit": APPLIO_COMMIT,
                "device": device,
                "parameters": {
                    "pitch": conversion.pitch,
                    "f0_method": conversion.f0_method,
                    "index_rate": conversion.index_rate,
                    "protect": conversion.protect,
                    "volume_envelope": conversion.volume_envelope,
                    "embedder": embedder,
                },
                "model": model_summary(model_id, record),
                "engine_seconds": round(applio_seconds, 2),
            },
            "output": output_summary,
            "engine_seconds": round(piper_seconds, 2),
            "total_seconds": round(time.monotonic() - started, 2),
            "finished_at": datetime.now(UTC).isoformat(),
        }
        write_json(target / RESULT_FILE, summary)
    except BaseException:
        # Nada a medias: ni la voz base ni un resultado que no sea de verdad su voz.
        shutil.rmtree(target, ignore_errors=True)
        raise
    seconds = output_summary["duration_seconds"] or 0
    where = "CPU" if device == "cpu" else "dispositivo sin confirmar"
    context.progress(100, "Terminado", f"Audio con tu voz ({seconds:.1f} s) en {summary['total_seconds']:.0f} s ({where})")
