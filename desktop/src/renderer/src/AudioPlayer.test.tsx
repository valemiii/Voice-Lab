import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AudioPlayer } from './AudioPlayer';

const SOURCES = [
  { label: 'Original', url: 'voicelab-media://conversion/x/input' },
  { label: 'Resultado', url: 'voicelab-media://conversion/x/output' },
];

function audioElement(): HTMLAudioElement {
  return document.querySelector('audio') as HTMLAudioElement;
}

function loaded(element: HTMLAudioElement, duration: number) {
  Object.defineProperty(element, 'duration', { configurable: true, value: duration });
  fireEvent.loadedMetadata(element);
}

describe('Reproductor', () => {
  let play: ReturnType<typeof vi.fn<(this: HTMLMediaElement) => Promise<void>>>;
  let pause: ReturnType<typeof vi.fn<(this: HTMLMediaElement) => void>>;

  beforeEach(() => {
    play = vi.fn(function (this: HTMLMediaElement): Promise<void> {
      Object.defineProperty(this, 'paused', { configurable: true, value: false });
      this.dispatchEvent(new Event('play'));
      return Promise.resolve();
    });
    pause = vi.fn(function (this: HTMLMediaElement): void {
      Object.defineProperty(this, 'paused', { configurable: true, value: true });
      this.dispatchEvent(new Event('pause'));
    });
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(play);
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(pause);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('reproduce y pausa', async () => {
    const user = userEvent.setup();
    render(<AudioPlayer title="Mi audio" sources={SOURCES.slice(1)} />);
    await user.click(screen.getByRole('button', { name: 'Reproducir' }));
    expect(play).toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Pausa' }));
    expect(pause).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Reproducir' })).toBeTruthy();
  });

  it('salta con la barra y muestra el tiempo', () => {
    render(<AudioPlayer title="Mi audio" sources={SOURCES.slice(1)} />);
    const seek = screen.getByRole('slider', { name: 'Posición' }) as HTMLInputElement;
    expect(seek.disabled).toBe(true); // sin duración todavía
    loaded(audioElement(), 75);
    expect(seek.disabled).toBe(false);
    expect(screen.getByText('0:00 / 1:15')).toBeTruthy();
    fireEvent.change(seek, { target: { value: '42' } });
    expect(audioElement().currentTime).toBe(42);
    expect(screen.getByText('0:42 / 1:15')).toBeTruthy();
  });

  it('cambia el volumen', () => {
    render(<AudioPlayer title="Mi audio" sources={SOURCES.slice(1)} />);
    fireEvent.change(screen.getByRole('slider', { name: 'Volumen' }), { target: { value: '0.3' } });
    expect(audioElement().volume).toBeCloseTo(0.3);
  });

  it('alterna entre original y resultado en la misma posición y sigue sonando', async () => {
    const user = userEvent.setup();
    render(<AudioPlayer title="Mi audio" sources={SOURCES} />);
    expect(audioElement().getAttribute('src')).toBe(SOURCES[1]!.url);
    expect(screen.getByRole('radio', { name: 'Resultado' }).getAttribute('aria-checked')).toBe(
      'true',
    );
    loaded(audioElement(), 10);
    await user.click(screen.getByRole('button', { name: 'Reproducir' }));
    audioElement().currentTime = 6;

    await user.click(screen.getByRole('radio', { name: 'Original' }));
    expect(audioElement().getAttribute('src')).toBe(SOURCES[0]!.url);
    expect(audioElement().getAttribute('aria-label')).toBe('Mi audio: Original');
    play.mockClear();
    loaded(audioElement(), 10);
    expect(audioElement().currentTime).toBe(6);
    expect(play).toHaveBeenCalled();
  });
});
