/**
 * The film as a strip of pictures with its words and sound beneath. The playhead stays in the middle and the film runs
 * under it, as on a cutting table: drag or scroll to move through it, tap a picture or a line to open it.
 */
import { useEffect, useMemo, useReducer, useRef } from 'react';
import { ez } from './easy-words';
import type { Sound, Timeline } from '../../timeline/model';
import { buildStrip, momentOf, sceneAt, sceneSettle, soundAt, STRIP_SCALE, stripSounds, type StripScene } from '../../timeline/story-strip';
import type { ClipVisuals } from '../TimelineView';
import { clock } from './EasyShell';

const PICTURE = 58;        // px: how tall the pictures are; matches .ez-scene in easy.css.
const DRAG = 4;            // px before a press becomes a drag.
const WORDS_SETTLE = 0.8;  // Seconds until a line has finished appearing.
const WAVE_STEP = 3;       // px between the sound's bars.
const LOOK_AGAIN_MS = 500;

type Props = {
  timeline: Timeline; total: number; playhead: { current: number }; selectedId: string | null;
  visuals: (mediaId: number) => ClipVisuals; soundPeaks: (sound: Sound) => ClipVisuals['peaks']; mediaLength: (mediaId: number) => number | undefined;
  onSelect: (id: string) => void; onSeek: (t: number) => void; onScrubStart: () => void;
  onMore: (items: { id: string; label: string }[], x: number, y: number) => void;
};

/** A scene's own frames side by side, or its one picture repeated. */
function Film({ scene, visuals, duration }: { scene: StripScene; visuals: ClipVisuals; duration: number | undefined }) {
  const strip = visuals.filmstrip;
  if (!strip?.image.src || !strip.tile_height) return null;
  const { clip } = scene;
  const tile = PICTURE * (strip.tile_width / strip.tile_height), width = scene.length * STRIP_SCALE;
  const span = duration || clip.out || 1;
  return <>{Array.from({ length: Math.max(1, Math.ceil(width / tile)) }, (_, index) => {
    const along = Math.min(1, (index * tile) / width);
    const source = clip.freeze ?? (clip.reverse ? clip.out - along * (clip.out - clip.in) : clip.in + along * (clip.out - clip.in));
    const frame = Math.min(strip.tiles - 1, Math.max(0, Math.floor((source / span) * strip.tiles)));
    return <i key={index} style={{ left: index * tile, width: tile + 0.5, backgroundImage: `url("${strip.image.src}")`, backgroundSize: `${strip.tiles * 100}% 100%`, backgroundPosition: `${strip.tiles > 1 ? (frame / (strip.tiles - 1)) * 100 : 50}% 50%` }}/>;
  })}</>;
}

export function SceneStrip({ timeline, total, playhead, selectedId, visuals, soundPeaks, mediaLength, onSelect, onSeek, onScrubStart, onMore }: Props) {
  const strip = useMemo(() => buildStrip(timeline, total), [timeline, total]);
  const sounds = useMemo(() => stripSounds(timeline), [timeline]);
  const box = useRef<HTMLDivElement>(null), film = useRef<HTMLDivElement>(null), wave = useRef<HTMLCanvasElement>(null), whole = useRef<HTMLDivElement>(null);
  const press = useRef<{ x: number; from: number; moved: boolean } | null>(null);
  const justDragged = useRef(false);

  // Pictures load behind the scenes: look again until each has its frames.
  const [, again] = useReducer((n: number) => n + 1, 0);
  const missing = strip.scenes.some((scene) => !visuals(scene.clip.media_id).filmstrip) || sounds.some(({ sound }) => !soundPeaks(sound));
  useEffect(() => { if (!missing) return; const timer = window.setInterval(again, LOOK_AGAIN_MS); return () => window.clearInterval(timer); }, [missing]);

  // The film follows the playhead every frame, drawn straight to the page so playing never redraws the editor.
  useEffect(() => {
    let frame = 0, last = '';
    const draw = () => {
      frame = requestAnimationFrame(draw);
      const width = box.current?.clientWidth ?? 0, at = playhead.current;
      const colour = wave.current ? getComputedStyle(wave.current).color : '';
      const key = `${at}|${width}|${colour}`;
      if (!width || key === last) return;
      last = key;
      if (film.current) film.current.style.transform = `translate3d(${width / 2 - at * STRIP_SCALE}px,0,0)`;
      if (whole.current && total) { whole.current.style.setProperty('--at', `${Math.min(100, (at / total) * 100)}%`); whole.current.setAttribute('aria-valuenow', String(Math.round(at))); whole.current.setAttribute('aria-valuetext', clock(at)); }
      const canvas = wave.current, context = canvas?.getContext('2d');
      if (!canvas || !context) return;
      const dense = window.devicePixelRatio || 1, height = canvas.clientHeight;
      if (canvas.width !== Math.round(width * dense) || canvas.height !== Math.round(height * dense)) { canvas.width = Math.round(width * dense); canvas.height = Math.round(height * dense); }
      context.setTransform(dense, 0, 0, dense, 0, 0);
      context.clearRect(0, 0, width, height);
      context.fillStyle = colour;
      // Bars belong to moments of the film, not places on the screen, so they glide with it.
      const first = Math.ceil(((at - width / 2 / STRIP_SCALE) * STRIP_SCALE) / WAVE_STEP);
      for (let index = first; index * WAVE_STEP - at * STRIP_SCALE < width / 2; index += 1) {
        const time = (index * WAVE_STEP) / STRIP_SCALE;
        let level = -1;
        for (const { sound, start, end, volume } of sounds) {
          if (time < start || time >= end) continue;
          const peaks = soundPeaks(sound);
          level = Math.max(level, peaks?.peaks.length ? ((peaks.peaks[Math.floor((sound.in + (time - start) * (sound.speed || 1)) * peaks.peaks_per_second)] ?? 0) / 255) * volume : 0);
        }
        if (level < 0) continue;
        const tall = 1.5 + level * (height - 2);
        context.fillRect(index * WAVE_STEP - at * STRIP_SCALE + width / 2, (height - tall) / 2, 1.5, tall);
      }
    };
    draw();
    return () => cancelAnimationFrame(frame);
  }, [playhead, sounds, soundPeaks, total, missing]);

  const clamp = (time: number) => Math.max(0, Math.min(total, time));
  // Scrolling sideways runs the film. The page itself must not scroll or go back.
  const wheel = useRef<(event: WheelEvent) => void>(() => {});
  wheel.current = (event) => { const by = Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY; if (!by || event.ctrlKey) return; event.preventDefault(); onScrubStart(); onSeek(clamp(playhead.current + by / STRIP_SCALE)); };
  useEffect(() => { const element = box.current; if (!element) return; const listen = (event: WheelEvent) => wheel.current(event); element.addEventListener('wheel', listen, { passive: false }); return () => element.removeEventListener('wheel', listen); }, []);

  const open = (item: { id: string; start: number; length: number }, settle: number) => {
    if (justDragged.current) return;
    const to = momentOf(item, playhead.current, settle);
    if (to !== playhead.current) { onScrubStart(); onSeek(to); }
    onSelect(item.id);
  };
  const jump = (event: React.PointerEvent<HTMLDivElement>) => { const rect = event.currentTarget.getBoundingClientRect(); onScrubStart(); onSeek(clamp(((event.clientX - rect.left) / rect.width) * total)); };

  // One picture and one line take the Tab key; the arrows walk along from there.
  const tabScene = strip.scenes.find((scene) => scene.id === selectedId) ?? sceneAt(strip, playhead.current);
  const tabWords = strip.words.find((words) => words.id === selectedId) ?? strip.words[0];
  const walk = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
    if (!step) return;
    event.preventDefault(); event.stopPropagation();
    const row = [...(event.currentTarget.closest('[role=group]')?.querySelectorAll<HTMLButtonElement>('[data-item]') ?? [])];
    const next = row[row.indexOf(event.currentTarget) + step];
    if (next) { next.focus({ preventScroll: true }); next.click(); }
  };

  return <section className="ez-strip" aria-label={ez('Your video, scene by scene')}>
    <div className="ez-whole" ref={whole} role="slider" tabIndex={0} aria-label={ez('Move through the video')} aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={0}
      onPointerDown={(event) => { if (event.button !== 0 || !total) return; event.currentTarget.setPointerCapture(event.pointerId); jump(event); }}
      onPointerMove={(event) => { if (event.currentTarget.hasPointerCapture(event.pointerId)) jump(event); }}
      onKeyDown={(event) => { const by = event.key === 'ArrowRight' ? 5 : event.key === 'ArrowLeft' ? -5 : 0; if (!by) return; event.preventDefault(); event.stopPropagation(); onSeek(clamp(playhead.current + by)); }}><i/></div>
    <div className="ez-film-box" ref={box}
      onPointerDown={(event) => { if (event.button !== 0) return; justDragged.current = false; press.current = { x: event.clientX, from: playhead.current, moved: false }; }}
      onPointerMove={(event) => {
        const held = press.current;
        if (!held || !(event.buttons & 1)) { press.current = null; return; }
        const by = event.clientX - held.x;
        if (!held.moved && Math.abs(by) < DRAG) return;
        if (!held.moved) { held.moved = true; justDragged.current = true; onScrubStart(); event.currentTarget.setPointerCapture(event.pointerId); }
        onSeek(clamp(held.from - by / STRIP_SCALE));
      }}
      onPointerUp={() => { press.current = null; }} onPointerCancel={() => { press.current = null; }}>
      <div className="ez-film" ref={film}>
        <div className="ez-scenes" role="group" aria-label={ez('Pictures')}>{strip.scenes.map((scene, index) => <button key={scene.id} data-item className={`ez-scene ${scene.id === selectedId ? 'on' : ''}`} tabIndex={scene.id === tabScene?.id ? 0 : -1} aria-pressed={scene.id === selectedId}
          aria-label={ez('Picture {n}, {seconds} seconds', { n: index + 1, seconds: Math.round(scene.length * 10) / 10 })} style={{ left: scene.start * STRIP_SCALE, width: Math.max(2, scene.length * STRIP_SCALE - 2) }}
          onKeyDown={walk} onClick={() => open(scene, sceneSettle(scene.clip))}><Film scene={scene} visuals={visuals(scene.clip.media_id)} duration={mediaLength(scene.clip.media_id)}/>{scene.length * STRIP_SCALE >= 44 && <span>{ez('{n} s', { n: Math.round(scene.length) })}</span>}</button>)}</div>
        <div className="ez-words" role="group" aria-label={ez('Words')}>{strip.words.map((words) => <div key={words.id} className={`ez-line ${words.id === selectedId || words.more.some((item) => item.id === selectedId) ? 'on' : ''}`} data-keep-language style={{ left: words.start * STRIP_SCALE, width: Math.max(4, words.length * STRIP_SCALE - 3) }}>
          <button data-item tabIndex={words.id === tabWords?.id ? 0 : -1} onKeyDown={walk} aria-pressed={words.id === selectedId} title={words.text} onClick={() => open(words, WORDS_SETTLE)}>{words.text}</button>
          {words.more.length > 0 && <button className="ez-more" tabIndex={-1} aria-label={ez('{count} more here', { count: words.more.length })} title={ez('{count} more here', { count: words.more.length })} onClick={(event) => { if (justDragged.current) return; const rect = event.currentTarget.getBoundingClientRect(); onMore(words.more, rect.left, rect.top); }}>+{words.more.length}</button>}
        </div>)}</div>
      </div>
      <canvas className="ez-wave" ref={wave} aria-hidden="true" onClick={(event) => {
        if (justDragged.current) return;
        const rect = event.currentTarget.getBoundingClientRect();
        const id = soundAt(timeline, playhead.current + (event.clientX - rect.left - rect.width / 2) / STRIP_SCALE, selectedId);
        if (id) onSelect(id);
      }}/>
      <b className="ez-head" aria-hidden="true"/>
    </div>
  </section>;
}
