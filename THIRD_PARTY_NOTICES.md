# Avisos de terceros

Las dependencias de escritorio estan fijadas en `desktop/package-lock.json`.
Las del servicio Python en `ai-service/requirements*.txt`.

Antes de incorporar Piper, voces, modelos u otros componentes de terceros, registrar
aqui su URL oficial, version, licencia y, para pesos descargados, el SHA-256.

## Applio (motor RVC)

- URL: https://github.com/IAHispano/Applio
- Version: v3.7.2, commit `445b0f628ad2481415871325b7012d01cc9b52bc`
- Licencia del codigo: MIT (Copyright (c) 2026 AI Hispano). Terminos de uso adicionales en
  `engines/applio/runtime/TERMS_OF_USE.md` (solo audio propio o con permiso; sin uso danino).
- Instalado en `engines/applio/runtime` (no versionado) con `scripts/setup_applio.ps1`.
- Dependencias Python: `requirements-engine.txt` de ese commit, con los cambios descritos en
  `docs/ENGINE_DECISION.md`.

## Pesos auxiliares de Applio (descargados el 2026-12-01)

- Fuente: la que usa el propio Applio (`rvc/lib/tools/prerequisites_download.py`):
  `https://huggingface.co/IAHispano/Applio/resolve/main/Resources/<ruta>`
- Revision del repositorio de Hugging Face al descargar: `c5334d9fa3ce00abe8551c6ff7a56cdfa1a0ce55`
- Licencia declarada por ese repositorio: MIT. Modelo base declarado: `lj1995/VoiceConversionWebUI`;
  dataset declarado: `CSTR-Edinburgh/vctk`. No se verificaron por separado las licencias de origen
  de cada predictor/embedder (RMVPE, FCPE, Swift, ContentVec); se registran tal como las publica
  ese repositorio.
- Descargados con `core.py prerequisites --models --pretraineds-hifigan --no-exe`
  (no se descargaron `ffmpeg.exe`/`ffprobe.exe`; se usa el FFmpeg del sistema).
- SHA-256 comprobados contra el `lfs.oid` que publica la API de Hugging Face: todos coinciden.

| Archivo remoto (`Resources/`) | Destino en `engines/applio/runtime/` | Bytes | SHA-256 |
|---|---|---|---|
| `pretrained_v2/f0D32k.pth` | `rvc/models/pretraineds/hifi-gan/f0D32k.pth` | 142.875.703 | `bd7134e7793674c85474d5145d2d982e3c5d8124fc7bb6c20f710ed65808fa8a` |
| `pretrained_v2/f0D40k.pth` | `rvc/models/pretraineds/hifi-gan/f0D40k.pth` | 142.875.703 | `6b6ab091e70801b28e3f41f335f2fc5f3f35c75b39ae2628d419644ec2b0fa09` |
| `pretrained_v2/f0D48k.pth` | `rvc/models/pretraineds/hifi-gan/f0D48k.pth` | 142.875.703 | `2269b73c7a4cf34da09aea99274dabf99b2ddb8a42cbfb065fb3c0aa9a2fc748` |
| `pretrained_v2/f0G32k.pth` | `rvc/models/pretraineds/hifi-gan/f0G32k.pth` | 73.950.049 | `2332611297b8d88c7436de8f17ef5f07a2119353e962cd93cda5806d59a1133d` |
| `pretrained_v2/f0G40k.pth` | `rvc/models/pretraineds/hifi-gan/f0G40k.pth` | 73.106.273 | `3b2c44035e782c4b14ddc0bede9e2f4a724d025cd073f736d4f43708453adfcb` |
| `pretrained_v2/f0G48k.pth` | `rvc/models/pretraineds/hifi-gan/f0G48k.pth` | 75.465.569 | `b5d51f589cc3632d4eae36a315b4179397695042edc01d15312e1bddc2b764a4` |
| `predictors/rmvpe.pt` | `rvc/models/predictors/rmvpe.pt` | 181.184.272 | `6d62215f4306e3ca278246188607209f09af3dc77ed4232efdd069798c4ec193` |
| `predictors/fcpe.pt` | `rvc/models/predictors/fcpe.pt` | 43.362.881 | `8544427eebbf2baef6213cc9a05057e46961617a8e5bd96975a0d42da6a09059` |
| `predictors/swift.onnx` | `rvc/models/predictors/swift.onnx` | 135.090 | `6385e8c2ebc3872e82c9ff5946228de44cd3be77a750ea53698b7dbfe94b0a22` |
| `embedders/contentvec/pytorch_model.bin` | `rvc/models/embedders/contentvec/pytorch_model.bin` | 378.342.945 | `d8dd400e054ddf4e6be75dab5a2549db748cc99e756a097c496c099f65a4854e` |
| `embedders/contentvec/config.json` | `rvc/models/embedders/contentvec/config.json` | 1.388 | `2ddde063b795d38d9051a7215a092fecf4cfe148b54251e38de51d88d356898b` |
