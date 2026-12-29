/**
 * Cinematic depth for a song's lyrics (timeline/lyric-depth.ts): Kanaa looks at the people in every picture in the
 * background, then every line lands as one step. The host stays mounted with the editor, so it goes on with the panel closed.
 */
import { useContext, useEffect, useRef, useSyncExternalStore } from 'react';
import { createPortal } from 'react-dom';
import { LoaderCircle, X } from 'lucide-react';
import { cancelRenderJob, getJobStatus, requestJson } from '../../api/client';
import { t } from '../../i18n';
import { deepLyrics, landDepth, removeDepth, type DepthLine } from '../../timeline/lyric-depth';
import { allLyrics } from '../../timeline/simple-words';
import { SimpleContext } from '../layout';
import { EditorContext, useEditor } from '../state/EditorContext';
import { ez } from './easy-words';
import { Switch } from './parts';

type Making = { progress: number; phase: string } | { behind: number; front: number; left: number } | { problem: string };
type Status = { status?: string; progress: number; phase?: string | null; error?: string | null; lines?: DepthLine[] };
const OPEN = 'kanaa:lyric-depth', OFF = 'kanaa:lyric-depth-off';
let state: Making | null = null;
let work = { stopped: true, job: null as string | null };
const watchers = new Set<() => void>();
const tell = (next: Making | null) => { state = next; watchers.forEach((watcher) => watcher()); };
const newId = () => crypto.randomUUID();

export const makeLyricDepth = () => window.dispatchEvent(new CustomEvent(OPEN));
export const dropLyricDepth = () => window.dispatchEvent(new CustomEvent(OFF));
/** Nothing on the video is changed. */
export function stopLyricDepth() { work.stopped = true; if (work.job) void cancelRenderJob(work.job).catch(() => {}); if (state) tell(null); }
const useMaking = () => useSyncExternalStore((watcher) => { watchers.add(watcher); return () => { watchers.delete(watcher); }; }, () => state);

export function LyricDepthHost() {
  const store = useContext(EditorContext), live = useRef(store), simple = useContext(SimpleContext), making = useMaking();
  live.current = store;
  useEffect(() => {
    const make = async () => {
      const asked = live.current?.timeline, project = live.current?.projectId;
      if (!asked) return;
      stopLyricDepth();
      const mine = work = { stopped: false, job: null as string | null };
      tell({ progress: 0, phase: '' });
      try {
        // Asked about the lines as they were before any depth, so doing it again never builds on the last time.
        const lines = allLyrics(asked).map((line) => line.id), plain = removeDepth(asked, lines, newId);
        const { job_id } = await requestJson<{ job_id: string }>('/api/lyric-depth', { method: 'POST', body: JSON.stringify({ timeline: plain, ids: lines }) });
        mine.job = job_id;
        // Stopped while the job was being asked for: there was no number to cancel by then.
        if (mine.stopped) { void cancelRenderJob(job_id).catch(() => {}); return; }
        for (;;) {
          await new Promise((resolve) => setTimeout(resolve, 600));
          const now = await getJobStatus(job_id) as unknown as Status;
          if (mine.stopped) return;
          if (now.status === 'cancelled') { tell(null); return; }
          if (now.status === 'failed') throw new Error(now.error ?? 'That did not work.');
          if (now.status === 'done') {
            const here = live.current;
            if (!here?.timeline || here.projectId !== project) { tell(null); return; }  // Another video is open: never touch it.
            const { timeline, ...done } = landDepth(here.timeline, asked, now.lines ?? [], newId);
            if (done.behind + done.front) here.change(timeline);
            tell(done);
            return;
          }
          tell({ progress: now.progress, phase: now.status === 'queued' ? 'Waiting for other work to finish…' : now.phase ?? '' });
        }
      } catch (error) { if (!mine.stopped) tell({ problem: (error as Error).message }); }
    };
    const order = () => { void make(); };
    const off = () => { const now = live.current; if (now?.timeline) { tell(null); now.change(removeDepth(now.timeline, deepLyrics(now.timeline).map((line) => line.id), newId)); } };
    window.addEventListener(OPEN, order);
    window.addEventListener(OFF, off);
    return () => { window.removeEventListener(OPEN, order); window.removeEventListener(OFF, off); stopLyricDepth(); };
  }, []);
  // The easy editor shows this beside the switch; All tools has no panel of its own for it.
  const place = document.querySelector('.ed');
  if (simple || !making || !place) return null;
  return createPortal(<button className="ed-living-chip" title={t('progress' in making ? 'Stop' : 'Close')} onClick={() => ('progress' in making ? stopLyricDepth() : tell(null))}>
    {'progress' in making ? <><LoaderCircle className="spin" size={13}/> {t('Cinematic depth for the lyrics')} {making.progress}%</> : <span role="status">{said(making)}</span>} <X size={13}/></button>, place);
}

function said(making: Exclude<Making, { progress: number; phase: string }>): string {
  if ('problem' in making) return t(making.problem);
  return `${making.behind ? ez('{behind} come from behind someone, {front} from in front.', { behind: making.behind, front: making.front })
    : ez('Nobody in these pictures has room beside them, so every lyric comes from in front.')}${making.left ? ` ${ez('{count} changed meanwhile and stayed as they were.', { count: making.left })}` : ''}`;
}

/** On, off, and how far along: for every lyric of the song. */
export function LyricDepthSwitch({ onOff }: { onOff: () => void }) {
  const { timeline } = useEditor();
  const making = useMaking(), deep = deepLyrics(timeline).length, all = allLyrics(timeline).length;
  const busy = making && 'progress' in making;
  return <div className="ez-depth">
    <Switch label="Cinematic depth" note="The lyrics take turns: one from behind the person, one from in front" on={Boolean(busy) || deep > 0}
      onChange={(on) => { if (on) makeLyricDepth(); else if (busy) stopLyricDepth(); else { tell(null); onOff(); } }}/>
    {busy && <><p className="ez-making"><LoaderCircle className="spin" size={14}/>{t(making.phase || 'Starting…')} {making.progress}%</p><progress max={100} value={making.progress}/></>}
    {making && 'behind' in making && deep > 0 && <p className="ez-note" role="status">{said(making)}</p>}
    {making && 'problem' in making && <p className="ez-note" role="alert">{t(making.problem)}</p>}
    {!busy && deep > 0 && <button className="ez-row" onClick={makeLyricDepth}>{ez(deep < all ? 'Do it for every lyric' : 'Place them again')}</button>}
  </div>;
}
