/**
 * Make a tall version: a finished wide lyric video, upright, as a new project (backend app/api/tall_routes.py). Opened from
 * the editor (Finish, the shape window) and from a project's ⋯ menu. The host lives in App, so the making goes on with
 * this window closed and in another project; it says so when the video is ready.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, LoaderCircle, RectangleVertical, X } from 'lucide-react';
import { cancelRenderJob, getJobStatus, photoThumbUrl, requestJson, type Project } from '../api/client';
import { t } from '../i18n';
import { canBeTall, pictureOf, worthALook, type TallMade } from '../timeline/tall-version';
import type { Timeline } from '../timeline/model';
import Dialog from './Dialog';
import './tall-version.css';

/** `timeline`: the video as it is in the editor now; without it, as it was last saved. */
export type TallAsk = { id: number; picture: number | null; timeline?: Timeline };
const OPEN = 'kanaa:tall-version';
export function openTallVersion(ask: TallAsk) { window.dispatchEvent(new CustomEvent<TallAsk>(OPEN, { detail: ask })); }

/** The video in the editor, if a tall version can be made of it. */
export const tallAsk = (id: number, timeline: Timeline): TallAsk | null => (canBeTall(timeline) ? { id, picture: pictureOf(timeline), timeline } : null);

/** The row that offers it, in the editor. Nothing when there is nothing to make it from. */
export function TallOffer({ projectId, timeline, onClose }: { projectId: number; timeline: Timeline; onClose?: () => void }) {
  const ask = tallAsk(projectId, timeline);
  return ask && <button type="button" className="tall-offer" onClick={() => { onClose?.(); openTallVersion(ask); }}><RectangleVertical size={19} strokeWidth={1.6}/><span><b>{t('Make a tall version')}</b><small>{t('The whole song, upright, as a new video')}</small></span></button>;
}

type Work = { ask: TallAsk; id: string; progress: number; phase: string; state: 'making' | 'done' | 'failed' | 'stopped'; error?: string; made?: TallMade };
type Status = Partial<TallMade> & { status?: string | null; progress: number; phase?: string | null; error?: string | null };

/** "Making the moving pictures, 3 of 41" is said in the chosen language. */
export function phaseText(phase: string): string {
  const counted = /^(.*), (\d+) of (\d+)$/.exec(phase);
  return counted ? `${t(counted[1])} · ${t('{done} of {total}', { done: counted[2], total: counted[3] })}` : t(phase);
}

export function TallVersionHost({ onOpen }: { onOpen: (project: Project) => void }) {
  const [ask, setAsk] = useState<TallAsk | null>(null);
  const [work, setWork] = useState<Work | null>(null);
  const [starting, setStarting] = useState(false);
  const [problem, setProblem] = useState('');
  const working = useRef(work);
  working.current = work;
  useEffect(() => {
    // One at a time: while one is being made, this shows how it is going.
    const show = (event: Event) => { setProblem(''); setWork((now) => (now?.state === 'making' ? now : null)); setAsk((event as CustomEvent<TallAsk>).detail); };
    window.addEventListener(OPEN, show);
    return () => window.removeEventListener(OPEN, show);
  }, []);
  useEffect(() => {
    if (work?.state !== 'making') return;
    const timer = setTimeout(async () => {
      try {
        const now = await getJobStatus(work.id) as unknown as Status;
        if (working.current?.id !== work.id) return;
        const state = now.status === 'done' ? 'done' : now.status === 'failed' ? 'failed' : now.status === 'cancelled' ? 'stopped' : 'making';
        setWork({ ...work, state, progress: now.progress, phase: now.status === 'queued' ? 'Waiting for another video to finish…' : now.phase ?? '', error: now.error ?? undefined, made: state === 'done' ? now as TallMade : undefined });
      } catch { setWork((current) => (current?.id === work.id ? { ...current } : current)); }  // One missed answer doesn't end the making.
    }, 900);
    return () => clearTimeout(timer);
  }, [work]);
  const close = useCallback(() => { setAsk(null); setWork((now) => (now?.state === 'making' ? now : null)); }, []);
  const make = async () => {
    if (!ask) return;
    setStarting(true); setProblem('');
    try {
      const { job_id } = await requestJson<{ job_id: string }>(`/api/projects/${ask.id}/tall`, { method: 'POST', body: JSON.stringify(ask.timeline ? { timeline: ask.timeline } : {}) });
      setWork({ ask, id: job_id, progress: 0, phase: '', state: 'making' });
    } catch (error) { setProblem((error as Error).message); } finally { setStarting(false); }
  };
  const openIt = async () => {
    if (!work?.made) return;
    try {
      if (await window.kanaaFlush?.() === false) { setProblem('Your latest edit could not be saved. Check the connection and try Back again.'); return; }
      onOpen(await requestJson<Project>(`/api/projects/${work.made.project_id}`));
      setAsk(null); setWork(null);
    } catch (error) { setProblem((error as Error).message); }
  };

  const shown = work?.ask ?? ask;
  if (!ask) {
    if (!work || work.state === 'making' || work.state === 'stopped') return null;
    return <div className="tall-ready" role="status">{work.state === 'done' ? <><CheckCircle2 size={17}/><span>{t('Your tall video is ready')}</span><button onClick={() => { void openIt(); }}>{t('Open it')}</button></>
      : <><span>{t('The tall version could not be made.')}</span><button onClick={() => setAsk(work.ask)}>{t('See why')}</button></>}
      <button className="tall-dismiss" aria-label={t('Dismiss')} onClick={() => setWork(null)}><X size={15}/></button></div>;
  }
  const looks = work?.made ? worthALook(work.made) : [];
  const title = work?.state === 'done' ? 'Your tall video is ready' : work?.state === 'making' ? 'Making the tall version' : 'Make a tall version';
  return <Dialog title={t(title)} onClose={close} className="tall-version">
    <div className={`tall-shapes ${work?.state === 'done' ? 'done' : ''}`} aria-hidden="true">{shown?.picture ? <><img src={photoThumbUrl(shown.picture)} alt=""/><i/><img src={photoThumbUrl(shown.picture)} alt=""/></> : <><b/><i/><b/></>}</div>
    {!work && <>
      <p>{t('The whole song, upright, for Reels, Shorts and phones. It is made as a new video, and this one stays as it is.')}</p>
      <ul>{['People stay in the picture', 'The lyrics are larger, and clear of faces', 'Your colours, timing, credits and changes come along'].map((line) => <li key={line}><Check size={15} strokeWidth={2.2}/>{t(line)}</li>)}</ul>
      <p className="tall-small">{t('Usually a minute or two. Moving pictures made by an older Kanaa are made again, about half a minute each.')}</p>
      {problem && <p role="alert" className="tall-problem">{t(problem)}</p>}
      <button className="primary" disabled={starting} onClick={() => { void make(); }}>{starting && <LoaderCircle className="spin" size={16}/>}{t('Make the tall video')}</button></>}
    {work?.state === 'making' && <>
      <progress max={100} value={work.progress} aria-label={t(title)}/>
      <p role="status">{work.phase ? phaseText(work.phase) : t('Starting…')}</p>
      <p className="tall-small">{t('You can close this and keep working. The new video will be in Projects.')}</p>
      <button className="secondary" onClick={() => { void cancelRenderJob(work.id); }}>{t('Stop')}</button></>}
    {work?.state === 'done' && <>
      <p>{t('It is called {name}.', { name: work.made!.name })}</p>
      {looks.length > 0 && <><p className="tall-small">{t('Worth a look:')}</p><ul>{looks.map((note) => <li key={note.text}><i/>{t(note.text, { count: note.count })}</li>)}</ul></>}
      {problem && <p role="alert" className="tall-problem">{t(problem)}</p>}
      <button className="primary" onClick={() => { void openIt(); }}>{t('Open the tall video')}</button></>}
    {(work?.state === 'failed' || work?.state === 'stopped') && <>
      <p role="alert" className={work.state === 'failed' ? 'tall-problem' : ''}>{work.state === 'failed' ? t(work.error ?? 'That did not work.') : t('Stopped. Nothing was made.')}</p>
      <button className="secondary" onClick={() => { setAsk(work.ask); setWork(null); }}>{t('Try again')}</button></>}
  </Dialog>;
}
