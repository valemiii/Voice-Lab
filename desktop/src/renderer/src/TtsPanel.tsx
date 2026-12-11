import { useCallback, useEffect, useState } from 'react';
import type {
  ConversionParams,
  TtsSynthesis,
  TtsVoices,
  VoiceModel,
} from '../../shared/voice-lab-api';
import { Button, Card, ErrorState } from './components';
import { DEFAULT_PARAMS, PitchField } from './ConversionPanel';
import { formatServiceDateTime } from './dates';
import { ExportControls } from './ExportControls';
import { isFinalJob, JobStatus } from './JobStatus';
import { PresetControls } from './PresetControls';

const MAX_CHARS = 5000;
const RECENT_LIMIT = 5;
/** length_scale de Piper: null = la velocidad que trae la voz; mayor que 1 = más lento. */
const SPEEDS: { label: string; value: number | null }[] = [
  { label: 'Normal', value: null },
  { label: 'Un poco más lenta', value: 1.15 },
  { label: 'Más lenta', value: 1.35 },
  { label: 'Un poco más rápida', value: 0.9 },
];

function deviceLabel(device: string | undefined): string {
  return device === 'cpu' ? 'CPU' : 'dispositivo sin confirmar';
}

function SynthesisItem({
  synthesis,
  onFinished,
  onShowResult,
}: {
  synthesis: TtsSynthesis;
  onFinished: () => void;
  onShowResult: (synthesis: TtsSynthesis) => void;
}) {
  const result = synthesis.result;
  const voice = synthesis.parameters.voice_label ?? synthesis.voice_id;
  const model = synthesis.model_name;
  const pitch = synthesis.parameters.conversion?.pitch ?? 0;
  return (
    <li className="convert-item">
      <div className="model-header">
        <strong>
          «{synthesis.text.length > 80 ? `${synthesis.text.slice(0, 80)}…` : synthesis.text}»
        </strong>
        <span className="prepare-hint">{formatServiceDateTime(synthesis.created_at)}</span>
      </div>
      <p className="prepare-hint">
        Voz base «{voice}»
        {model && (
          <>
            {' '}
            → modelo «{model}» (tono {pitch > 0 ? '+' : ''}
            {pitch})
          </>
        )}
      </p>
      {!isFinalJob(synthesis.job) && (
        <JobStatus
          key={synthesis.job.id}
          jobId={synthesis.job.id}
          initialJob={synthesis.job}
          onFinished={onFinished}
        />
      )}
      {synthesis.job.status === 'failed' && (
        <>
          <ErrorState message={synthesis.job.error_message ?? 'No se pudo generar el audio.'} />
          {synthesis.failed_stage === 'conversion' && (
            <p className="prepare-hint">
              La voz base se generó, pero no se pudo pasar a tu voz: no se guardó ningún audio.
            </p>
          )}
        </>
      )}
      {synthesis.job.status === 'cancelled' && <p className="prepare-hint">Cancelado.</p>}
      {synthesis.job.status === 'succeeded' && result && (
        <>
          {result.conversion ? (
            <>
              <p className="prepare-hint">
                Tu voz con «{model ?? result.conversion.model.name ?? 'modelo borrado'}» ·{' '}
                {result.output.duration_seconds?.toFixed(1) ?? '?'} s de audio
                {result.chunks && result.chunks > 1 ? ` · ${result.chunks} fragmentos` : ''} · tardó{' '}
                {Math.round(result.total_seconds)} s en {deviceLabel(result.conversion.device)}
              </p>
              <audio
                controls
                preload="none"
                aria-label={`Audio con tu voz (${model ?? 'modelo'})`}
                src={window.voiceLab.tts.fileUrl(synthesis.id)}
              />
              <p className="prepare-hint">Voz base antes de convertir («{voice}»):</p>
              <audio
                controls
                preload="none"
                aria-label={`Voz base ${voice}`}
                src={window.voiceLab.tts.fileUrl(synthesis.id, 'base')}
              />
            </>
          ) : (
            <>
              <p className="prepare-hint">
                Solo voz base «{voice}» (sin convertir) ·{' '}
                {result.output.duration_seconds?.toFixed(1) ?? '?'} s de audio · tardó{' '}
                {Math.round(result.total_seconds)} s en {deviceLabel(result.device)}
              </p>
              <audio
                controls
                preload="none"
                aria-label={`Audio generado con ${voice}`}
                src={window.voiceLab.tts.fileUrl(synthesis.id)}
              />
            </>
          )}
          <div className="prepare-controls">
            <Button onClick={() => onShowResult(synthesis)}>Abrir carpeta del audio</Button>
          </div>
          <ExportControls kind="tts" id={synthesis.id} />
        </>
      )}
    </li>
  );
}

/** Pasos 18 y 19: leer un texto con una voz base de Piper y pasarlo a tu voz con tu modelo. */
export function TtsPanel() {
  const [voices, setVoices] = useState<TtsVoices | null>(null);
  const [models, setModels] = useState<VoiceModel[]>([]);
  const [modelId, setModelId] = useState('');
  const [params, setParams] = useState<ConversionParams>(DEFAULT_PARAMS);
  const [syntheses, setSyntheses] = useState<TtsSynthesis[]>([]);
  const [text, setText] = useState('');
  const [voiceId, setVoiceId] = useState('');
  const [speed, setSpeed] = useState(0);
  const [pause, setPause] = useState(0.2);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    const result = await window.voiceLab.tts.list();
    if (result.ok) setSyntheses(result.data.slice(0, RECENT_LIMIT));
    else setError(result.message);
  }, []);

  useEffect(() => {
    void (async () => {
      const result = await window.voiceLab.tts.voices();
      if (result.ok) {
        setVoices(result.data);
        const first = result.data.voices.find((voice) => voice.installed);
        setVoiceId((current) => current || (first?.id ?? ''));
      } else {
        setError(result.message);
      }
    })();
    void (async () => {
      const result = await window.voiceLab.models.list();
      if (result.ok) {
        const ready = result.data.filter((model) => model.status === 'ready');
        setModels(ready);
        setModelId((current) => current || (ready[0]?.id ?? ''));
      } else {
        setError(result.message);
      }
    })();
    void refresh();
  }, [refresh]);

  const running = syntheses.some((synthesis) => !isFinalJob(synthesis.job));
  const locked = starting || running;
  const installed = voices?.voices.filter((voice) => voice.installed) ?? [];
  const missing = voices?.voices.filter((voice) => !voice.installed) ?? [];
  const chosen = installed.find((voice) => voice.id === voiceId);
  const length = text.trim().length;

  async function generate() {
    setStarting(true);
    setError('');
    const result = await window.voiceLab.tts.start({
      text,
      voice_id: voiceId,
      speaker: 0,
      length_scale: SPEEDS[speed]?.value ?? null,
      sentence_silence: pause,
      model_id: modelId || null,
      conversion: modelId ? params : null,
    });
    setStarting(false);
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setSyntheses((current) => [result.data, ...current].slice(0, RECENT_LIMIT));
  }

  async function showResult(synthesis: TtsSynthesis) {
    const result = await window.voiceLab.tts.showResult(synthesis.id);
    if (!result.ok) setError(result.message);
  }

  return (
    <div className="models-list">
      <Card className="prepare-card">
        <h2>Escribe tu texto</h2>
        <p>
          Escribe un texto en español: Voice Lab lo lee con una voz base de Piper y, si eliges uno
          de tus modelos, lo pasa a tu voz. Todo sin internet. Con la CPU, convertir es lento: en
          este equipo, entre 4 y 8 s por cada segundo de audio.
        </p>

        <label className="convert-field">
          <span>
            Texto{' '}
            <small aria-live="polite">
              {length} / {MAX_CHARS}
            </small>
          </span>
          <textarea
            className="text-input"
            aria-label="Texto"
            rows={5}
            maxLength={MAX_CHARS}
            value={text}
            disabled={locked}
            placeholder="Hola, esta es una prueba de Voice Lab."
            onChange={(event) => setText(event.target.value)}
          />
        </label>

        <div className="prepare-controls">
          <label>
            Tu modelo{' '}
            <select
              className="text-input"
              aria-label="Tu modelo"
              value={modelId}
              disabled={locked}
              onChange={(event) => setModelId(event.target.value)}
            >
              {models.map((model) => (
                <option key={model.id} value={model.id}>
                  {model.name}
                </option>
              ))}
              <option value="">Ninguno: solo la voz base</option>
            </select>
          </label>
          <PitchField
            value={params.pitch}
            min={-24}
            max={24}
            disabled={locked || !modelId}
            onChange={(pitch) => setParams((current) => ({ ...current, pitch }))}
          />
        </div>
        {models.length === 0 && (
          <p className="prepare-hint">
            Aún no tienes modelos listos en «Mis modelos»: solo se puede generar la voz base.
          </p>
        )}
        {modelId && (
          <p className="prepare-hint">
            Tono: si la voz base es más grave que la tuya, súbelo (prueba entre +5 y +12); si es más
            aguda, bájalo. Escucha la voz base y tu voz para comparar.
          </p>
        )}
        {modelId && <PresetControls params={params} disabled={locked} onApply={setParams} />}

        <div className="prepare-controls">
          <label>
            Voz base{' '}
            <select
              className="text-input"
              aria-label="Voz base"
              value={voiceId}
              disabled={locked || installed.length === 0}
              onChange={(event) => setVoiceId(event.target.value)}
            >
              {installed.length === 0 && <option value="">No hay voces instaladas</option>}
              {installed.map((voice) => (
                <option key={voice.id} value={voice.id}>
                  {voice.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Velocidad{' '}
            <select
              className="text-input"
              aria-label="Velocidad"
              value={speed}
              disabled={locked}
              onChange={(event) => setSpeed(Number(event.target.value))}
            >
              {SPEEDS.map((option, index) => (
                <option key={option.label} value={index}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Pausa entre frases (s){' '}
            <input
              className="text-input"
              type="number"
              aria-label="Pausa entre frases"
              min={0}
              max={2}
              step={0.1}
              value={pause}
              disabled={locked}
              onChange={(event) => {
                const value = Number(event.target.value);
                if (Number.isFinite(value) && value >= 0 && value <= 2) setPause(value);
              }}
            />
          </label>
        </div>
        {chosen && (
          <p className="prepare-hint">
            {chosen.label} · {chosen.quality ?? ''} · licencia: {chosen.license}
          </p>
        )}
        {missing.length > 0 && (
          <p className="prepare-hint">
            Sin instalar: {missing.map((voice) => voice.label).join(', ')} ({missing[0]?.problem})
          </p>
        )}

        {error && <ErrorState message={error} />}
        <div className="prepare-controls">
          <Button
            variant="primary"
            disabled={locked || length === 0 || length > MAX_CHARS || !voiceId}
            onClick={() => void generate()}
          >
            {starting ? 'Iniciando…' : 'Generar'}
          </Button>
          {running && <span className="prepare-hint">Generando audio…</span>}
        </div>
      </Card>

      <Card className="prepare-card">
        <h2>Audios generados</h2>
        {syntheses.length === 0 ? (
          <p className="prepare-hint">Aquí aparecerán los audios que generes.</p>
        ) : (
          <ul className="convert-list">
            {syntheses.map((synthesis) => (
              <SynthesisItem
                key={synthesis.id}
                synthesis={synthesis}
                onFinished={() => void refresh()}
                onShowResult={(item) => void showResult(item)}
              />
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
