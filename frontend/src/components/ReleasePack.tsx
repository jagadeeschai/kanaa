/**
 * Release pack: everything a finished lyric video is posted with, made in one go into one folder in Downloads (backend
 * app/api/release_routes.py). Opened from Finish, the command palette and a project's ⋯ menu. The host lives in App, so
 * the making goes on with this window closed.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Check, CheckCircle2, LoaderCircle, Package, X } from 'lucide-react';
import { cancelRenderJob, getAISettings, getJobStatus, photoThumbUrl, requestJson, type AISettings, type Project } from '../api/client';
import { t } from '../i18n';
import { canBeTall, pictureOf } from '../timeline/tall-version';
import { postSummary, postWords, shortStretches, songName, type Piece, type ReleaseMade } from '../timeline/release';
import type { Timeline } from '../timeline/model';
import Dialog from './Dialog';
import { phaseText } from './TallVersion';
import './release-pack.css';

/** `timeline`: the video as it is in the editor now; without it, as it was last saved. */
export type ReleaseAsk = { id: number; name: string; timeline?: Timeline };
const OPEN = 'kanaa:release-pack', AI_KEY = 'kanaa-release-ai';
export function openReleasePack(ask: ReleaseAsk) { window.dispatchEvent(new CustomEvent<ReleaseAsk>(OPEN, { detail: ask })); }

export function ReleaseOffer({ projectId, name, timeline, onClose }: { projectId: number; name: string; timeline: Timeline; onClose?: () => void }) {
  return canBeTall(timeline) ? <button type="button" className="tall-offer" onClick={() => { onClose?.(); openReleasePack({ id: projectId, name, timeline }); }}><Package size={19} strokeWidth={1.6}/><span><b>{t('Make a release pack')}</b><small>{t('Wide, tall, Shorts, thumbnails and words to post')}</small></span></button> : null;
}

type Work = { ask: ReleaseAsk; id: string; progress: number; phase: string; state: 'making' | 'done' | 'failed' | 'stopped'; error?: string; made?: Partial<ReleaseMade> };
type Status = Partial<ReleaseMade> & { status?: string | null; progress: number; phase?: string | null; error?: string | null };
const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;
const PROBLEM: Record<string, string> = { wide: 'The wide video could not be made.', tall: 'The tall video could not be made.', shorts: 'The Shorts could not be made.', thumbnails: 'The thumbnails could not be made.', words: 'The words could not be written.', ai: 'The AI could not write the words, so they come from your project.' };

export function ReleasePackHost({ onOpen }: { onOpen: (project: Project) => void }) {
  const [ask, setAsk] = useState<ReleaseAsk | null>(null);
  const [work, setWork] = useState<Work | null>(null);
  const [song, setSong] = useState('');
  const [off, setOff] = useState<Set<Piece>>(new Set());
  const [settings, setSettings] = useState<AISettings | null>(null);
  const [ai, setAI] = useState(false);
  const [starting, setStarting] = useState(false);
  const [problem, setProblem] = useState('');
  const working = useRef(work);
  working.current = work;
  useEffect(() => {
    const show = (event: Event) => {
      const next = (event as CustomEvent<ReleaseAsk>).detail;
      setProblem(''); setWork((now) => (now?.state === 'making' ? now : null)); setAsk(next); setOff(new Set());
      setSong(next.timeline ? songName(next.name, next.timeline) : '');
      if (!next.timeline) requestJson<Project>(`/api/projects/${next.id}`).then((project) => {
        const timeline = project.recipe as unknown as Timeline;
        setAsk((now) => (now === next ? { ...next, timeline } : now)); setSong(songName(next.name, timeline));
      }).catch((error: Error) => setProblem(error.message));
      getAISettings().then((found) => { setSettings(found); const kept = localStorage.getItem(AI_KEY); setAI(found.text_configured && (kept ? kept === 'on' : found.local)); }).catch(() => setSettings(null));
    };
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
        setWork({ ...work, state, progress: now.progress, phase: now.status === 'queued' ? 'Waiting for another video to finish…' : now.phase ?? '', error: now.error ?? undefined, made: now });
      } catch { setWork((current) => (current?.id === work.id ? { ...current } : current)); }  // One missed answer doesn't end the making.
    }, 900);
    return () => clearTimeout(timer);
  }, [work]);
  const close = useCallback(() => { setAsk(null); setWork((now) => (now?.state === 'making' ? now : null)); }, []);
  const timeline = ask?.timeline;
  const shorts = useMemo(() => (timeline ? shortStretches(timeline) : []), [timeline]);
  const rows: { id: Piece; label: string; about: string }[] = [
    { id: 'wide', label: 'Wide video', about: t('For YouTube and TV') },
    { id: 'tall', label: 'Tall video', about: t('The whole song, upright') },
    ...(shorts.length ? [{ id: 'shorts' as const, label: shorts.length === 1 ? '1 Short' : '{count} Shorts', about: shorts.map((each) => `${each.chorus ? `${t('Chorus')} ` : ''}${clock(each.range[0])}–${clock(each.range[1])}`).join(' · ') }] : []),
    { id: 'thumbnails', label: 'Thumbnails', about: t('Three to choose from, with the song’s name') },
    { id: 'words', label: 'Words to post', about: t('Title, description and hashtags in Tamil and English, and caption files') },
  ];
  const chosen = rows.map((row) => row.id).filter((id) => !off.has(id));
  const make = async () => {
    if (!ask || !timeline) return;
    setStarting(true); setProblem('');
    try {
      const { job_id } = await requestJson<{ job_id: string }>(`/api/projects/${ask.id}/release`, { method: 'POST', body: JSON.stringify({
        title: song.trim(), timeline, pieces: chosen, shorts: shorts.map((each) => each.range), words: postWords(song.trim(), timeline), summary: ai && !off.has('words') ? postSummary(song.trim(), timeline) : null }) });
      setWork({ ask, id: job_id, progress: 0, phase: '', state: 'making' });
    } catch (error) { setProblem((error as Error).message); } finally { setStarting(false); }
  };
  const show = async () => { if (work) try { await requestJson(`/api/releases/${work.id}/show`, { method: 'POST' }); } catch (error) { setProblem((error as Error).message); } };
  const openTall = async () => {
    if (!work?.made?.tall_project_id) return;
    try {
      if (await window.kanaaFlush?.() === false) { setProblem('Your latest edit could not be saved. Check the connection and try Back again.'); return; }
      onOpen(await requestJson<Project>(`/api/projects/${work.made.tall_project_id}`));
      setAsk(null); setWork(null);
    } catch (error) { setProblem((error as Error).message); }
  };

  if (!ask) {
    if (!work || work.state === 'making' || work.state === 'stopped') return null;
    return <div className="tall-ready release-ready" role="status">{work.state === 'done' ? <><CheckCircle2 size={17}/><span>{t('Your release pack is ready')}</span></> : <span>{t('The release pack could not be made.')}</span>}
      <button onClick={() => setAsk(work.ask)}>{t(work.state === 'done' ? 'See it' : 'See why')}</button>
      <button className="tall-dismiss" aria-label={t('Dismiss')} onClick={() => setWork(null)}><X size={15}/></button></div>;
  }
  const made = work?.made, files = made?.files ?? [], shownTimeline = work?.ask.timeline ?? timeline, picture = shownTimeline ? pictureOf(shownTimeline) : null;
  const title = work?.state === 'done' ? 'Your release pack is ready' : work?.state === 'making' ? 'Making the release pack' : 'Make a release pack';
  const problems = (made?.problems ?? []).map((each) => <p key={each.piece} className="tall-problem">{t(PROBLEM[each.piece])} <small>{t(each.why)}</small></p>);
  return <Dialog title={t(title)} onClose={close} className="tall-version release-pack">
    {picture && <div className="release-shapes" aria-hidden="true">{['wide', 'tall', 'short', 'short', 'short'].map((shape, n) => <img key={n} className={shape} src={photoThumbUrl(picture)} alt=""/>)}</div>}
    {!work && <>
      <p>{t('Everything to post this song with, in one folder in Downloads.')}</p>
      <label className="release-name"><span>{t('Name of the song')}</span><input value={song} maxLength={100} onChange={(event) => setSong(event.target.value)}/></label>
      <div className="release-pieces">{rows.map((row) => <label key={row.id}><input type="checkbox" checked={!off.has(row.id)} onChange={() => setOff((now) => { const next = new Set(now); if (!next.delete(row.id)) next.add(row.id); return next; })}/><span><b>{t(row.label, { count: shorts.length })}</b><small>{row.about}</small></span></label>)}
        {settings?.text_configured && !off.has('words') && <label className="release-ai"><input type="checkbox" checked={ai} onChange={(event) => { setAI(event.target.checked); localStorage.setItem(AI_KEY, event.target.checked ? 'on' : 'off'); }}/><span><b>{t('Let AI write the words')}</b><small>{settings.local ? t('On this Mac, with {model}.', { model: settings.text_model }) : t('The lyrics and credits are sent to {model}. No pictures or music.', { model: settings.text_model })}</small></span></label>}</div>
      <p className="tall-small">{t('Your video stays as it is. The videos usually take a few minutes each.')}</p>
      {problem && <p role="alert" className="tall-problem">{t(problem)}</p>}
      <button className="primary" disabled={starting || !timeline || !song.trim() || !chosen.length} onClick={() => { void make(); }}>{starting && <LoaderCircle className="spin" size={16}/>}{t('Make the pack')}</button></>}
    {work?.state === 'making' && <>
      <progress max={100} value={work.progress} aria-label={t(title)}/>
      <p role="status">{work.phase ? phaseText(work.phase) : t('Starting…')}</p>
      <p className="tall-small">{t('You can close this and keep working. Each piece is put in the folder as soon as it is finished.')}</p>
      <button className="secondary" onClick={() => { void cancelRenderJob(work.id); }}>{t('Stop')}</button></>}
    {work?.state === 'done' && <>
      <p>{t('In Downloads, in the folder “{name}”.', { name: made!.folder_name! })}</p>
      <ul>{files.map((file) => <li key={file}><Check size={15} strokeWidth={2.2}/>{file}</li>)}</ul>
      {problems}{problem && <p role="alert" className="tall-problem">{t(problem)}</p>}
      <button className="primary" onClick={() => { void show(); }}>{t('Show in Finder')}</button>
      {made?.tall_project_id && <button className="secondary" onClick={() => { void openTall(); }}>{t('Open the tall video')}</button>}</>}
    {(work?.state === 'failed' || work?.state === 'stopped') && <>
      <p role="alert" className={work.state === 'failed' ? 'tall-problem' : ''}>{work.state === 'failed' ? t(work.error ?? 'That did not work.') : t(files.length ? 'Stopped. What was finished is in the folder.' : 'Stopped. Nothing was made.')}</p>
      {problem && <p role="alert" className="tall-problem">{t(problem)}</p>}
      {files.length > 0 && <button className="primary" onClick={() => { void show(); }}>{t('Show in Finder')}</button>}
      <button className="secondary" onClick={() => { setAsk(work.ask); setWork(null); }}>{t('Try again')}</button></>}
  </Dialog>;
}
