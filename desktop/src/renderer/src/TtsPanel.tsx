import { useCallback, useEffect, useState } from 'react';
import type { TtsSynthesis, TtsVoices } from '../../shared/voice-lab-api';
import { Button, Card, ErrorState } from './components';
import { isFinalJob, JobStatus } from './JobStatus';

const MAX_CHARS = 5000;
const RECENT_LIMIT = 5;
/** length_scale de Piper: null = la velocidad que trae la voz; mayor que 1 = más lento. */
const SPEEDS: { label: string; value: number | null }[] = [
  { label: 'Normal', value: null },
  { label: 'Un poco más lenta', value: 1.15 },
  { label: 'Más lenta', value: 1.35 },
  { label: 'Un poco más rápida', value: 0.9 },
];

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
  return (
    <li className="convert-item">
      <div className="model-header">
        <strong>
          «{synthesis.text.length > 80 ? `${synthesis.text.slice(0, 80)}…` : synthesis.text}»
        </strong>
        <span className="prepare-hint">{new Date(synthesis.created_at).toLocaleString('es')}</span>
      </div>
      {!isFinalJob(synthesis.job) && (
        <JobStatus
          key={synthesis.job.id}
          jobId={synthesis.job.id}
          initialJob={synthesis.job}
          onFinished={onFinished}
        />
      )}
      {synthesis.job.status === 'failed' && (
        <ErrorState message={synthesis.job.error_message ?? 'No se pudo generar el audio.'} />
      )}
      {synthesis.job.status === 'cancelled' && <p className="prepare-hint">Cancelado.</p>}
      {synthesis.job.status === 'succeeded' && result && (
        <>
          <p className="prepare-hint">
            Voz base «{voice}» · {result.output.duration_seconds?.toFixed(1) ?? '?'} s de audio ·
            tardó {Math.round(result.total_seconds)} s en{' '}
            {result.device === 'cpu' ? 'CPU' : result.device}
          </p>
          <audio
            controls
            preload="none"
            aria-label={`Audio generado con ${voice}`}
            src={window.voiceLab.tts.fileUrl(synthesis.id)}
          />
          <div className="prepare-controls">
            <Button onClick={() => onShowResult(synthesis)}>Abrir carpeta del audio</Button>
          </div>
        </>
      )}
    </li>
  );
}

/** Paso 18: leer un texto con una voz base de Piper (aún sin convertirlo a tu voz). */
export function TtsPanel() {
  const [voices, setVoices] = useState<TtsVoices | null>(null);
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
        <h2>Texto a voz: voz base</h2>
        <p>
          Escribe un texto en español y Voice Lab lo lee con una voz base de Piper, sin internet.
          Todavía no es tu voz: convertirla con tu modelo llegará en el siguiente paso.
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
