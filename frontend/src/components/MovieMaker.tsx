/**
 * Clips to movie: everything filmed on a trip, at a wedding or a birthday becomes a film cut to a song (backend
 * app/services/movie_service.py; the film itself is built by timeline/movie.ts). Three steps: the clips, how it feels,
 * and every chosen shot to look at before anything is made. Choosing takes a blink once the clips were looked through,
 * so leaving a clip out or asking for another version changes the shots at once. The host lives in App, so adding and
 * looking go on with the window closed. Opened from a film made earlier, it changes that film, as one step to undo.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Check, Clapperboard, Images, LoaderCircle, Music2, Pause, Play, Plus, RefreshCw, Volume2, X } from 'lucide-react';
import { cancelRenderJob, clipProxyUrl, createMediaFolder, createProject, getJobStatus, getMusicLibrary, listMediaFolders, listPhotos, moveMediaToFolder, musicListenUrl, photoThumbUrl, requestJson, saveVideoProject, takeLibraryTrack, uploadMedia, uploadVideoAudio, type LibraryTrack, type Project } from '../api/client';
import { LANGUAGE, t } from '../i18n';
import { FORMATS, type Movie, type Timeline } from '../timeline/model';
import { clock, filmedOn, LENGTHS, movieTimeline, songsFor, type LeftOut, type MoviePlan, type MovieShot, type MovieSong } from '../timeline/movie';
import type { FeelId } from '../timeline/simple-feel';
import type { Photo } from '../types/photo';
import Dialog from './Dialog';
import FileButton from './FileButton';
import KanaaSelect from './KanaaSelect';
import { Choice, post, stateOf, type Status } from './song-parts';
import './song-video.css';
import './movie-maker.css';

const OPEN = 'kanaa:movie', LAND = 'kanaa:movie-land', MOST = 80, AT_ONCE = 3;
/** `made`: the film to change, as it is in the editor now. */
export function openMovieMaker(made?: Timeline) { window.dispatchEvent(new CustomEvent<Timeline | undefined>(OPEN, { detail: made })); }
type Landing = { timeline: Timeline; clips: Photo[] };
/** In the editor: hears of the film made again from its window. */
export function useMovieLanding(land: (made: Landing) => void) {
  const latest = useRef(land); latest.current = land;
  useEffect(() => { const hear = (event: Event) => latest.current((event as CustomEvent<Landing>).detail); window.addEventListener(LAND, hear); return () => window.removeEventListener(LAND, hear); }, []);
}

const FEELS = [['calm', 'Calm', 'Slow and peaceful'], ['romantic', 'Romantic', 'Soft and warm'], ['grand', 'Grand', 'Big, like a film trailer'], ['lively', 'Lively', 'Quick cuts on the beat']] as const;
const SHAPES = [['youtube', 'Wide', 'YouTube and TV'], ['reels', 'Tall', 'Shorts, Reels and status'], ['square', 'Square', 'Instagram post']] as const;
const WHY: Record<LeftOut['why'], string> = { dark: 'Too dark', shaky: 'Too shaky', short: 'Too short', same: 'Much like another one', room: 'No room for it', asked: 'You left it out', unread: 'Could not be read' };
type Step = 'clips' | 'feel' | 'film';
type ShapeId = (typeof SHAPES)[number][0];
type Looked = { id: string; key: string; state: 'on' | 'done' | 'failed' | 'stopped'; progress: number; error?: string };
const usable = (photo: Photo) => photo.media_type === 'video' || photo.media_type === 'image';
const keyOf = (ids: number[]) => [...ids].sort((a, b) => a - b).join();

export function MovieHost({ onOpen, onAdded }: { onOpen: (project: Project) => void; onAdded?: () => void }) {
  const [open, setOpen] = useState(false), [step, setStep] = useState<Step>('clips');
  const [clips, setClips] = useState<Photo[]>([]);
  const [adding, setAdding] = useState<{ done: number; of: number } | null>(null);
  const [feel, setFeel] = useState<FeelId>('romantic'), [seconds, setSeconds] = useState<number>(60), [shape, setShape] = useState<ShapeId>('youtube');
  const [voices, setVoices] = useState(true), [title, setTitle] = useState(''), [dated, setDated] = useState(true);
  const [song, setSong] = useState<MovieSong | null | undefined>(undefined);  // Undefined until one is chosen, null for none.
  const [tracks, setTracks] = useState<LibraryTrack[]>([]), [turn, setTurn] = useState(0), [picked, setPicked] = useState('');
  const [version, setVersion] = useState(0), [must, setMust] = useState<number[]>([]), [without, setWithout] = useState<number[]>([]);
  const [looked, setLooked] = useState<Looked | null>(null), [plan, setPlan] = useState<MoviePlan | null>(null), [planning, setPlanning] = useState(false);
  const [busy, setBusy] = useState(false), [problem, setProblem] = useState('');
  const [changing, setChanging] = useState<Timeline | null>(null);  // The film in the editor, when that is what is changed.
  const mine = useRef<number[]>([]);  // Added here, so filed together.
  const latest = useRef({ clips }); latest.current = { clips };

  const offered = useMemo(() => songsFor(tracks, feel, seconds, turn), [tracks, feel, seconds, turn]);
  const ids = useMemo(() => clips.map((clip) => clip.id), [clips]);
  const frame = FORMATS.find((each) => each.id === shape)!;
  const byId = useMemo(() => new Map(clips.map((clip) => [clip.id, clip])), [clips]);

  useEffect(() => {
    const show = (event: Event) => {
      setOpen(true); setProblem('');
      getMusicLibrary().then((found) => setTracks(found.tracks)).catch(() => setTracks([]));
      const made = (event as CustomEvent<Timeline | undefined>).detail;
      if (!made?.movie) { setChanging((was) => { if (was) { setStep('clips'); setClips([]); setPlan(null); setLooked(null); setTitle(''); setSong(undefined); setPicked(''); setMust([]); setWithout([]); setVersion(0); } return null; }); return; }
      const asked = made.movie;
      setChanging(made); setFeel(made.feel ?? 'romantic'); setSeconds(asked.seconds); setVoices(asked.voices); setTitle(asked.title); setDated(asked.dated); setSong(asked.song); setPicked(''); setVersion(asked.version); setMust(asked.must); setWithout(asked.without);
      setShape(made.format.width > made.format.height ? 'youtube' : made.format.width === made.format.height ? 'square' : 'reels'); setPlan(null); setStep('film');
      Promise.all(asked.media_ids.map((id) => requestJson<Photo>(`/api/photos/${id}`).catch(() => null))).then((found) => setClips(found.filter((each): each is Photo => each !== null))).catch((error: Error) => setProblem(error.message));
    };
    window.addEventListener(OPEN, show);
    return () => window.removeEventListener(OPEN, show);
  }, []);

  /** Looks through whatever is chosen now; what was looked at before costs nothing. */
  const look = useCallback(async (wanted: number[]) => {
    const key = keyOf(wanted);
    setProblem('');
    try {
      const { job_id } = await post<{ job_id: string }>('/api/movie/look', { media_ids: wanted });
      setLooked((was) => { if (was?.state === 'on') void cancelRenderJob(was.id).catch(() => {}); return { id: job_id, key, state: 'on', progress: 0 }; });
    } catch (error) { setProblem((error as Error).message); }
  }, []);
  useEffect(() => {
    if (looked?.state !== 'on') return;
    const timer = setTimeout(async () => {
      try {
        const now = await getJobStatus(looked.id) as unknown as Status;
        setLooked((was) => (was?.id !== looked.id ? was : { ...was, state: stateOf(now), progress: now.progress, error: now.error ?? undefined }));
      } catch { setLooked((was) => (was?.id === looked.id ? { ...was } : was)); }  // One missed answer doesn't end it.
    }, 700);
    return () => clearTimeout(timer);
  }, [looked]);
  // Once past the first step the clips are looked through, again whenever they are others.
  const key = keyOf(ids);
  useEffect(() => { if (open && step !== 'clips' && ids.length && looked?.key !== key) void look(ids); }, [open, step, key, looked?.key, ids, look]);

  // Every choice changes the shots at once, as soon as the clips are known.
  const ready = looked?.state === 'done' && looked.key === key;
  useEffect(() => {
    if (step !== 'film' || !ready || song === undefined) return;
    let current = true;
    setPlanning(true); setProblem('');
    post<MoviePlan>('/api/movie/plan', { media_ids: ids, song_asset_id: song?.asset_id ?? null, feel, seconds, version, voices, titled: Boolean(title.trim()), shape: frame.width / frame.height, must, without })
      .then((found) => { if (current) setPlan(found); }).catch((error: Error) => { if (current) { setPlan(null); setProblem(error.message); } }).finally(() => { if (current) setPlanning(false); });
    return () => { current = false; };
  }, [step, ready, ids, song, feel, seconds, version, voices, title, frame, must, without]);

  const close = useCallback(() => setOpen(false), []);
  const add = async (files: File[]) => {
    const taken = files.slice(0, Math.max(0, MOST - latest.current.clips.length));
    setProblem(taken.length < files.length ? t('A film takes up to {count} clips and photos.', { count: MOST }) : ''); setAdding({ done: 0, of: taken.length });
    const waiting = [...taken], failed: string[] = [];
    const one = async () => {
      for (let file = waiting.shift(); file; file = waiting.shift()) {
        try {
          const photo = await uploadMedia(file);
          mine.current.push(photo.id);
          setClips((all) => (all.some((each) => each.id === photo.id) ? all : [...all, photo]));
        } catch { failed.push(file.name); }
        setAdding((now) => now && { ...now, done: now.done + 1 });
      }
    };
    await Promise.all(Array.from({ length: AT_ONCE }, one));
    setAdding(null); onAdded?.();
    if (failed.length) setProblem(t('These could not be added: {names}', { names: failed.slice(0, 4).join(', ') }));
  };
  const takeTrack = async (track: LibraryTrack) => {
    setPicked(track.id); setProblem('');
    try { const got = await takeLibraryTrack(track.id); setSong({ asset_id: got.asset_id, name: track.name, seconds: got.duration }); return true; } catch (error) { setPicked(''); setProblem((error as Error).message); return false; }
  };
  /** On to the shots. Whoever chose no song gets the first one offered, which is marked as chosen from the start. */
  const toFilm = async () => {
    setProblem('');
    if (song === undefined) {
      if (!offered[0]) setSong(null);
      else { setBusy(true); const got = await takeTrack(offered[0]); setBusy(false); if (!got) return; }
    }
    setStep('film');
  };
  const takeSong = async (file: File) => {
    setBusy(true); setProblem('');
    try { const added = await uploadVideoAudio(file); setSong({ asset_id: added.asset_id, name: file.name.replace(/\.[^.]+$/, ''), seconds: added.duration }); setPicked(''); } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  };
  const make = async () => {
    if (!plan || song === undefined) return;
    setBusy(true); setProblem('');
    try {
      const name = title.trim() || t('My film');
      const timeline = movieTimeline(plan, { feel, format: { width: frame.width, height: frame.height, fps: 30 }, title, subtitle: dated ? filmedOn(plan.filmed, LANGUAGE) : '', song, newId: () => crypto.randomUUID(),
        movie: { media_ids: ids, seconds, version, voices, must, without, song, title: title.trim(), dated },
        source: (id) => { const clip = byId.get(id); return clip && { media_id: id, media_type: clip.media_type as 'video' | 'image', duration: clip.duration, width: clip.width, height: clip.height }; } });
      if (changing) { window.dispatchEvent(new CustomEvent<Landing>(LAND, { detail: { timeline, clips } })); setOpen(false); return; }
      const used = [...new Set(plan.shots.map((shot) => shot.media_id))], project = await createProject(name, 'edit', used);
      await saveVideoProject(project.id, 'edit', timeline);
      if (mine.current.length) {  // Fifty clips loose among the person's other files would bury them.
        const folder = await createMediaFolder(name).then((made) => made.name).catch(() => name);
        await moveMediaToFolder(mine.current, folder).catch(() => {});
        mine.current = [];
      }
      setOpen(false); onAdded?.(); onOpen(project);
    } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  };

  if (!open) return null;
  const place = { clips: 0, feel: 1, film: 2 }[step], said = problem && <p role="alert" className="tall-problem">{t(problem)}</p>;
  const toggle = (id: number, into: boolean) => { setMust((now) => (into ? [...now.filter((each) => each !== id), id] : now.filter((each) => each !== id))); setWithout((now) => (into ? now.filter((each) => each !== id) : [...now.filter((each) => each !== id), id])); };
  return <Dialog title={t(changing ? 'Change your film' : 'Clips to movie')} onClose={close} className={`tall-version song-video movie-maker ${step === 'film' ? 'wide' : ''}`}>
    <ol className="song-steps" aria-label={t('Step {n} of {total}', { n: place + 1, total: 3 })}>{(['Your clips', 'Its feel', 'The film'] as const).map((label, n) => <li key={label} aria-current={n === place ? 'step' : undefined} className={n < place ? 'past' : ''}>{t(label)}</li>)}</ol>
    {step === 'clips' && <>
      <Clips clips={clips} adding={adding} onFiles={(files) => { void add(files); }} onChange={setClips} onProblem={setProblem}/>
      {said}<button className="primary" disabled={!clips.length || adding !== null} onClick={() => setStep('feel')}>{t('Next')}</button></>}
    {step === 'feel' && <>
      <Choice label="How should it feel?" options={FEELS} value={feel} onChange={(next) => { setFeel(next); setTurn(0); }} className="shapes"/>
      <Choice label="How long?" options={LENGTHS.map((each) => [String(each), each < 60 ? t('{count} seconds', { count: each }) : each === 60 ? t('1 minute') : t('{count} minutes', { count: each / 60 })] as const)} value={String(seconds)} onChange={(next) => setSeconds(Number(next))} className="chips"/>
      <Songs offered={offered} song={song} picked={song === undefined && !picked ? offered[0]?.id ?? '' : picked} busy={busy} onTurn={() => setTurn((now) => now + 1)} onTrack={(track) => { void takeTrack(track); }} onFile={(file) => { void takeSong(file); }} onNone={() => { setSong(null); setPicked(''); }}/>
      <Choice label="What shape?" options={SHAPES} value={shape} onChange={setShape}/>
      <label className="release-name"><span>{t('Its title')}</span><input value={title} maxLength={60} placeholder={t('Our day in Ooty')} onChange={(event) => setTitle(event.target.value)}/></label>
      <label className="song-ai"><input type="checkbox" checked={dated} onChange={(event) => setDated(event.target.checked)}/><span><b>{t('The date under the title')}</b></span></label>
      <label className="song-ai"><input type="checkbox" checked={voices} onChange={(event) => setVoices(event.target.checked)}/><span><b>{t('Keep laughter and voices')}</b><small>{t('The song grows quiet under them.')}</small></span></label>
      {said}<div className="song-nav">{looked?.state === 'on' && <Watching looked={looked} count={ids.length}/>}<button className="secondary" onClick={() => setStep('clips')}>{t('Back')}</button>
        <button className="primary" disabled={busy} onClick={() => { void toFilm(); }}>{busy && <LoaderCircle className="spin" size={16}/>}{t('Choose the shots')}</button></div></>}
    {step === 'film' && <>
      {looked?.state === 'on' && <Watching looked={looked} count={ids.length} large/>}
      {looked?.state === 'failed' || looked?.state === 'stopped' ? <><p role="alert" className="tall-problem">{t(looked.error ?? 'That did not work.')}</p><button className="primary" onClick={() => { void look(ids); }}>{t('Try again')}</button></> : null}
      {ready && plan && <Shots plan={plan} byId={byId} busy={planning} onOut={(id) => toggle(id, false)} onIn={(id) => toggle(id, true)}/>}
      {ready && !plan && planning && <p role="status">{t('Choosing the shots…')}</p>}{said}
      {changing && <p className="tall-small">{t('This takes the place of the film in the editor, with what you changed there. Undo brings it back.')}</p>}
      <div className="song-nav movie-nav"><button className="secondary" onClick={() => setStep('feel')}>{t('Back')}</button>
        <button className="secondary" disabled={!ready || planning} onClick={() => setVersion((now) => (now + 1) % 100)}><RefreshCw size={15}/>{t('Another version')}</button>
        <button className="primary" disabled={!ready || !plan || planning || busy} onClick={() => { void make(); }}>{busy && <LoaderCircle className="spin" size={16}/>}{t(changing ? 'Use this version' : 'Make my film')}</button></div></>}
  </Dialog>;
}

function Watching({ looked, count, large }: { looked: Looked; count: number; large?: boolean }) {
  return <div className={large ? 'movie-watching' : 'song-listening'}>{large && <Clapperboard size={30} strokeWidth={1.4}/>}<progress max={100} value={looked.progress} aria-label={t('Looking through your clips')}/>
    <p role="status" className="tall-small">{t('Looking through your clips: {done} of {count}', { done: Math.round(looked.progress * count / 100), count })}</p>
    {large && <p className="tall-small">{t('Kanaa looks for steady, bright moments, for faces and for laughter. It does this once.')}</p>}</div>;
}

function Clips({ clips, adding, onFiles, onChange, onProblem }: { clips: Photo[]; adding: { done: number; of: number } | null; onFiles: (files: File[]) => void; onChange: (next: Photo[]) => void; onProblem: (text: string) => void }) {
  const [browsing, setBrowsing] = useState(false);
  const videos = clips.filter((clip) => clip.media_type === 'video'), photos = clips.length - videos.length;
  const counted = [videos.length === 1 ? t('1 video') : videos.length ? t('{count} videos', { count: videos.length }) : '', photos === 1 ? t('1 photo') : photos ? t('{count} photos', { count: photos }) : ''].filter(Boolean).join(', ');
  return <>
    <FileButton label={t(clips.length ? 'Add more' : 'Add your videos and photos')} about={t('Everything from one trip, wedding or birthday. Drop them here.')} accept="video/*,image/*,.heic,.mov" icon={<Images size={20}/>} disabled={adding !== null} onFiles={onFiles}/>
    <button type="button" className="movie-browse" aria-expanded={browsing} onClick={() => setBrowsing((now) => !now)}><Plus size={16}/>{t('Choose from what is already in Kanaa')}</button>
    {browsing && <Library chosen={clips} onChange={onChange} onProblem={onProblem}/>}
    {adding && <div className="movie-adding"><progress max={adding.of} value={adding.done} aria-label={t('Adding')}/><p role="status" className="tall-small">{t('Adding {done} of {count}', { done: Math.min(adding.of, adding.done + 1), count: adding.of })}</p></div>}
    {clips.length > 0 && <section aria-label={t('Your clips')}><h3 className="movie-count">{counted}<small>{videos.length > 0 && clock(videos.reduce((sum, clip) => sum + (clip.duration ?? 0), 0))}</small></h3>
      <ul className="movie-clips">{clips.map((clip) => <li key={clip.id}><img src={photoThumbUrl(clip.id)} alt={clip.filename} loading="lazy"/>{clip.media_type === 'video' && <span>{clock(clip.duration ?? 0)}</span>}
        <button type="button" aria-label={`${t('Remove')} ${clip.filename}`} title={t('Remove')} onClick={() => onChange(clips.filter((each) => each !== clip))}><X size={13}/></button></li>)}</ul></section>}
  </>;
}

function Library({ chosen, onChange, onProblem }: { chosen: Photo[]; onChange: (next: Photo[]) => void; onProblem: (text: string) => void }) {
  const [folders, setFolders] = useState<string[]>([]), [folder, setFolder] = useState(''), [found, setFound] = useState<Photo[]>([]);
  useEffect(() => { listMediaFolders().then((index) => setFolders(index.folders.map((each) => each.name))).catch(() => {}); }, []);
  useEffect(() => {
    let current = true;
    listPhotos({ limit: 120, folder: folder || undefined }).then((page) => { if (current) setFound(page.photos.filter((each) => usable(each) && !each.is_export)); }).catch((error: Error) => onProblem(error.message));
    return () => { current = false; };
  }, [folder, onProblem]);
  const has = new Set(chosen.map((each) => each.id)), rest = found.filter((each) => !has.has(each.id)).slice(0, MOST - chosen.length);
  return <div className="song-photos movie-library"><div className="song-photo-bar">
    {folders.length > 0 && <KanaaSelect aria-label={t('Folder')} value={folder} onChange={(event) => setFolder(event.target.value)}><option value="">{t('Newest')}</option>{folders.map((name) => <option key={name} value={name}>{name}</option>)}</KanaaSelect>}
    {folder && rest.length > 0 && <button type="button" className="secondary small" onClick={() => onChange([...chosen, ...rest])}>{t('Add all {count}', { count: rest.length })}</button>}</div>
    <div className="song-grid">{found.map((photo) => <button type="button" key={photo.id} aria-pressed={has.has(photo.id)} aria-label={photo.filename} disabled={!has.has(photo.id) && chosen.length >= MOST} onClick={() => onChange(has.has(photo.id) ? chosen.filter((each) => each.id !== photo.id) : [...chosen, photo])}>
      <img src={photoThumbUrl(photo.id)} alt="" loading="lazy"/>{has.has(photo.id) && <span><Check size={13}/></span>}</button>)}</div></div>;
}

function Songs({ offered, song, picked, busy, onTurn, onTrack, onFile, onNone }: { offered: LibraryTrack[]; song: MovieSong | null | undefined; picked: string; busy: boolean; onTurn: () => void; onTrack: (track: LibraryTrack) => void; onFile: (file: File) => void; onNone: () => void }) {
  const [playing, setPlaying] = useState(''), player = useRef<HTMLAudioElement | null>(null);
  const stop = useCallback(() => { player.current?.pause(); player.current = null; setPlaying(''); }, []);
  useEffect(() => stop, [stop]);
  const play = (track: LibraryTrack) => {
    if (playing === track.id) { stop(); return; }
    stop();
    const next = new Audio(musicListenUrl(track.id));
    next.onended = stop; next.volume = 0.8; player.current = next; setPlaying(track.id);
    next.play().catch(stop);
  };
  const other = song && !offered.some((track) => track.id === picked) ? song : null;
  return <fieldset className="song-choice movie-songs"><legend>{t('Which song?')}</legend>
    {other && <div className="movie-song on"><i><Check size={16}/></i><span><b>{other.name}</b><small>{clock(other.seconds)}</small></span></div>}
    {offered.map((track) => <div key={track.id} className={`movie-song ${picked === track.id ? 'on' : ''}`}>
      <button type="button" className="movie-listen" aria-label={`${t(playing === track.id ? 'Stop' : 'Listen')}: ${track.name}`} onClick={() => play(track)}>{playing === track.id ? <Pause size={15}/> : <Play size={15}/>}</button>
      <button type="button" className="movie-pick" aria-pressed={picked === track.id} onClick={() => onTrack(track)}><b>{track.name}</b><small>{clock(track.seconds)}</small></button></div>)}
    <div className="movie-song-more">{offered.length > 0 && <button type="button" onClick={() => { stop(); onTurn(); }}><RefreshCw size={14}/>{t('Other songs')}</button>}
      <FileButton label={t('My own song')} accept="audio/*" icon={<Music2 size={15}/>} disabled={busy} onFile={onFile}/><button type="button" aria-pressed={song === null} className={song === null ? 'on' : ''} onClick={onNone}>{t('No song')}</button></div>
  </fieldset>;
}

/** Every shot at the moment it shows, in the film's order; pointing at one plays it. */
function Shots({ plan, byId, busy, onOut, onIn }: { plan: MoviePlan; byId: Map<number, Photo>; busy: boolean; onOut: (id: number) => void; onIn: (id: number) => void }) {
  const heard = plan.shots.filter((shot) => shot.sound).length;
  const facts = [clock(plan.seconds), plan.shots.length === 1 ? t('1 shot') : t('{count} shots', { count: plan.shots.length }), plan.everyone && plan.people > 1 ? t('everyone is in it') : '', heard ? t('voices kept in {count}', { count: heard }) : ''].filter(Boolean).join(' · ');
  return <div className={`movie-film ${busy ? 'busy' : ''}`} aria-busy={busy}>
    <p className="movie-facts" role="status">{facts}</p>
    {plan.seconds < plan.asked - 8 && <p className="tall-small">{t('These clips are enough for {time}. Add more for a longer film.', { time: clock(plan.seconds) })}</p>}
    <ol className="movie-shots">{plan.shots.map((shot, n) => <Shot key={`${n}-${shot.media_id}-${shot.in}`} shot={shot} name={byId.get(shot.media_id)?.filename ?? ''} onOut={() => onOut(shot.media_id)}/>)}</ol>
    {plan.left.length > 0 && <section className="movie-left"><h3>{t('Left out')}</h3><p className="tall-small">{t('Click one to put it in the film.')}</p>
      <ul>{plan.left.map((each) => <li key={each.media_id}><button type="button" disabled={each.why === 'unread'} aria-label={`${t('Put in the film')}: ${byId.get(each.media_id)?.filename ?? ''}`} onClick={() => onIn(each.media_id)}><img src={photoThumbUrl(each.media_id)} alt="" loading="lazy"/><i><Plus size={16}/></i></button><small>{t(WHY[each.why])}</small></li>)}</ul></section>}
  </div>;
}

function Shot({ shot, name, onOut }: { shot: MovieShot; name: string; onOut: () => void }) {
  const [live, setLive] = useState(false), video = useRef<HTMLVideoElement>(null), waiting = useRef(0);
  const still = shot.kind === 'image' ? photoThumbUrl(shot.media_id) : `/api/movie/still/${shot.media_id}?at=${((shot.in + shot.out) / 2).toFixed(2)}`;
  useEffect(() => () => window.clearTimeout(waiting.current), []);
  const start = () => { if (shot.kind === 'video') waiting.current = window.setTimeout(() => setLive(true), 250); };
  const stop = () => { window.clearTimeout(waiting.current); setLive(false); };
  return <li onPointerEnter={start} onPointerLeave={stop}><img src={still} alt={name} loading="lazy"/>
    {live && <video ref={video} src={`${clipProxyUrl(shot.media_id)}#t=${shot.in}`} muted playsInline autoPlay onLoadedMetadata={(event) => { event.currentTarget.currentTime = shot.in; event.currentTarget.playbackRate = shot.speed; }}
      onTimeUpdate={(event) => { if (event.currentTarget.currentTime >= shot.out) event.currentTarget.currentTime = shot.in; }} onError={() => setLive(false)}/>}
    <span>{clock(shot.start)}{shot.sound && <Volume2 size={12} aria-label={t('Its own sound is kept')}/>}</span>
    <button type="button" aria-label={`${t('Leave out')}: ${name}`} title={t('Leave out')} onClick={onOut}><X size={14}/></button></li>;
}
