import { useEffect, useRef, useState } from 'react';
import { Button } from './components';

export interface PlayerSource {
  /** Nombre del botón para alternar, p. ej. «Original» o «Resultado». */
  label: string;
  url: string;
}

function clock(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return '0:00';
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

/**
 * Paso 20: reproductor con reproducir/pausa, barra para saltar, volumen y, si hay dos audios,
 * alternar entre ellos (original/resultado) en la misma posición para compararlos.
 */
export function AudioPlayer({ title, sources }: { title: string; sources: PlayerSource[] }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [index, setIndex] = useState(sources.length - 1);
  const [playing, setPlaying] = useState(false);
  const [position, setPosition] = useState(0);
  const [duration, setDuration] = useState(0);
  const [volume, setVolume] = useState(1);
  // Al alternar: dónde seguir y si seguía sonando.
  const resume = useRef<{ time: number; play: boolean } | null>(null);
  const current = sources[Math.min(index, sources.length - 1)];

  useEffect(() => {
    if (audio.current) audio.current.volume = volume;
  }, [volume]);

  function play(element: HTMLAudioElement) {
    const started = element.play() as Promise<void> | undefined;
    started?.catch(() => setPlaying(false));
  }

  function toggle() {
    const element = audio.current;
    if (!element) return;
    if (element.paused) play(element);
    else element.pause();
  }

  function choose(next: number) {
    const element = audio.current;
    if (next === index || !element) return;
    resume.current = { time: element.currentTime, play: !element.paused };
    element.pause();
    setIndex(next);
  }

  if (!current) return null;
  return (
    <div className="audio-player" role="group" aria-label={title}>
      <audio
        ref={audio}
        preload="metadata"
        aria-label={`${title}: ${current.label}`}
        src={current.url}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onTimeUpdate={(event) => setPosition(event.currentTarget.currentTime)}
        onLoadedMetadata={(event) => {
          const element = event.currentTarget;
          setDuration(Number.isFinite(element.duration) ? element.duration : 0);
          element.volume = volume;
          const pending = resume.current;
          resume.current = null;
          if (pending) {
            element.currentTime = Math.min(pending.time, element.duration || pending.time);
            setPosition(element.currentTime);
            if (pending.play) play(element);
          } else {
            setPosition(0);
          }
        }}
      />
      {sources.length > 1 && (
        <div className="player-switch" role="radiogroup" aria-label="Qué audio escuchar">
          {sources.map((source, option) => (
            <button
              key={source.label}
              type="button"
              role="radio"
              aria-checked={option === index}
              className={`button ${option === index ? 'button-primary' : 'button-secondary'}`}
              onClick={() => choose(option)}
            >
              {source.label}
            </button>
          ))}
        </div>
      )}
      <div className="player-controls">
        <Button onClick={toggle} aria-label={playing ? 'Pausa' : 'Reproducir'}>
          {playing ? '❚❚' : '▶'}
        </Button>
        <input
          type="range"
          className="player-seek"
          aria-label="Posición"
          min={0}
          max={duration || 0}
          step={0.01}
          value={Math.min(position, duration || 0)}
          disabled={!duration}
          onChange={(event) => {
            const value = Number(event.target.value);
            if (audio.current) audio.current.currentTime = value;
            setPosition(value);
          }}
        />
        <span className="player-time">
          {clock(position)} / {clock(duration)}
        </span>
        <label className="player-volume">
          <span aria-hidden="true">🔊</span>
          <input
            type="range"
            aria-label="Volumen"
            min={0}
            max={1}
            step={0.05}
            value={volume}
            onChange={(event) => setVolume(Number(event.target.value))}
          />
        </label>
      </div>
    </div>
  );
}
