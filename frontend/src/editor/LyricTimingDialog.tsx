/**
 * Fix my lyric timing (timeline/lyric-timing.ts): Kanaa listens to the song, then shows which lines it would move and by
 * how much. Each can be heard as it is and moved before anything changes. The host stays mounted, so the listening goes
 * on with the window closed; the moves land as one step.
 */
import { useContext, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AudioLines, LoaderCircle, Play, Square } from 'lucide-react';
import { cancelRenderJob, getJobStatus, requestJson, songUrl } from '../api/client';
import { phaseText } from '../components/TallVersion';
import { t } from '../i18n';
import { askFor, moveLines, readTiming, type Finding, type Timing } from '../timeline/lyric-timing';
import { timecode, type Sound } from '../timeline/model';
import { newId } from './editor-constants';
import { EditorContext } from './state/EditorContext';
import { useEscape } from './useEscape';
import './lyric-timing.css';

const OPEN = 'kanaa:lyric-timing';
export function openLyricTiming() { window.dispatchEvent(new CustomEvent(OPEN)); }

type Result = { findings: Finding[]; followed: boolean; shift: number; voice: boolean; song: Sound };
type Status = { status?: string; progress: number; phase?: string | null; error?: string | null; timing?: Timing };
const LEAD = 1.5, AFTER = 2.5;  // Seconds of the song heard before a line shows, and once it has.

export function LyricTimingHost() {
  const store = useContext(EditorContext);
  const live = useRef(store);
  live.current = store;
  const [open, setOpen] = useState(false);
  const [listening, setListening] = useState<{ progress: number; phase: string } | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [note, setNote] = useState<{ text: string; bad?: boolean } | null>(null);
  const work = useRef({ stopped: false, job: null as string | null });
  useEffect(() => {
    const show = () => { setOpen(true); setNote(null); };
    window.addEventListener(OPEN, show);
    return () => { window.removeEventListener(OPEN, show); work.current.stopped = true; if (work.current.job) void cancelRenderJob(work.current.job).catch(() => {}); };
  }, []);
  const stop = () => { work.current.stopped = true; if (work.current.job) void cancelRenderJob(work.current.job).catch(() => {}); };

  const listen = async () => {
    const asked = live.current?.timeline ? askFor(live.current.timeline) : null, project = live.current?.projectId;
    if (!asked) return;
    const mine = { stopped: false, job: null as string | null };
    work.current = mine;
    setNote(null); setResult(null); setListening({ progress: 0, phase: '' });
    try {
      const { job_id } = await requestJson<{ job_id: string }>('/api/lyric-timing', { method: 'POST', body: JSON.stringify({ asset_id: asked.asset_id, language: asked.language, lines: asked.lines.map(({ text, start, end }) => ({ text, start, end })) }) });
      mine.job = job_id;
      if (mine.stopped) await cancelRenderJob(job_id).catch(() => {});
      for (;;) {
        await new Promise((resolve) => setTimeout(resolve, 600));
        const now = await getJobStatus(job_id) as unknown as Status;
        if (now.status === 'cancelled' || mine.stopped) { setNote({ text: t('Stopped. Nothing was changed.') }); break; }
        if (now.status === 'failed') throw new Error(now.error ?? 'That did not work.');
        if (now.status === 'done') {
          if (live.current?.projectId === project) { setResult({ ...readTiming(asked, now.timing!), shift: now.timing!.shift / asked.song.speed, voice: now.timing!.voice, song: asked.song }); setOpen(true); }
          break;
        }
        setListening({ progress: now.progress, phase: now.status === 'queued' ? 'Waiting for other work to finish…' : now.phase ?? '' });
      }
    } catch (problem) { if (!mine.stopped) setNote({ text: t((problem as Error).message), bad: true }); setOpen(true); }
    mine.job = null;
    setListening(null);
  };
  const move = (chosen: Finding[]) => {
    const now = live.current;
    if (!now?.timeline) return;
    const done = moveLines(now.timeline, chosen, newId);
    if (done.moved) now.change(done.timeline);
    const left = chosen.length - done.moved;
    setResult(null);
    setNote({ text: [t(done.moved === 1 ? '1 line moved. ⌘Z undoes it.' : '{count} lines moved. ⌘Z undoes them all.', { count: done.moved }), left ? t('{count} stayed, as they would have landed on another line or were changed meanwhile.', { count: left }) : ''].filter(Boolean).join(' ') });
  };

  if (!store?.timeline) return null;
  const place = document.querySelector('.ed') ?? document.body;
  return <>
    {open && createPortal(<LyricTimingDialog listening={listening} result={result} note={note} onListen={() => { void listen(); }} onStop={stop} onMove={move} onClose={() => { setOpen(false); if (!listening) setResult(null); }}/>, place)}
    {!open && listening && createPortal(<button className="ed-living-chip" onClick={() => setOpen(true)}><LoaderCircle className="spin" size={13}/> {t('Listening to the lyrics')} {listening.progress}%</button>, place)}
  </>;
}

const by = (seconds: number) => (Math.abs(seconds) >= 10 ? Math.abs(seconds).toFixed(0) : Math.abs(seconds).toFixed(1));

/** Plays a moment of the song and shows the words when they would come: as the video has them, or moved. */
function useHearing(song: Sound | null) {
  const [playing, setPlaying] = useState<{ id: string; moved: boolean; shown: boolean } | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null), frame = useRef(0);
  const stop = () => { cancelAnimationFrame(frame.current); audio.current?.pause(); audio.current = null; setPlaying(null); };
  useEffect(() => stop, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const hear = (line: Finding, moved: boolean) => {
    const again = playing?.id === line.id && playing.moved === moved;
    stop();
    if (again || !song?.asset_id) return;
    const at = (seconds: number) => song.in + (seconds - song.start) * song.speed;
    const shows = at(moved ? line.at : line.was), sung = at(line.at);
    const from = Math.max(0, Math.min(shows, sung) - LEAD * song.speed), until = Math.max(shows, sung) + AFTER * song.speed;
    const player = new Audio(songUrl(song.asset_id));
    audio.current = player; player.playbackRate = song.speed; player.currentTime = from;
    setPlaying({ id: line.id, moved, shown: false });
    const watch = () => {
      if (audio.current !== player) return;
      if (player.currentTime >= until || player.ended) { stop(); return; }
      if (player.currentTime >= shows && !player.paused) setPlaying((now) => (now && !now.shown ? { ...now, shown: true } : now));
      frame.current = requestAnimationFrame(watch);
    };
    player.play().then(watch).catch(stop);
  };
  return { playing, hear, stop };
}

function LyricTimingDialog({ listening, result, note, onListen, onStop, onMove, onClose }: { listening: { progress: number; phase: string } | null; result: Result | null; note: { text: string; bad?: boolean } | null; onListen: () => void; onStop: () => void; onMove: (chosen: Finding[]) => void; onClose: () => void }) {
  const store = useContext(EditorContext)!;
  const can = askFor(store.timeline!) !== null;
  const [ready, setReady] = useState<{ model: boolean; voice: boolean } | null>(null);
  const [turned, setTurned] = useState<Set<string>>(new Set());  // Ticks the person changed: moves start ticked, doubtful lines don't.
  const { playing, hear, stop } = useHearing(result?.song ?? null);
  useEscape(true, onClose);
  useEffect(() => { requestJson<{ model: boolean; voice: boolean }>('/api/lyric-timing').then(setReady).catch(() => {}); }, []);
  useEffect(() => { setTurned(new Set()); store.pause(); }, [result]);  // eslint-disable-line react-hooks/exhaustive-deps
  const of = (kind: Finding['kind']) => (result?.findings ?? []).filter((line) => line.kind === kind);
  const moves = of('move'), doubts = of('ask'), ticked = (line: Finding) => (line.kind === 'move') !== turned.has(line.id);
  const chosen = [...moves, ...doubts].filter(ticked);
  const row = (line: Finding) => {
    const mine = playing?.id === line.id ? playing : null, late = line.at < line.was;
    return <li key={line.id} className={ticked(line) ? '' : 'off'}>
      <input type="checkbox" checked={ticked(line)} aria-label={line.text} onChange={() => setTurned((now) => { const next = new Set(now); if (!next.delete(line.id)) next.add(line.id); return next; })}/>
      <div><b data-keep-language className={mine ? (mine.shown ? 'sung' : 'waiting') : ''}>{line.text}</b><small>{timecode(line.was).replace(/\.\d+$/, '')} · {t(late ? '{seconds} s earlier' : '{seconds} s later', { seconds: by(line.at - line.was) })}</small></div>
      <span>{([[false, 'Now'], [true, 'Moved']] as const).map(([moved, label]) => { const on = mine?.moved === moved; return <button key={label} className={on ? 'on' : ''} aria-pressed={on} aria-label={`${t(moved ? 'Hear it moved' : 'Hear it as it is')}: ${line.text}`} onClick={() => hear(line, moved)}>{on ? <Square size={10} fill="currentColor"/> : <Play size={10} fill="currentColor"/>}{t(label)}</button>; })}</span></li>;
  };
  const right = of('right').length, left = of('leave').length;
  return <div className="ed-modal ed-ai-edit-modal" role="dialog" aria-modal="true" aria-label={t('Fix my lyric timing')} onClick={onClose}>
    <div className="ed-card small ed-lyric-timing" onClick={(event) => event.stopPropagation()}>
      <h2><AudioLines size={16}/> {t('Fix my lyric timing')}</h2>
      {note && <p className={note.bad ? 'ed-bad' : 'ed-tip'} role={note.bad ? 'alert' : 'status'}><b>{note.text}</b></p>}
      {listening ? <div role="status"><progress max={100} value={listening.progress} aria-label={t('Listening to the lyrics')}/>
        <p className="ed-tip">{listening.phase ? phaseText(listening.phase) : t('Starting…')} · {t('You can close this and keep editing. Keep the project open.')}</p></div>
        : result ? <>
          {!result.followed ? <p className="ed-tip"><b>{t('Kanaa could not follow this song well enough, so it suggests nothing.')}</b> {t('If all the lyrics are many seconds out, first move them to about the right place, then try again.')}</p>
            : !moves.length && !doubts.length ? <p className="ed-tip"><b>{t('Your lyrics are already on time.')}</b></p> : <>
              {result.shift !== 0 && <p className="ed-tip"><b>{t(result.shift < 0 ? 'All the lyrics are about {seconds} s late.' : 'All the lyrics are about {seconds} s early.', { seconds: by(result.shift) })}</b></p>}
              <p className="ed-tip">{t('{count} lines are already on time.', { count: right })}{left > 0 && ` ${t('{count} were not clear enough to judge, and stay as they are.', { count: left })}`}</p>
              <div className="ed-lyric-lists">{moves.length > 0 && <><h3>{t('These will move')} <small>{moves.length}</small></h3><ul>{moves.map(row)}</ul></>}
              {doubts.length > 0 && <><h3>{t('Not sure: please listen')} <small>{doubts.length}</small></h3><ul>{doubts.map(row)}</ul></>}</div></>}
          {!result.voice && <p className="ed-tip">{t('Voice separation is not on this Mac, so Kanaa listened to the whole song. That is less exact.')}</p>}
        </> : !can ? <p className="ed-tip">{t('This needs a video with a song and its lyrics.')}</p>
          : !note?.text || note.bad ? <><p className="ed-tip">{t('Kanaa listens to the singer and finds when each line is really sung. You see every change, and can hear it, before anything moves.')}</p>
            <p className="ed-tip">{t('About a minute or two, all on this Mac. Your words, their look, your pictures and your song stay as they are.')}</p>
            {ready && !ready.model && <p className="ed-tip"><b>{t('The first time, a speech model of about 480 MB is downloaded.')}</b></p>}</> : null}
      <div className="ed-ai-edit-actions"><button className="ed-button" onClick={onClose}>{t('Close')}</button>
        {listening ? <button className="ed-button" onClick={onStop}>{t('Stop')}</button>
          : result ? (moves.length > 0 || doubts.length > 0) && <button className="ed-button primary" disabled={!chosen.length} onClick={() => { stop(); onMove(chosen); }}>{t(chosen.length === 1 ? 'Move 1 line' : 'Move {count} lines', { count: chosen.length })}</button>
            : can && <button className="ed-button primary" onClick={onListen}><AudioLines size={14}/>{t(note && !note.bad ? 'Listen again' : ready && !ready.model ? 'Download and listen' : 'Listen')}</button>}</div>
    </div>
  </div>;
}
