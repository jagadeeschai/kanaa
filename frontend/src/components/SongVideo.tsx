/**
 * Song to video: a song and its lyrics, a few choices, and Kanaa makes the whole lyric video (backend
 * app/api/song_video_routes.py, app/services/song_video_service.py). Three short steps; the listening starts as soon as
 * the first is done, so it is usually over by the last. The host lives in App: the making goes on with the window closed.
 * AI pictures cost the person money, so their number stands on the button that makes them, and nothing is asked for before it.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, FileText, ImagePlus, LoaderCircle, Music2, Sparkles, X } from 'lucide-react';
import { cancelRenderJob, getAISettings, getJobStatus, listMediaFolders, listPhotos, photoThumbUrl, requestJson, uploadMedia, uploadVideoAudio, type AISettings, type Project } from '../api/client';
import { t } from '../i18n';
import { fillScenes, picturesWanted, readSongLyrics, scenesToPlan, songTitle, toMake, trust, type Heard, type Plan, type Rest } from '../timeline/song-video';
import type { Photo } from '../types/photo';
import { openAISettings, useAISettingsSaved } from './AISettings';
import Dialog from './Dialog';
import KanaaSelect from './KanaaSelect';
import { rememberedBuild } from './LyricBuildOptions';
import { phaseText } from './TallVersion';
import './song-video.css';

const OPEN = 'kanaa:song-video', AI_KEY = 'kanaa-song-ai', LYRICS = '.lrc,.srt,.txt';
export function openSongVideo() { window.dispatchEvent(new Event(OPEN)); }

type Step = 'song' | 'feel' | 'pictures' | 'making';
type Song = { id: string; name: string; seconds: number };
type Status = { status?: string | null; progress: number; phase?: string | null; error?: string | null };
type Listening = { id: string; key: string; state: 'on' | 'done' | 'failed'; progress: number; phase: string; heard?: Heard; error?: string };
type Making = { id: string; name: string; state: 'on' | 'done' | 'failed' | 'stopped'; progress: number; phase: string; error?: string; project?: number };
type Credits = { song_by: string; music: string; singers: string; presented_by: string };

const FEELS = [['romantic', 'Romantic', 'Soft and warm'], ['energetic', 'Lively', 'Bold and bright'], ['calm', 'Calm', 'Slow and peaceful']] as const;
const SHAPES = [['landscape', 'Wide', 'YouTube and TV'], ['portrait', 'Tall', 'Shorts, Reels and status']] as const;
const WHO = [['couple', 'A couple'], ['woman', 'A woman'], ['man', 'A man'], ['group', 'A group'], ['nobody', 'Nobody, only places']] as const;
const WHERE = [['song', 'As the song says'], ['village', 'Village'], ['sea', 'Seaside'], ['hills', 'Hills'], ['garden', 'Garden'], ['temple', 'Temple'], ['town', 'Old town'], ['stage', 'Stage']] as const;
const CREDITS = [['song_by', 'Lyrics by'], ['music', 'Music by'], ['singers', 'Sung by'], ['presented_by', 'Presented by']] as const;
const post = <T,>(url: string, body: unknown) => requestJson<T>(url, { method: 'POST', body: JSON.stringify(body) });
const stateOf = (now: Status) => (now.status === 'done' ? 'done' : now.status === 'failed' ? 'failed' : now.status === 'cancelled' ? 'stopped' : 'on');

function Choice<T extends string>({ label, options, value, onChange, className = '' }: { label: string; options: readonly (readonly [T, string, string?])[]; value: T; onChange: (next: T) => void; className?: string }) {
  return <fieldset className={`song-choice ${className}`}><legend>{t(label)}</legend><div>{options.map(([id, name, about]) => <label key={id} className={value === id ? 'on' : ''}>
    <input type="radio" name={label} checked={value === id} onChange={() => onChange(id)}/><b>{t(name)}</b>{about && <small>{t(about)}</small>}</label>)}</div></fieldset>;
}

function PhotoPicker({ chosen, onChange, onProblem }: { chosen: number[]; onChange: (next: number[]) => void; onProblem: (text: string) => void }) {
  const [folders, setFolders] = useState<string[]>([]);
  const [folder, setFolder] = useState('');
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [adding, setAdding] = useState(false);
  const now = useRef(chosen);
  now.current = chosen;
  useEffect(() => { listMediaFolders().then((index) => setFolders(index.folders.map((each) => each.name))).catch(() => {}); }, []);
  useEffect(() => {
    let current = true;
    listPhotos({ media_type: 'image', limit: 60, folder: folder || undefined }).then((found) => { if (current) setPhotos(found.photos); }).catch((error: Error) => onProblem(error.message));
    return () => { current = false; };
  }, [folder, onProblem]);
  const add = async (files: File[]) => {
    setAdding(true);
    for (const file of files) try {
      const photo = await uploadMedia(file);
      setPhotos((all) => [photo, ...all.filter((each) => each.id !== photo.id)]);
      if (!now.current.includes(photo.id)) { now.current = [...now.current, photo.id]; onChange(now.current); }
    } catch (error) { onProblem((error as Error).message); }
    setAdding(false);
  };
  return <div className="song-photos">
    <div className="song-photo-bar"><label className="song-file"><input type="file" accept="image/*" multiple disabled={adding} onChange={(event) => { const files = [...event.target.files ?? []]; event.target.value = ''; void add(files); }}/>{adding ? <LoaderCircle className="spin" size={16}/> : <ImagePlus size={16}/>}{t('Add photos')}</label>
      {folders.length > 0 && <KanaaSelect aria-label={t('Folder')} value={folder} onChange={(event) => setFolder(event.target.value)}><option value="">{t('Newest pictures')}</option>{folders.map((name) => <option key={name} value={name}>{name}</option>)}</KanaaSelect>}</div>
    <div className="song-grid">{photos.map((photo) => { const at = chosen.indexOf(photo.id); return <button type="button" key={photo.id} aria-pressed={at >= 0} aria-label={photo.filename} onClick={() => onChange(at >= 0 ? chosen.filter((id) => id !== photo.id) : [...chosen, photo.id])}>
      <img src={photoThumbUrl(photo.id)} alt="" loading="lazy"/>{at >= 0 && <span>{at + 1}</span>}</button>; })}</div>
  </div>;
}

export function SongVideoHost({ onOpen }: { onOpen: (project: Project) => void }) {
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<Step>('song');
  const [song, setSong] = useState<Song | null>(null);
  const [name, setName] = useState('');
  const [words, setWords] = useState('');
  const [feel, setFeel] = useState<'romantic' | 'energetic' | 'calm'>('romantic');
  const [shape, setShape] = useState<'landscape' | 'portrait'>('landscape');
  const [credits, setCredits] = useState<Credits>({ song_by: '', music: '', singers: '', presented_by: '' });
  const [from, setFrom] = useState<'photos' | 'ai'>('photos');
  const [photos, setPhotos] = useState<number[]>([]);
  const [rest, setRest] = useState<Rest>('again');
  const [who, setWho] = useState<(typeof WHO)[number][0]>('couple');
  const [where, setWhere] = useState<(typeof WHERE)[number][0]>('song');
  const [settings, setSettings] = useState<AISettings | null>(null);
  const [askAI, setAskAI] = useState(false);
  const [listening, setListening] = useState<Listening | null>(null);
  const [making, setMaking] = useState<Making | null>(null);
  const [paid, setPaid] = useState<Record<number, number>>({});  // Pictures already made, by scene, when a try did not reach the end.
  const plan = useRef<{ key: string; plan: Plan } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  useAISettingsSaved(setSettings);

  useEffect(() => {
    const show = () => {
      setOpen(true); setProblem('');
      getAISettings().then((found) => { setSettings(found); const kept = localStorage.getItem(AI_KEY); setAskAI(found.text_configured && (kept ? kept === 'on' : found.local)); }).catch(() => setSettings(null));
      setCredits((now) => { if (Object.values(now).some(Boolean)) return now; const { song_by, music, singers, presented_by } = rememberedBuild(); return { song_by, music, singers, presented_by }; });
    };
    window.addEventListener(OPEN, show);
    return () => window.removeEventListener(OPEN, show);
  }, []);
  useEffect(() => {
    if (listening?.state !== 'on') return;
    const timer = setTimeout(async () => {
      try {
        const now = await getJobStatus(listening.id) as unknown as Status & { heard?: Heard };
        const state = stateOf(now);
        setListening((current) => (current?.id !== listening.id ? current : { ...current, state: state === 'stopped' ? 'failed' : state, progress: now.progress, heard: now.heard,
          phase: now.status === 'queued' ? 'Waiting for other work to finish…' : now.phase ?? '', error: state === 'stopped' ? 'The listening was stopped.' : now.error ?? undefined }));
      } catch { setListening((current) => (current?.id === listening.id ? { ...current } : current)); }  // One missed answer doesn't end it.
    }, 900);
    return () => clearTimeout(timer);
  }, [listening]);
  useEffect(() => {
    if (making?.state !== 'on') return;
    const timer = setTimeout(async () => {
      try {
        const now = await getJobStatus(making.id) as unknown as Status & { project_id?: number; pictures?: Record<number, number> };
        if (now.pictures) setPaid((before) => ({ ...before, ...now.pictures }));
        setMaking((current) => (current?.id !== making.id ? current : { ...current, state: stateOf(now), progress: now.progress, project: now.project_id, phase: now.status === 'queued' ? 'Waiting for another video to finish…' : now.phase ?? '', error: now.error ?? undefined }));
      } catch { setMaking((current) => (current?.id === making.id ? { ...current } : current)); }
    }, 900);
    return () => clearTimeout(timer);
  }, [making]);

  const close = useCallback(() => setOpen(false), []);
  const again = () => { setStep('song'); setSong(null); setName(''); setWords(''); setPhotos([]); setListening(null); setMaking(null); setPaid({}); plan.current = null; setProblem(''); };
  const takeSong = async (file: File) => {
    setBusy(true); setProblem('');
    try {
      const added = await uploadVideoAudio(file);
      setSong({ id: added.asset_id, name: file.name, seconds: added.duration }); setName(songTitle(file.name)); setPaid({});
      if (added.embedded_lyrics) setWords((now) => now.trim() ? now : added.embedded_lyrics!);
    } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  };
  const listen = async () => {
    if (!song) return;
    const key = JSON.stringify([song.id, words]);
    if (listening?.key === key && listening.state !== 'failed') { setStep('feel'); return; }
    setBusy(true); setProblem('');
    try {
      const { cues, lines } = readSongLyrics(words, song.seconds);
      if (!cues.length && !lines.length) throw new Error('Paste the words of the song first.');
      if (listening?.state === 'on') void cancelRenderJob(listening.id).catch(() => {});
      const { job_id } = await post<{ job_id: string }>('/api/song-video/listen', { asset_id: song.id, seconds: song.seconds, cues, lines });
      setListening({ id: job_id, key, state: 'on', progress: 0, phase: '' }); setPaid({}); plan.current = null; setStep('feel');
    } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  };
  const heard = listening?.state === 'done' ? listening.heard : undefined;
  let lineCount = 0;
  if (song) try { const read = readSongLyrics(words, song.seconds); lineCount = read.cues.length || read.lines.length; } catch { /* Said when they go on. */ }
  const wanted = song ? picturesWanted(song.seconds, heard?.cues.length ?? lineCount) : 0;
  const own = from === 'photos' ? photos : [];
  const useRest: Rest = from === 'ai' ? 'ai' : rest;
  const short = Math.max(0, wanted - own.length);
  const drawing = useRest === 'ai' && short > 0;
  const planKey = JSON.stringify([listening?.key, feel, shape, scenesToPlan(wanted, own.length, heard?.cues.length ?? 1), drawing && [who, where, askAI, own.length]]);
  const kept = drawing && plan.current?.key === planKey ? Object.keys(paid).filter((n) => Number(n) >= own.length && Number(n) < wanted).length : 0;
  const count = drawing ? short - kept : 0;
  const ready = Boolean(heard) && (from === 'ai' || own.length > 0) && (!drawing || Boolean(settings?.configured));

  const make = async () => {
    if (!song || !heard) return;
    setBusy(true); setProblem('');
    try {
      let made = paid;
      if (plan.current?.key !== planKey) {
        const next = await post<Plan>('/api/song-video/plan', { cues: heard.cues, seconds: song.seconds, feel, who, where, canvas: shape, use_ai: drawing && askAI, count: scenesToPlan(wanted, own.length, heard.cues.length) });
        plan.current = { key: planKey, plan: next }; made = {}; setPaid({});
      }
      const { bible, scenes: planned } = plan.current.plan, scenes = fillScenes(planned, own, useRest, made);
      // The number agreed to on the button; the backend refuses to make more.
      const remembered = rememberedBuild();
      const logo = remembered.logo_media_id ?? (await listPhotos({ folder: 'Brand', media_type: 'image', limit: 1 }).then((found) => found.photos[0]?.id).catch(() => undefined));
      const { job_id } = await post<{ job_id: string }>('/api/song-video/make', { name: name.trim(), asset_id: song.id, seconds: song.seconds, canvas: shape, cues: heard.cues, bible, scenes, pictures_to_make: Math.min(count, toMake(scenes)),
        build: { ...remembered, ...credits, look: feel, lyric_motion: 'plain', logo_media_id: logo ?? null, brand_intro: Boolean(remembered.brand_intro && logo) } });
      try { localStorage.setItem('kanaa-lyric-build', JSON.stringify({ ...remembered, ...credits, look: feel, logo_media_id: logo ?? null })); } catch { /* not remembered */ }
      setMaking({ id: job_id, name: name.trim(), state: 'on', progress: 0, phase: '' }); setStep('making');
    } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  };
  const see = async () => {
    if (!making?.project) return;
    try {
      if (await window.kanaaFlush?.() === false) { setProblem('Your latest edit could not be saved. Check the connection and try Back again.'); return; }
      onOpen(await requestJson<Project>(`/api/projects/${making.project}`));
      setOpen(false); again();
    } catch (error) { setProblem((error as Error).message); }
  };

  if (!open) {
    if (!making || making.state === 'on' || making.state === 'stopped') return null;
    return <div className="tall-ready song-ready" role="status">{making.state === 'done' ? <><CheckCircle2 size={17}/><span>{t('Your lyric video is ready')}</span></> : <span>{t('The lyric video could not be made.')}</span>}
      <button onClick={() => { if (making.state === 'done') void see(); else setOpen(true); }}>{t(making.state === 'done' ? 'Open it' : 'See why')}</button>
      <button className="tall-dismiss" aria-label={t('Dismiss')} onClick={again}><X size={15}/></button></div>;
  }
  const title = step !== 'making' ? 'Song to video' : making?.state === 'done' ? 'Your lyric video is ready' : making?.state === 'on' ? 'Making your lyric video' : 'Song to video';
  const steps: Step[] = ['song', 'feel', 'pictures'];
  const belief = heard && trust(heard);
  const check = belief === 'poor' ? <p className="tall-small">{t('This song was hard to follow, so many lines are placed by guess. Lyrics with times (LRC) come out much better.')}</p>
    : belief === 'check' ? <p className="tall-small">{heard!.unsure === 1 ? t('1 line was not clear. Check its timing when you review.') : t('{count} lines were not clear. Check their timing when you review.', { count: heard!.unsure })}</p> : null;
  const price = settings?.local ? 'Made on this Mac' : 'Paid, on your own account';
  const said = problem && <p role="alert" className="tall-problem">{t(problem)}</p>;
  return <Dialog title={t(title)} onClose={close} className="tall-version song-video">
    {step !== 'making' && <ol className="song-steps" aria-label={t('Step {n} of {total}', { n: steps.indexOf(step) + 1, total: 3 })}>{(['Your song', 'Its feel', 'Pictures'] as const).map((label, n) => <li key={label} aria-current={steps[n] === step ? 'step' : undefined} className={n < steps.indexOf(step) ? 'past' : ''}>{t(label)}</li>)}</ol>}
    {step === 'song' && <>
      <label className={`song-drop ${song ? 'has' : ''}`} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); const file = event.dataTransfer.files[0]; if (file && !busy) void takeSong(file); }}>
        <input type="file" accept="audio/*" aria-label={t('Choose a song')} disabled={busy} onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ''; if (file) void takeSong(file); }}/>
        {busy ? <LoaderCircle className="spin" size={20}/> : song ? <Check size={20}/> : <Music2 size={20}/>}<span><b>{song ? song.name : t('Choose a song')}</b><small>{song ? `${Math.floor(song.seconds / 60)}:${String(Math.floor(song.seconds % 60)).padStart(2, '0')} · ${t('Click to change')}` : t('Or drop it here')}</small></span></label>
      {song && <label className="release-name"><span>{t('Name of the song')}</span><input value={name} maxLength={100} onChange={(event) => setName(event.target.value)}/></label>}
      <div className="song-words"><div><label htmlFor="song-words">{t('The words')}</label><label className="song-file"><input type="file" accept={LYRICS} onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ''; if (file) void file.text().then(setWords).catch(() => setProblem('This file could not be read.')); }}/><FileText size={15}/>{t('Open a lyrics file')}</label></div>
        <textarea id="song-words" lang="ta" value={words} maxLength={30000} placeholder={t('Paste the words of the song, one line for each sung line')} onChange={(event) => setWords(event.target.value)}/></div>
      <p className="tall-small">{t('Words with times (LRC) are best. Without times, Kanaa listens and finds them.')}</p>
      {said}<button className="primary" disabled={busy || !song || !name.trim() || !words.trim()} onClick={() => { void listen(); }}>{t('Next')}</button></>}
    {step === 'feel' && <>
      <Choice label="How does it feel?" options={FEELS} value={feel} onChange={setFeel}/>
      <Choice label="What shape?" options={SHAPES} value={shape} onChange={setShape} className="shapes"/>
      <details className="song-credits"><summary>{t('Names in the credits')}<small>{Object.values(credits).filter(Boolean).join(' · ') || t('None yet')}</small></summary><div>{CREDITS.map(([id, label]) => <label key={id}><span>{t(label)}</span><input value={credits[id]} maxLength={120} onChange={(event) => setCredits((now) => ({ ...now, [id]: event.target.value }))}/></label>)}</div></details>
      {said}<div className="song-nav"><button className="secondary" onClick={() => setStep('song')}>{t('Back')}</button><button className="primary" onClick={() => { setProblem(''); setStep('pictures'); }}>{t('Next')}</button></div></>}
    {step === 'pictures' && <>
      <Choice label="Where do the pictures come from?" options={[['photos', 'My photos', 'No cost'], ['ai', 'AI pictures', settings?.configured ? price : 'Needs a key in AI settings']]} value={from} onChange={setFrom} className="shapes"/>
      {from === 'photos' && <PhotoPicker chosen={photos} onChange={setPhotos} onProblem={setProblem}/>}
      {from === 'photos' && own.length === 0 && <p className="tall-small">{t('Choose about {count} photos, in the order they should be shown. Fewer is fine.', { count: wanted })}</p>}
      {from === 'photos' && own.length > 0 && short > 0 && <Choice label={t('This song wants about {count} pictures. For the rest:', { count: wanted })} options={[['again', 'Show my photos again', 'No cost'], ['ai', short === 1 ? 'Let AI make 1' : t('Let AI make {count}', { count: short }), price]]} value={rest} onChange={setRest} className="shapes"/>}
      {drawing && <>
        <Choice label="Who is in them?" options={WHO} value={who} onChange={setWho} className="chips"/>
        <Choice label="Where are they?" options={WHERE} value={where} onChange={setWhere} className="chips"/>
        {settings?.text_configured && <label className="song-ai"><input type="checkbox" checked={askAI} onChange={(event) => { setAskAI(event.target.checked); localStorage.setItem(AI_KEY, event.target.checked ? 'on' : 'off'); }}/><span><b>{t('Let AI plan the scenes from the words')}</b><small>{t(settings.local ? 'On this Mac.' : 'The words of your song are sent to your AI provider.')}</small></span></label>}
        {settings && !settings.configured ? <div className="ai-connect song-connect"><span><b>{t('AI pictures are not set up')}</b><small>{t('They need a service and its key.')}</small></span><button type="button" className="secondary small" onClick={() => openAISettings()}>{t('Set up')}</button></div>
          : !settings?.local && <p className="song-cost"><Sparkles size={16}/><span>{count === 1 ? t('1 picture will be made and paid for on your AI account ({model}).', { model: settings?.model ?? '' }) : t('{count} pictures will be made and paid for on your AI account ({model}).', { count, model: settings?.model ?? '' })}</span></p>}</>}
      {listening?.state === 'failed' && <p role="alert" className="tall-problem">{t(listening.error ?? 'Kanaa could not listen to this song.')}</p>}
      {check}{said}
      <div className="song-nav">{listening?.state === 'on' && <div className="song-listening"><progress max={100} value={listening.progress} aria-label={t('Listening to your song')}/><p role="status" className="tall-small">{listening.phase ? phaseText(listening.phase) : t('Listening to your song')}</p></div>}
        <button className="secondary" onClick={() => setStep('feel')}>{t('Back')}</button>
        {listening?.state === 'failed' ? <button className="primary" onClick={() => { void listen(); }}>{t('Listen again')}</button>
          : <button className="primary" disabled={busy || !ready} onClick={() => { void make(); }}>{busy && <LoaderCircle className="spin" size={16}/>}{count === 0 ? t('Make my video') : count === 1 ? t('Make 1 picture and my video') : t('Make {count} pictures and my video', { count })}</button>}</div></>}
    {step === 'making' && making?.state === 'on' && <>
      <progress max={100} value={making.progress} aria-label={t(title)}/>
      <p role="status">{making.phase ? phaseText(making.phase) : t('Starting…')}</p>
      <p className="tall-small">{t('Usually 5 to 15 minutes. You can close this and keep working; Kanaa tells you when it is ready.')}</p>
      <button className="secondary" onClick={() => { void cancelRenderJob(making.id); }}>{t('Stop')}</button></>}
    {step === 'making' && making?.state === 'done' && <>
      <p>{t('“{name}” is in Projects. Look through it, change what you like, then export it.', { name: making.name })}</p>{check}{said}
      <button className="primary" onClick={() => { void see(); }}>{t('Open it')}</button></>}
    {step === 'making' && (making?.state === 'failed' || making?.state === 'stopped') && <>
      <p role="alert" className={making.state === 'failed' ? 'tall-problem' : ''}>{t(making.state === 'failed' ? making.error ?? 'That did not work.' : 'Stopped.')}</p>
      {Object.keys(paid).length > 0 && <p className="tall-small">{t('The pictures already made are kept, so trying again makes only the rest.')}</p>}
      <button className="primary" onClick={() => { setProblem(''); setStep('pictures'); }}>{t('Try again')}</button></>}
  </Dialog>;
}
