# Decision de motor: Applio (RVC)

Fecha: 2026-12-01 (Paso 9).

## Por que Applio

- Es la herramienta indicada en la arquitectura del proyecto para entrenar y convertir voces RVC.
- Tiene una interfaz de linea de comandos completa (`core.py`) con `preprocess`, `extract`,
  `train`, `index` e `infer`, de modo que Voice Lab puede usarlo como subproceso sin su
  interfaz web (Gradio no se instala).
- Se mantiene activamente y publica versiones etiquetadas.

## Version fijada

| Dato | Valor |
|---|---|
| Repositorio | https://github.com/IAHispano/Applio |
| Version | `Applio v3.7.2` (etiqueta `3.7.2`) |
| Commit | `445b0f628ad2481415871325b7012d01cc9b52bc` |
| Ubicacion | `engines/applio/runtime/` (no se versiona en este repositorio) |
| Python | 3.12 (el que usa `run-install.bat` de ese commit), venv propio en `engines/applio/.venv/` |
| PyTorch | 2.11.0+cpu (indice `https://download.pytorch.org/whl/cpu`) |
| Instalacion | `scripts/setup_applio.ps1` (con `-Prerequisites` descarga los modelos auxiliares) |

Cambios respecto al instalador oficial (documentados aqui a proposito):

- Se instala `requirements-engine.txt`, no `requirements.txt`: este ultimo solo anade la
  interfaz Gradio y `pypresence`, que Voice Lab no usa.
- Se quitan `onnxruntime-gpu` y los paquetes `nvidia-*` (solo sirven con GPU NVIDIA; este
  equipo tiene GPU AMD) y se usa `onnxruntime==1.22.0` (CPU), misma version que fija Applio.
- PyTorch se instala en version CPU. La aceleracion AMD se investiga en el Paso 12.
- No se usa Miniconda: se usa `py install 3.12` + `venv`.

## Licencias

- Codigo de Applio: MIT (`engines/applio/runtime/LICENSE`, Copyright (c) 2026 AI Hispano).
- Terminos de uso de Applio (`TERMS_OF_USE.md`): el audio procesado debe ser propio o con
  permiso; uso personal, academico y comercial permitidos con derechos adecuados; se prohibe
  el uso danino o ilegal. Voice Lab solo entrena con grabaciones de la propia usuaria.
- Pesos auxiliares: ver `THIRD_PARTY_NOTICES.md` (origen, licencia y SHA-256).

## Comandos disponibles (salida real de `--help`, Applio v3.7.2)

Ejecutado con `enginespplio\.venv\Scripts\python.exe core.py <comando> --help` desde
`engines/applio/runtime`. Los adaptadores deben usar SOLO estos argumentos.

### core.py --help

```text
Usage: core.py [OPTIONS] COMMAND [ARGS]...

Options:
  --version  Show the version and exit.
  --help     Show this message and exit.

Commands:
  audio-analyzer     Analyze an audio file and display information.
  batch-infer        Run voice conversion on multiple audio files in a...
  download           Download a model from a provided link.
  extract            Extract features from a preprocessed dataset.
  index              Generate an index file for an RVC model.
  infer              Run voice conversion on a single audio file.
  model-blender      Fuse two RVC models together.
  model-information  Display information about a trained model.
  model-onnx-export  Converting a .pth model to .onnx format
  preprocess         Preprocess a dataset for training.
  prerequisites      Install prerequisites for RVC.
  tensorboard        Launch TensorBoard for monitoring training progress.
  train              Train an RVC model.
  tts                Synthesise speech with TTS and apply voice conversion.
```

### preprocess

```text
Usage: core.py preprocess [OPTIONS]

  Preprocess a dataset for training.

Options:
  --model-name TEXT               Name of the model to train.  [required]
  --dataset-path TEXT             Path to the dataset directory.  [required]
  --sample-rate [32000|40000|48000]
                                  Target sampling rate.  [required]
  --cpu-cores INTEGER RANGE       Number of CPU cores to use.  [1<=x<=64]
  --cut-preprocess [Skip|Simple|Automatic]
                                  Dataset cutting method.
  --process-effects               Disable filters during preprocessing.
  --chunk-len [0.5|1.0|1.5|2.0|2.5|3.0|3.5|4.0|4.5|5.0]
                                  Chunk length in seconds.
  --overlap-len [0.0|0.1|0.2|0.3|0.4]
                                  Overlap length.
  --normalization-mode [none|pre|post]
                                  Normalization mode.
  --help                          Show this message and exit.
```

### extract

```text
Usage: core.py extract [OPTIONS]

  Extract features from a preprocessed dataset.

Options:
  --model-name TEXT               Name of the model.  [required]
  --f0-method [crepe|rmvpe|fcpe]  Pitch extraction method.
  --cpu-cores INTEGER RANGE       Number of CPU cores.  [1<=x<=64]
  --gpu TEXT                      GPU device to use (e.g. '0').
  --sample-rate [32000|40000|44100|48000]
                                  Target sampling rate.  [required]
  --embedder-model [contentvec|spin|spin-v2|chinese-hubert-base|japanese-hubert-base|korean-hubert-base|custom]
                                  Model used for generating speaker
                                  embeddings.
  --embedder-model-custom TEXT    Path to custom embedding model.
  --include-mutes INTEGER RANGE   Number of silent files to include.
                                  [0<=x<=10]
  --help                          Show this message and exit.
```

### train

```text
Usage: core.py train [OPTIONS]

  Train an RVC model.

Options:
  --model-name TEXT               Name of the model to train.  [required]
  --vocoder [HiFi-GAN|MRF HiFi-GAN|RefineGAN]
                                  Vocoder to use.
  --checkpointing                 Enable memory-efficient checkpointing.
  --save-every-epoch INTEGER RANGE
                                  Save checkpoint every N epochs.  [1<=x<=100;
                                  required]
  --save-only-latest              Keep only the latest checkpoint.
  --save-every-weights            Save model weights every epoch.
  --total-epoch INTEGER RANGE     Total number of training epochs.
                                  [1<=x<=10000]
  --sample-rate [32000|40000|48000]
                                  Training sampling rate.  [required]
  --batch-size INTEGER RANGE      Training batch size.  [1<=x<=50]
  --gpu TEXT                      GPU device to use.
  --pretrained / --no-pretrained  Use pretrained model for initialisation.
  --custom-pretrained             Use custom pretrained model paths.
  --g-pretrained-path TEXT        Path to pretrained generator.
  --d-pretrained-path TEXT        Path to pretrained discriminator.
  --cleanup                       Clean up previous training attempt.
  --cache-data-in-gpu             Cache training data in GPU memory.
  --index-algorithm [Auto|Faiss|KMeans]
                                  Index file generation algorithm.
  --help                          Show this message and exit.
```

### index

```text
Usage: core.py index [OPTIONS]

  Generate an index file for an RVC model.

Options:
  --model-name TEXT               Name of the model.  [required]
  --index-algorithm [Auto|Faiss|KMeans]
                                  Index file generation algorithm.
  --help                          Show this message and exit.
```

### infer

```text
Usage: core.py infer [OPTIONS]

  Run voice conversion on a single audio file.

Options:
  --input-path TEXT               Full path to the input audio file.
                                  [required]
  --output-path TEXT              Full path to the output audio file.
                                  [required]
  --pth-path TEXT                 Full path to the RVC model file (.pth).
                                  [required]
  --index-path TEXT               Full path to the index file (.index).
                                  [required]
  --cleanup-mode [off|light|speech]
                                  Optional file noise reduction. Speech may
                                  remove singing.
  --cleanup-strength FLOAT RANGE  Noise reduction limit in dB.  [1<=x<=30]
  --pitch INTEGER RANGE           Set the pitch of the audio. Higher values
                                  result in a higher pitch.  [-24<=x<=24]
  --index-rate FLOAT RANGE        Control the influence of the index file on
                                  the output.  [0<=x<=1]
  --volume-envelope FLOAT RANGE   Control the blending of the output's volume
                                  envelope.  [0<=x<=1]
  --protect FLOAT RANGE           Protect consonants and breathing sounds from
                                  artifacts.  [0<=x<=0.5]
  --f0-method [crepe|rmvpe|fcpe|hybrid[crepe+rmvpe]|hybrid[crepe+fcpe]|hybrid[rmvpe+fcpe]|hybrid[crepe+rmvpe+fcpe]]
                                  Choose the pitch extraction algorithm.
  --f0-autotune                   Apply a light autotune to the inferred
                                  audio.
  --f0-autotune-strength FLOAT RANGE
                                  Autotune strength (higher = more chromatic
                                  snap).  [0<=x<=1]
  --proposed-pitch                Enable proposed pitch adjustment.
  --proposed-pitch-threshold FLOAT RANGE
                                  Proposed pitch threshold value.
                                  [50<=x<=1199]
  --export-format [WAV|MP3|FLAC|OGG|M4A]
                                  Output audio format.
  --embedder-model [contentvec|spin|spin-v2|chinese-hubert-base|japanese-hubert-base|korean-hubert-base|custom]
                                  Model used for generating speaker
                                  embeddings.
  --embedder-model-custom TEXT    Path to a custom embedding model (only when
                                  --embedder-model is 'custom').
  --sid INTEGER                   Speaker ID for multi-speaker models.
  --formant-shifting              Apply formant shifting to the input audio.
  --formant-qfrency FLOAT         Formant shift frequency.
  --formant-timbre FLOAT          Formant shift timbre.
  --help                          Show this message and exit.
```

### model-information

```text
Usage: core.py model-information [OPTIONS]

  Display information about a trained model.

Options:
  --pth-path TEXT  Path to the .pth model file.  [required]
  --help           Show this message and exit.
```


---

# Piper (texto a voz, Paso 18)

## Por que Piper

TTS neuronal local (ONNX), rapido en CPU, sin internet tras instalar, con voces en espanol de
Espana y Mexico. El repositorio original `rhasspy/piper` (MIT) esta archivado; el paquete
mantenido es `piper-tts` de `github.com/OHF-Voice/piper1-gpl` (GPL-3.0-or-later). Voice Lab lo
ejecuta como programa aparte en su propio venv (no se enlaza con el codigo de Voice Lab).

## Version fijada

- `piper-tts==1.8.0` (PyPI, 2026-09-04; rueda `piper_tts-1.8.0-cp39-abi3-win_amd64.whl`,
  SHA-256 `5da9bfdb05dfe15da3536859d422e605483ffa6d2b3ec2c5b9593bae6b5aa6a4`). La 1.9.0 salio el
  2026-12-03: demasiado reciente para fijarla.
- `onnxruntime==1.22.0` (CPU, la misma que Applio) y `pathvalidate==3.3.1`.
- Python 3.12 en `engines/piper/.venv`; instalacion con `scripts/setup_piper.ps1`.
- Voces: catalogo versionado `engines/piper/voices.json` (fuente, revision fija del repositorio de
  voces, licencia y SHA-256). El servicio comprueba el SHA-256 antes de cada sintesis.
- Dispositivo: CPU (onnxruntime CPU; no se usa `--cuda`).

## Comportamiento comprobado

- `python -m piper` acepta argumentos desconocidos y los LEE COMO TEXTO (`parse_known_args`). Por
  eso el adaptador solo pasa opciones de la lista de abajo y el texto va en un archivo UTF-8 (`-i`).
- Sintetiza linea a linea y `--sentence-silence` solo separa frases de una misma linea: el
  adaptador junta el texto en una sola linea.
- Prueba de Claude (2026-12-05): «Hola, esta es una prueba...» (es_ES-davefx-medium) -> WAV PCM
  16 bits, 22 050 Hz, mono, 4,17 s, en ~4 s (incluye cargar Python y la voz).

## Opciones usadas (salida real de `python -m piper --help`, piper-tts 1.8.0)

```text
usage: __main__.py [-h] -m MODEL [-c CONFIG] [-i INPUT_FILE] [-f OUTPUT_FILE]
                   [-d OUTPUT_DIR] [--output-dir-naming {timestamp,text}]
                   [--output-raw] [-s SPEAKER] [--length-scale LENGTH_SCALE]
                   [--noise-scale NOISE_SCALE] [--noise-w-scale NOISE_W_SCALE]
                   [--cuda] [--sentence-silence SENTENCE_SILENCE]
                   [--volume VOLUME] [--no-normalize] [--data-dir DATA_DIR]
                   [--debug]

options:
  -h, --help            show this help message and exit
  -m MODEL, --model MODEL
                        Path to Onnx model file
  -c CONFIG, --config CONFIG
                        Path to model config file
  -i INPUT_FILE, --input-file INPUT_FILE, --input_file INPUT_FILE
                        Paths to input text files
  -f OUTPUT_FILE, --output-file OUTPUT_FILE, --output_file OUTPUT_FILE
                        Path to output WAV file (default: stdout)
  -d OUTPUT_DIR, --output-dir OUTPUT_DIR, --output_dir OUTPUT_DIR
                        Path to output directory (default: cwd)
  --output-dir-naming {timestamp,text}
                        Naming scheme for WAV files in output directory
                        (default: timestamp)
  --output-raw, --output_raw
                        Stream raw audio to stdout
  -s SPEAKER, --speaker SPEAKER
                        Id of speaker (default: 0)
  --length-scale LENGTH_SCALE, --length_scale LENGTH_SCALE
                        Phoneme length
  --noise-scale NOISE_SCALE, --noise_scale NOISE_SCALE
                        Generator noise
  --noise-w-scale NOISE_W_SCALE, --noise_w_scale NOISE_W_SCALE, --noise-w NOISE_W_SCALE, --noise_w NOISE_W_SCALE
                        Phoneme width noise
  --cuda                Use GPU
  --sentence-silence SENTENCE_SILENCE, --sentence_silence SENTENCE_SILENCE
                        Seconds of silence after each sentence
  --volume VOLUME       Volume multiplier (default: 1.0)
  --no-normalize        Don't normalize audio
  --data-dir DATA_DIR, --data_dir DATA_DIR
                        Data directory to check for voice models (default:
                        current directory)
  --debug               Print DEBUG messages to console
```

Voice Lab usa: `-m`, `-c`, `-i`, `-f`, `-s`, `--length-scale` (0,5-2; sin el, el de la voz) y
`--sentence-silence` (0-2 s). Los rangos los elige Voice Lab: el `--help` no los limita.
