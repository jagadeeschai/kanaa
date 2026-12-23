/**
 * The simple editor's own pieces round the shared preview: the top bar, one quiet row of buttons and the heading of
 * its side panel. Everything they do goes through the same editor state as All tools.
 */
import { useEffect, useRef, useState, type RefObject } from 'react';
import { ArrowLeft, Copy, Image, Maximize, MessageCircle, Music, Pause, Play, RectangleHorizontal, RectangleVertical, Redo2, Sparkles, Square, Trash2, Type, Undo2, X, type LucideIcon } from 'lucide-react';
import { ez } from './easy-words';

const LINE = 1.6;  // One thin line for every icon.

export function EasyTop({ name, saved, onBack, onUndo, onRedo, onAllTools, onFinish }: { name: string; saved: string; onBack: () => void; onUndo: (() => void) | null; onRedo: (() => void) | null; onAllTools: () => void; onFinish: (() => void) | null }) {
  return <header className="ez-top">
    <button className="ez-back" onClick={onBack}><ArrowLeft size={18} strokeWidth={LINE}/><span>{ez('My videos')}</span></button>
    <div className="ez-name"><strong data-keep-language title={name}>{name}</strong><span role="status" className={saved === 'failed' ? 'failed' : ''}>{saved === 'failed' ? ez('Could not save') : saved === 'saving' ? ez('Saving…') : ''}</span></div>
    <div className="ez-top-end">
      <button className="ez-icon" disabled={!onUndo} onClick={() => onUndo?.()} aria-label={ez('Undo')} title={`${ez('Undo')} (⌘Z)`}><Undo2 size={18} strokeWidth={LINE}/></button>
      <button className="ez-icon" disabled={!onRedo} onClick={() => onRedo?.()} aria-label={ez('Redo')} title={`${ez('Redo')} (⇧⌘Z)`}><Redo2 size={18} strokeWidth={LINE}/></button>
      <button className="ez-quiet" onClick={onAllTools}>{ez('More tools')}</button>
      <button className="ez-go" disabled={!onFinish} onClick={() => onFinish?.()}>{ez('Finish')}</button>
    </div>
  </header>;
}

/** Each button opens one of the editor's own panels. */
export const DOORS = [
  { tab: 'media', label: 'Pictures', Icon: Image }, { tab: 'text', label: 'Words', Icon: Type }, { tab: 'audio', label: 'Song', Icon: Music },
  { tab: 'themes', label: 'Style', Icon: Sparkles }, { tab: 'ask', label: 'Ask Kanaa', Icon: MessageCircle },
] as const satisfies readonly { tab: string; label: string; Icon: LucideIcon }[];
export type Door = (typeof DOORS)[number]['tab'];

export const clock = (seconds: number) => { const whole = Math.max(0, Math.floor(seconds + 1e-6)); return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`; };

/** The time, written straight to the page while playing so the editor isn't redrawn for it. */
function Clock({ playhead, total }: { playhead: RefObject<number> | { current: number }; total: number }) {
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    let frame = 0;
    const tick = () => { const text = clock(playhead.current ?? 0); if (box.current && box.current.textContent !== text) box.current.textContent = text; frame = requestAnimationFrame(tick); };
    tick();
    return () => cancelAnimationFrame(frame);
  }, [playhead]);
  return <span className="ez-clock"><span ref={box}>0:00</span> <small>/ {clock(total)}</small></span>;
}

export function EasyBar({ playing, total, playhead, ratio, door, onPlay, onDoor, onShape, onFullScreen }: { playing: boolean; total: number; playhead: { current: number }; ratio: number; door: Door | null; onPlay: () => void; onDoor: (door: Door | null) => void; onShape: () => void; onFullScreen: () => void }) {
  const Shape = ratio > 1.05 ? RectangleHorizontal : ratio < 0.95 ? RectangleVertical : Square;
  return <div className="ez-bar">
    <div className="ez-time"><button className="ez-play" disabled={!total} onClick={onPlay} aria-label={ez(playing ? 'Pause' : 'Play')}>{playing ? <Pause size={17} fill="currentColor" strokeWidth={0}/> : <Play size={17} fill="currentColor" strokeWidth={0}/>}</button><Clock playhead={playhead} total={total}/></div>
    <div className="ez-doors" role="group" aria-label={ez('Add to your video')}>{DOORS.map(({ tab, label, Icon }) => <button key={tab} className={door === tab ? 'on' : ''} aria-pressed={door === tab} onClick={() => onDoor(door === tab ? null : tab)}><Icon size={17} strokeWidth={LINE}/><span>{ez(label)}</span></button>)}</div>
    <div className="ez-view">
      <button className="ez-icon" onClick={onShape} aria-label={ez('Shape of the video')} title={ez('Shape of the video')}><Shape size={19} strokeWidth={LINE}/></button>
      <button className="ez-icon" onClick={onFullScreen} aria-label={ez('Full screen preview')} title={`${ez('Full screen preview')} (F)`}><Maximize size={17} strokeWidth={LINE}/></button>
    </div>
  </div>;
}

/** The side panel's heading: what is open, and what can be done with all of it. */
export function EasySideHead({ title, onCopy, onRemove, onClose }: { title: string; onCopy?: (() => void) | null; onRemove?: (() => void) | null; onClose: () => void }) {
  return <div className="ez-side-head"><h2>{ez(title)}</h2>
    {onCopy && <button className="ez-icon small" onClick={onCopy} aria-label={ez('Make another')} title={ez('Make another')}><Copy size={16} strokeWidth={LINE}/></button>}
    {onRemove && <button className="ez-icon small" onClick={onRemove} aria-label={ez('Remove')} title={`${ez('Remove')} (⌫)`}><Trash2 size={16} strokeWidth={LINE}/></button>}
    <button className="ez-icon small" onClick={onClose} aria-label={ez('Close')} title={ez('Close')}><X size={18} strokeWidth={LINE}/></button></div>;
}

const REST_MS = 1500;
/** True once the video has played for a moment with the pointer still: the lights go down round the picture. */
export function useLightsDown(playing: boolean): boolean {
  const [down, setDown] = useState(false);
  useEffect(() => {
    if (!playing) { setDown(false); return; }
    let timer = window.setTimeout(() => setDown(true), REST_MS);
    const up = () => { setDown(false); window.clearTimeout(timer); timer = window.setTimeout(() => setDown(true), REST_MS); };
    const events = ['pointermove', 'pointerdown', 'keydown', 'wheel'] as const;
    events.forEach((name) => window.addEventListener(name, up, { passive: true }));
    return () => { window.clearTimeout(timer); events.forEach((name) => window.removeEventListener(name, up)); };
  }, [playing]);
  return down;
}
