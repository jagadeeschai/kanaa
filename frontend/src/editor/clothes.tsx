/**
 * Clothes in another colour: tap the clothes in a photo, choose a colour, and let Kanaa find the same clothes in the
 * video's other photos (dye_service.py). Everything is shown before anything changes. The host stays mounted, so living
 * pictures are made again with the window closed, and it all lands as one step (timeline/clothes.ts).
 */
import { useContext, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, Check, LoaderCircle, Minus, Plus, Shirt, X } from 'lucide-react';
import { cancelRenderJob, getPhoto, photoImageUrl, photoThumbUrl, requestJson, waitForJob } from '../api/client';
import Dialog from '../components/Dialog';
import { t } from '../i18n';
import { DYES, MOST_PARTS, newPart, otherPictures, readyParts, recolour, tappedOn, toRemake, type DyePart, type HowMuch } from '../timeline/clothes';
import { livingSource } from '../timeline/living';
import { findClip, type Clip, type SourceFacts } from '../timeline/model';
import type { Photo } from '../types/photo';
import { EditorContext } from './state/EditorContext';
import './clothes.css';

const OPEN = 'kanaa:clothes', SETTLED = 220;
export const openClothes = (clip: string) => window.dispatchEvent(new CustomEvent<string>(OPEN, { detail: clip }));
const madeUrl = (token: string) => `/api/clothes/${token}`;
type Made = { token: string; found: Record<string, string>; missed: number[] };
const factsFrom = (item?: Photo): SourceFacts | undefined => item && { media_id: item.id, media_type: item.media_type === 'video' ? 'video' : 'image', duration: item.duration, width: item.width, height: item.height };
const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;

export function ClothesHost() {
  const store = useContext(EditorContext), live = useRef(store);
  live.current = store;
  const [open, setOpen] = useState<string | null>(null);
  const [part, setPart] = useState<{ done: number; total: number; part: number } | null>(null);
  const [said, setSaid] = useState<{ text: string; problem?: boolean } | null>(null);
  const work = useRef<{ stopped: boolean; job: string | null }>({ stopped: true, job: null });
  const stop = () => { work.current.stopped = true; if (work.current.job) void cancelRenderJob(work.current.job).catch(() => {}); setPart(null); };
  useEffect(() => {
    const show = (event: Event) => { setSaid(null); setOpen((event as CustomEvent<string>).detail); };
    window.addEventListener(OPEN, show);
    return () => { window.removeEventListener(OPEN, show); work.current.stopped = true; if (work.current.job) void cancelRenderJob(work.current.job).catch(() => {}); };
  }, []);
  useEffect(() => { if (!said || said.problem) return; const timer = window.setTimeout(() => setSaid(null), 6000); return () => window.clearTimeout(timer); }, [said]);

  const land = async (tokens: Record<number, string>) => {
    stop();
    const mine: typeof work.current = { stopped: false, job: null }, project = live.current!.projectId, asked = live.current!.timeline!;
    work.current = mine;
    const { made } = await requestJson<{ made: Record<string, Photo> }>('/api/clothes/keep', { method: 'POST', body: JSON.stringify({ pictures: tokens }) });
    setOpen(null);
    const pictures = new Map(Object.entries(made).map(([was, now]) => [Number(was), now.id])), videos = new Map<number, number>(), fresh: Photo[] = Object.values(made);
    const jobs = toRemake(asked, pictures, (id) => factsFrom(live.current?.mediaById?.get(id)));
    let problem: string | null = null;
    for (const [done, job] of jobs.entries()) {
      if (mine.stopped) return;
      setPart({ done, total: jobs.length, part: 0 });
      try {
        const started = await requestJson<{ output_photo_id?: number; job_id?: string }>(`/api/photos/${job.picture}/living`, { method: 'POST', body: JSON.stringify({ seconds: job.seconds, fps: asked.format.fps, ...job.choice }) });
        mine.job = started.job_id ?? null;
        if (mine.stopped) { if (mine.job) void cancelRenderJob(mine.job).catch(() => {}); return; }
        const id = started.output_photo_id ?? (await waitForJob<{ output_photo_id: number }>(started.job_id!, (now) => { if (!mine.stopped) setPart({ done, total: jobs.length, part: now }); })).output_photo_id;
        mine.job = null;
        fresh.push(await getPhoto(id)); videos.set(job.video, id);
      } catch (error) { if (!mine.stopped) problem = (error as Error).message; }
    }
    if (mine.stopped) return;
    mine.stopped = true; setPart(null);
    const now = live.current;
    if (!now?.timeline || now.projectId !== project) return;  // Another video is open: never touch it.
    const result = recolour(now.timeline, pictures, videos);
    fresh.forEach((item) => now.addMedia(item));
    if (result.changed) now.change(result.timeline);
    setSaid(problem ? { text: `${t('Some pictures could not be changed:')} ${t(problem)}`, problem: true } : { text: t(result.changed ? 'The clothes have their new colours.' : 'These pictures are no longer in the video, so nothing was changed.') });
  };

  const clip = store?.timeline ? findClip(store.timeline, open) : null, stage = document.querySelector('.ed') ?? document.body;
  return <>
    {clip && <ClothesWindow key={clip.id} clip={clip} onLand={land} onClose={() => setOpen(null)}/>}
    {part && createPortal(<div className="ed-living-chip ed-clothes-chip" role="status"><LoaderCircle className="spin" size={13}/> {t('New colours')} {Math.round((100 * part.done + part.part) / part.total)}%<button aria-label={t('Stop')} title={t('Stop')} onClick={stop}><X size={13}/></button></div>, stage)}
    {said && createPortal(<div className={`ed-living-chip ed-clothes-chip${said.problem ? ' wrong' : ''}`} role="status">{said.text}<button aria-label={t('Close')} onClick={() => setSaid(null)}><X size={13}/></button></div>, stage)}
  </>;
}

/** Looks at the change a moment after the last tap; an answer to an older one is let go. */
function useLook(picture: number, parts: DyePart[]) {
  const ready = readyParts(parts), key = JSON.stringify(ready);
  const [state, setState] = useState<{ key: string; token: string | null; shares: number[]; problem: string | null }>({ key: '[]', token: null, shares: [], problem: null });
  useEffect(() => {
    if (key === '[]') { setState({ key, token: null, shares: [], problem: null }); return; }
    let here = true;
    const timer = window.setTimeout(() => {
      requestJson<{ token: string; shares: number[] }>(`/api/photos/${picture}/clothes/preview`, { method: 'POST', body: JSON.stringify({ parts: JSON.parse(key) }) })
        .then((answer) => { if (here) setState({ key, ...answer, problem: null }); }).catch((error: Error) => { if (here) setState({ key, token: null, shares: [], problem: error.message }); });
    }, SETTLED);
    return () => { here = false; window.clearTimeout(timer); };
  }, [picture, key]);
  return { ...state, looking: state.key !== key };
}

const Choice = <T extends string>({ label, value, choices, pick }: { label: string; value: T; choices: [T, string][]; pick: (id: T) => void }) =>
  <div className="clo-seg" role="group" aria-label={t(label)}>{choices.map(([id, name]) => <button key={id} className={id === value ? 'on' : ''} aria-pressed={id === value} onClick={() => pick(id)}>{t(name)}</button>)}</div>;

/** The photo to tap, and what each tapped piece is to become. */
function Pieces({ picture, parts, setParts, children }: { picture: number; parts: DyePart[]; setParts: (parts: DyePart[]) => void; children: React.ReactNode }) {
  const [at, setAt] = useState(0), [keep, setKeep] = useState(true), [before, setBefore] = useState(false);
  const index = Math.min(at, parts.length - 1), part = parts[index], look = useLook(picture, parts);
  const set = (next: DyePart) => setParts(parts.map((each, n) => (n === index ? next : each)));
  const tap = (event: React.MouseEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    if (box.width && box.height) set(tappedOn(part, (event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height, keep || !part.taps.length));
  };
  const nothing = !look.looking && look.token && look.shares.some((share) => share === 0);
  return <div className="clo-body">
    <div className="clo-picture">
      <div className="clo-frame" onClick={tap}>
        <img src={photoImageUrl(picture)} alt={t('The picture: tap the clothes you mean')} draggable={false}/>
        {look.token && !before && <img className="clo-over" src={madeUrl(look.token)} alt="" draggable={false}/>}
        {part.taps.map((each, n) => <button key={`${each.x}-${each.y}`} type="button" className={`clo-mark${each.keep ? '' : ' not'}`} style={{ left: `${each.x * 100}%`, top: `${each.y * 100}%` }} aria-label={t('Take off mark {number}', { number: n + 1 })}
          onClick={(event) => { event.stopPropagation(); set({ ...part, taps: part.taps.filter((_, one) => one !== n) }); }}>{each.keep ? <Plus size={11}/> : <Minus size={11}/>}</button>)}
        {look.looking && <span className="clo-busy"><LoaderCircle className="spin" size={15}/>{t('Finding its edges…')}</span>}
      </div>
      <div className="clo-under">
        {part.taps.length > 0 && <Choice label="What a tap does" value={keep ? 'add' : 'away'} choices={[['add', 'Add a spot'], ['away', 'Not this']]} pick={(id) => setKeep(id === 'add')}/>}
        <p role="status" className={look.problem ? 'wrong' : ''}>{look.problem ? t(look.problem) : nothing ? t('Nothing was found at one of your taps. Try another place on it.') : !part.taps.length ? t('Tap the shirt, the sari or whatever is to change.') : t('Tap a spot it missed, or choose Not this and tap what should stay.')}</p>
        {look.token && <button className="clo-before" aria-pressed={before} onPointerDown={() => setBefore(true)} onPointerUp={() => setBefore(false)} onPointerLeave={() => setBefore(false)} onKeyDown={(event) => { if (event.key === ' ' || event.key === 'Enter') setBefore(true); }} onKeyUp={() => setBefore(false)}>{t('Hold to see before')}</button>}
      </div>
    </div>
    <div className="clo-side">
      <h3>{t('Pieces')}</h3>
      <div className="clo-parts">{parts.map((each, n) => <span key={n} className={n === index ? 'on' : ''}><button aria-pressed={n === index} onClick={() => setAt(n)}><i style={{ background: each.colour }}/>{t('Piece {number}', { number: n + 1 })}</button>
        {parts.length > 1 && <button aria-label={t('Remove piece {number}', { number: n + 1 })} onClick={() => { setParts(parts.filter((_, one) => one !== n)); setAt(Math.max(0, n <= index ? index - 1 : index)); }}><X size={12}/></button>}</span>)}
        {parts.length < MOST_PARTS && part.taps.length > 0 && <button className="clo-another" onClick={() => { setParts([...parts, newPart(DYES[(parts.length * 4) % DYES.length])]); setAt(parts.length); setKeep(true); }}><Plus size={13}/>{t('Another piece')}</button>}</div>
      <h3>{t('Its new colour')}</h3>
      <div className="clo-dyes">{DYES.map((colour) => <button key={colour} className={part.colour === colour ? 'on' : ''} aria-pressed={part.colour === colour} aria-label={colour} style={{ background: colour }} onClick={() => set({ ...part, colour })}/>)}
        <label className={DYES.includes(part.colour) ? '' : 'on'} title={t('Any colour')}><input type="color" aria-label={t('Any colour')} value={part.colour} onChange={(event) => set({ ...part, colour: event.target.value })}/></label></div>
      <label className="clo-check"><input type="checkbox" checked={part.everywhere} onChange={(event) => set({ ...part, everywhere: event.target.checked })}/><span>{t('Everywhere on this person')}<small>{t('For a border or a pattern: every bit of this colour on their clothes.')}</small></span></label>
      <h3>{t('How much it takes in')}</h3>
      <Choice label="How much it takes in" value={part.much} choices={[['little', 'Less'], ['some', 'Normal'], ['lots', 'More']] as [HowMuch, string][]} pick={(much) => set({ ...part, much })}/>
      {children}
    </div>
  </div>;
}

function ClothesWindow({ clip, onLand, onClose }: { clip: Clip; onLand: (tokens: Record<number, string>) => Promise<void>; onClose: () => void }) {
  const store = useContext(EditorContext)!, timeline = store.timeline!, picture = livingSource(clip);
  const others = useMemo(() => otherPictures(timeline, clip, (id) => store.mediaById?.get(id)?.media_type === 'image'), [timeline, clip, store.mediaById]);
  const [parts, setParts] = useState<DyePart[]>([newPart()]);
  const [also, setAlso] = useState<number[]>([]);
  const [made, setMade] = useState<{ tokens: Record<number, string>; missed: number[] } | null>(null), [left, setLeft] = useState<number[]>([]);
  const [fixing, setFixing] = useState<{ id: number; parts: DyePart[] } | null>(null);
  const [part, setPart] = useState<number | null>(null), [problem, setProblem] = useState<string | null>(null);
  const job = useRef<string | null>(null), here = useRef(true);
  useEffect(() => { here.current = true; return () => { here.current = false; if (job.current) void cancelRenderJob(job.current).catch(() => {}); }; }, []);
  const run = async (id: number, wanted: DyePart[], rest: number[]): Promise<Made | null> => {
    setProblem(null); setPart(0);
    try {
      const started = await requestJson<{ job_id: string }>(`/api/photos/${id}/clothes`, { method: 'POST', body: JSON.stringify({ parts: readyParts(wanted), others: rest }) });
      if (!here.current) { void cancelRenderJob(started.job_id).catch(() => {}); return null; }
      job.current = started.job_id;
      return await waitForJob<Made>(started.job_id, (now) => { if (here.current) setPart(now); });
    } catch (error) { if (here.current && job.current !== 'stopped') setProblem((error as Error).message); return null; } finally { job.current = null; if (here.current) setPart(null); }
  };
  const stop = () => { const running = job.current; if (running) { job.current = 'stopped'; void cancelRenderJob(running).catch(() => {}); } };
  const show = async () => { const answer = await run(picture, parts, also); if (answer && here.current) { setMade({ tokens: { [picture]: answer.token, ...Object.fromEntries(Object.entries(answer.found).map(([id, token]) => [Number(id), token])) }, missed: answer.missed }); setLeft([]); } };
  const fix = async () => { const { id, parts: own } = fixing!, answer = await run(id, own, []); if (answer && here.current) { setMade((was) => was && { tokens: { ...was.tokens, [id]: answer.token }, missed: was.missed.filter((one) => one !== id) }); setLeft((was) => was.filter((one) => one !== id)); setFixing(null); } };
  const shown = made ? [picture, ...others.map((each) => each.id)].filter((id) => made.tokens[id]) : [], chosen = shown.filter((id) => !left.includes(id));
  const [landing, setLanding] = useState(false);
  const land = () => { setLanding(true); setProblem(null); onLand(Object.fromEntries(chosen.map((id) => [id, made!.tokens[id]]))).catch((error: Error) => { if (here.current) { setProblem(error.message); setLanding(false); } }); };
  const startFix = (id: number) => { setProblem(null); setFixing({ id, parts: readyParts(parts).map((each) => ({ ...each, taps: [] })) }); };

  const making = part !== null && <div className="clo-making" role="status"><p><LoaderCircle className="spin" size={15}/>{t('Dyeing the clothes…')} {Math.round(part)}%</p><progress max={100} value={part}/><button className="clo-quiet" onClick={stop}>{t('Stop')}</button></div>;
  const wrong = problem && <p className="clo-problem" role="alert">{t(problem)}</p>;
  if (fixing) return <Dialog title={t('Tap the clothes in this picture')} wide className="clo" onClose={onClose}>
    <Pieces key={fixing.id} picture={fixing.id} parts={fixing.parts} setParts={(next) => setFixing({ ...fixing, parts: next })}>{null}</Pieces>
    {wrong}<div className="clo-foot">{making || <><button className="clo-quiet" onClick={() => setFixing(null)}><ArrowLeft size={15}/>{t('Back')}</button><button className="clo-go" disabled={!readyParts(fixing.parts).length} onClick={() => { void fix(); }}>{t('Use this')}</button></>}</div>
  </Dialog>;
  if (made) return <Dialog title={t('Clothes colour')} wide className="clo" onClose={onClose}>
    <p className="clo-lead">{t('Nothing has changed yet. Untick what should stay as it was. Hold the pointer over a picture to see it before.')}</p>
    <div className="clo-grid">{shown.map((id) => <figure key={id} className={left.includes(id) ? 'off' : ''}>
      <button className="clo-tick" aria-pressed={!left.includes(id)} aria-label={t('Change this picture')} onClick={() => setLeft(left.includes(id) ? left.filter((one) => one !== id) : [...left, id])}><img src={madeUrl(made.tokens[id])} alt=""/><img className="clo-was" src={photoImageUrl(id)} loading="lazy" alt=""/><b>{!left.includes(id) && <Check size={13}/>}</b></button>
      {id !== picture && <button className="clo-fix" onClick={() => startFix(id)}>{t('Tap it myself')}</button>}</figure>)}</div>
    {made.missed.length > 0 && <div className="clo-missed"><p>{t('These clothes were not found here, so these stay as they are:')}</p><div>{made.missed.map((id) => <button key={id} title={t('Tap it myself')} aria-label={t('Tap it myself')} onClick={() => startFix(id)}><img src={photoThumbUrl(id)} alt=""/></button>)}</div></div>}
    {wrong}<div className="clo-foot"><button className="clo-quiet" onClick={() => setMade(null)}><ArrowLeft size={15}/>{t('Back')}</button><button className="clo-go" disabled={!chosen.length || landing} onClick={land}>{t(chosen.length === 1 ? 'Change this picture' : 'Change {count} pictures', { count: chosen.length })}</button></div>
  </Dialog>;
  return <Dialog title={t('Clothes colour')} wide className="clo" onClose={onClose}>
    <p className="clo-lead">{t('Tap clothes in the picture and give them a new colour. Folds, light and weave stay.')}</p>
    <Pieces picture={picture} parts={parts} setParts={setParts}>
      {others.length > 0 && <><h3>{t('The same clothes in other pictures')}</h3>
        <div className="clo-quick">{others.some((each) => each.after) && <button onClick={() => setAlso(others.filter((each) => each.after).map((each) => each.id))}>{t('All after this')}</button>}<button onClick={() => setAlso(others.map((each) => each.id))}>{t('All')}</button>{also.length > 0 && <button onClick={() => setAlso([])}>{t('None')}</button>}</div>
        <div className="clo-others">{others.map(({ id, start }) => <button key={id} className={also.includes(id) ? 'on' : ''} aria-pressed={also.includes(id)} aria-label={t('The picture at {time}', { time: clock(start) })} title={clock(start)} onClick={() => setAlso(also.includes(id) ? also.filter((one) => one !== id) : [...also, id])}><img src={photoThumbUrl(id)} loading="lazy" alt=""/></button>)}</div></>}
    </Pieces>
    {wrong}<div className="clo-foot">{making || <><p>{also.length ? t('Kanaa looks for these clothes in {count} more pictures and shows them all before anything changes.', { count: also.length }) : ''}</p><button className="clo-go" disabled={!readyParts(parts).length} onClick={() => { void show(); }}>{t(also.length ? 'Find and show them' : 'Show it')}</button></>}</div>
  </Dialog>;
}

/** The way in, from a picture's settings. */
export const ClothesButton = ({ clip, className = 'ed-button wide' }: { clip: Clip; className?: string }) => <button className={className} onClick={() => openClothes(clip.id)}><Shirt size={15} strokeWidth={1.7}/>{t('Change clothes colour…')}</button>;
