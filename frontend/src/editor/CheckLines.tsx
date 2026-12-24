/**
 * The lines whose time Kanaa was not sure of (timeline/check-lines.ts), one at a time: the song plays from a little
 * before, and the person presses when the line begins, or says it is right. Each is its own step to undo.
 */
import { useContext, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, Hand, ListChecks, Play, RotateCcw, X } from 'lucide-react';
import { photoThumbUrl, songUrl } from '../api/client';
import { t } from '../i18n';
import { hearingOf, linesToCheck, settleLine, tapped } from '../timeline/check-lines';
import { clipLength, mainLayer } from '../timeline/model';
import { newId } from './editor-constants';
import { EditorContext } from './state/EditorContext';
import { useEscape } from './useEscape';
import './check-lines.css';

const OPEN = 'kanaa:check-lines';
export function openCheckLines() { window.dispatchEvent(new CustomEvent(OPEN)); }
export const toCheck = (count: number) => t(count === 1 ? '1 lyric to check' : '{count} lyrics to check', { count });

export function CheckLinesHost() {
  const store = useContext(EditorContext);
  const [open, setOpen] = useState(false);
  const [quiet, setQuiet] = useState<number | null>(null);  // The project whose reminder was put away, until it is opened again.
  const timeline = store?.timeline, project = store?.projectId ?? null;
  const count = useMemo(() => (timeline ? linesToCheck(timeline).length : 0), [timeline]);
  useEffect(() => { const show = () => setOpen(true); window.addEventListener(OPEN, show); return () => window.removeEventListener(OPEN, show); }, []);
  useEffect(() => { setOpen(false); }, [project]);
  if (!timeline) return null;
  const place = document.querySelector('.ed') ?? document.body;
  if (open) return createPortal(<CheckLines onClose={() => setOpen(false)}/>, place);
  if (!count || quiet === project) return null;
  return createPortal(<div className="ed-living-chip ed-check-chip" role="status"><button onClick={() => setOpen(true)}><ListChecks size={14}/>{toCheck(count)}</button><button aria-label={t('Not now')} title={t('Not now')} onClick={() => setQuiet(project)}><X size={13}/></button></div>, place);
}

function CheckLines({ onClose }: { onClose: () => void }) {
  const { timeline, change, pause } = useContext(EditorContext)!;
  const waiting = linesToCheck(timeline!);
  const [total] = useState(waiting.length);
  const line = waiting[0] ?? null, at = total - waiting.length + 1;
  const [tap, setTap] = useState<number | null>(null);  // Where the person heard it begin, in the video's seconds.
  const [playing, setPlaying] = useState<{ part: number; shown: boolean } | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null), frame = useRef(0), last = useRef(0);
  const hearing = line ? hearingOf(timeline!, line.id) : null;
  const now = useRef({ hearing, starts: 0 });
  now.current = { hearing, starts: line ? (tap === null ? line.start : tapped(timeline!, line.id, tap)[0].at) : 0 };
  const stop = () => { cancelAnimationFrame(frame.current); audio.current?.pause(); audio.current = null; setPlaying(null); };
  const play = (back = 0) => {
    const was = audio.current;
    stop();
    const heard = now.current.hearing;
    if (!heard?.song.asset_id) return;
    const { song } = heard, from = Math.max(heard.earliest, back && was ? song.start + (was.currentTime - song.in) / song.speed - back : tap === null ? heard.from : now.current.starts - 3);
    const player = new Audio(songUrl(song.asset_id!));
    audio.current = player; player.playbackRate = song.speed; player.currentTime = song.in + (from - song.start) * song.speed;
    setPlaying({ part: 0, shown: false });
    const watch = () => {
      if (audio.current !== player) return;
      const here = song.start + (player.currentTime - song.in) / song.speed, until = tap === null && now.current.starts === heard.line.start ? heard.until : now.current.starts + 2.5;
      if (here >= until || player.ended) { stop(); return; }
      setPlaying({ part: Math.max(0, Math.min(1, (here - from) / (until - from))), shown: here >= now.current.starts });
      frame.current = requestAnimationFrame(watch);
    };
    player.play().then(watch).catch(() => { if (audio.current === player) stop(); });  // A play cut short by the next one must not stop that.
  };
  const press = () => {
    const player = audio.current, song = now.current.hearing?.song;
    if (!player || !song) { play(); return; }
    if (performance.now() - last.current < 250) return;  // One press can arrive as a touch and as a click.
    last.current = performance.now();
    setTap(song.start + (player.currentTime - song.in) / song.speed);
  };
  const keep = () => { if (!line) return; stop(); change(settleLine(timeline!, line.id, tap, newId)); setTap(null); };
  useEscape(true, onClose);
  useEffect(() => { pause(); return stop; }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (line) play(); }, [line?.id]);  // eslint-disable-line react-hooks/exhaustive-deps
  const keys = useRef({ press, keep });
  keys.current = { press, keep };
  useEffect(() => {
    // Ahead of the editor's own keys, and of the button that has the focus.
    const key = (event: KeyboardEvent) => {
      if (event.key !== ' ' && event.key !== 'Enter') return;
      if (event.key === 'Enter' && (event.target as HTMLElement | null)?.closest?.('button')) return;
      event.preventDefault(); event.stopImmediatePropagation();
      if (event.repeat) return;
      if (event.key === ' ') keys.current.press(); else keys.current.keep();
    };
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  }, []);
  const picture = useMemo(() => { const clip = line && mainLayer(timeline!).items.find((item) => line.start >= item.start - 1e-6 && line.start < item.start + clipLength(item)); return clip ? photoThumbUrl(clip.media_id) : null; }, [timeline, line]);
  const words = (text: string) => text.replace(/\s+/g, ' ').trim();

  return <div className="ed-modal" role="dialog" aria-modal="true" aria-label={t('Check the lyrics')} onClick={onClose}>
    <div className="ed-card small ed-check-lines" onClick={(event) => event.stopPropagation()}>
      <header><h2>{t('Check the lyrics')}</h2>{line && <small>{t('{n} of {total}', { n: at, total })}</small>}<button className="ed-icon" aria-label={t('Close')} onClick={onClose}><X size={16}/></button></header>
      {line && hearing ? <>
        <div className="ed-check-stage" style={{ backgroundImage: picture ? `url("${picture}")` : undefined }}>
          {hearing.before && <p data-keep-language lang="ta">{words(hearing.before.text)}</p>}
          <b data-keep-language lang="ta" className={playing?.shown || !playing ? 'sung' : ''}>{words(line.text)}</b>
          {hearing.after && <p data-keep-language lang="ta">{words(hearing.after.text)}</p>}
          <i style={{ width: `${(playing?.part ?? 0) * 100}%` }}/>
        </div>
        <p className="ed-tip" role="status">{t(tap === null ? 'Listen. If this line lights up at the right moment, it is right. If not, press when you hear it begin.' : 'Moved to where you pressed. Hear it again to be sure.')}</p>
        <button className="ed-check-tap" onPointerDown={(event) => { if (event.button === 0) press(); }} onClick={(event) => { if (event.detail === 0) press(); }}>{playing ? <Hand size={18}/> : <Play size={17} fill="currentColor"/>}{t(playing ? 'Press when it begins' : 'Hear it again')}<kbd>{t('Space')}</kbd></button>
        <div className="ed-check-nav">{playing && <button className="ed-button" onClick={() => play(5)}><RotateCcw size={14}/>{t('Back 5 seconds')}</button>}
          <button className="ed-button primary" onClick={keep}><Check size={15}/>{t(tap === null ? 'It is right' : 'Keep it here')}</button></div>
      </> : <><p className="ed-check-done"><Check size={18}/>{t('All the lyrics are checked.')}</p><div className="ed-check-nav"><button className="ed-button primary" onClick={onClose}>{t('Done')}</button></div></>}
    </div>
  </div>;
}
