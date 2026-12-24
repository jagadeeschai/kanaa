/**
 * Song to video: a song and its lyrics, a few choices, and Kanaa makes the whole lyric video (backend
 * app/api/song_video_routes.py, app/services/song_video_service.py). Three short steps; the listening starts as soon as
 * the first is done, so it is usually over by the last. The host lives in App: the making goes on with the window closed.
 * AI pictures cost the person money, so their number stands on the button that makes them, and nothing is asked for before
 * it. They are looked at before the video is built, and only the ones turned down are made again. The video can be made in
 * the style of one the person has finished, or of a style they saved (backend app/services/song_style_service.py).
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, FileText, ListMusic, LoaderCircle, Music2, X } from 'lucide-react';
import { cancelRenderJob, getAISettings, getJobStatus, photoThumbUrl, requestJson, uploadVideoAudio, type AISettings, type Project } from '../api/client';
import { t } from '../i18n';
import { afterLook, fillScenes, picturesWanted, readSongLyrics, scenesToPlan, songTitle, toMake, trust, type Heard, type Like, type Plan, type Rest, type SceneToMake } from '../timeline/song-video';
import { useAISettingsSaved } from './AISettings';
import Dialog from './Dialog';
import { rememberedBuild } from './LyricBuildOptions';
import { openSeveralSongs } from './SeveralSongs';
import { AIPictures, askedAI, buildChoices, Choice, Cost, CreditNames, FEELS, Looking, LYRICS, PhotoPicker, post, SHAPES, stateOf, styleOf, StylePicker, type Credits, type Feel, type Shape, type Status, type Where, type Who } from './song-parts';
import { phaseText } from './TallVersion';
import './song-video.css';
import './several-songs.css';

const OPEN = 'kanaa:song-video';
/** `like`: the video whose style the new one takes. */
export function openSongVideo(like?: { id: number }) { window.dispatchEvent(new CustomEvent<number | undefined>(OPEN, { detail: like?.id })); }

type Step = 'song' | 'feel' | 'pictures' | 'look' | 'making';
type Song = { id: string; name: string; seconds: number };
type Listening = { id: string; key: string; state: 'on' | 'done' | 'failed'; progress: number; phase: string; heard?: Heard; error?: string };
type Making = { id: string; name: string; state: 'on' | 'done' | 'failed' | 'stopped'; progress: number; phase: string; error?: string; project?: number };
type Drawing = { id: string; state: 'on' | 'done' | 'failed' | 'stopped'; progress: number; phase: string; error?: string };

export function SongVideoHost({ onOpen }: { onOpen: (project: Project) => void }) {
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<Step>('song');
  const [song, setSong] = useState<Song | null>(null);
  const [name, setName] = useState('');
  const [words, setWords] = useState('');
  const [feel, setFeel] = useState<Feel>('romantic');
  const [like, setLike] = useState<Like | null>(null);  // Its style, in place of a feel.
  const [shape, setShape] = useState<Shape>('landscape');
  const [credits, setCredits] = useState<Credits>({ song_by: '', music: '', singers: '', presented_by: '' });
  const [from, setFrom] = useState<'photos' | 'ai'>('photos');
  const [photos, setPhotos] = useState<number[]>([]);
  const [rest, setRest] = useState<Rest>('again');
  const [who, setWho] = useState<Who>('couple');
  const [where, setWhere] = useState<Where>('song');
  const [settings, setSettings] = useState<AISettings | null>(null);
  const [askAI, setAskAI] = useState(false);
  const [listening, setListening] = useState<Listening | null>(null);
  const [making, setMaking] = useState<Making | null>(null);
  const [drawing, setDrawing] = useState<Drawing | null>(null);  // The pictures being made.
  const [swapped, setSwapped] = useState<Record<number, number>>({});  // The person's own photo in place of a picture, by scene.
  const [again, setAgain] = useState<Record<number, string>>({});  // The pictures turned down, and what they should show.
  const [paid, setPaid] = useState<Record<number, number>>({});  // Pictures already made, by scene, when a try did not reach the end.
  const latest = useRef<{ making: Making | null; startOver: () => void }>({ making: null, startOver: () => {} });
  const plan = useRef<{ key: string; plan: Plan } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  useAISettingsSaved(setSettings);

  useEffect(() => {
    const show = (event: Event) => {
      setOpen(true); setProblem('');
      const wanted = (event as CustomEvent<number | undefined>).detail, now = latest.current;
      if (wanted && now.making && now.making.state !== 'on') now.startOver();
      if (wanted && now.making?.state !== 'on') styleOf(wanted).then(setLike).catch((error: Error) => setProblem(error.message));
      getAISettings().then((found) => { setSettings(found); setAskAI(askedAI(found)); }).catch(() => setSettings(null));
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

  useEffect(() => {
    if (drawing?.state !== 'on') return;
    const timer = setTimeout(async () => {
      try {
        const now = await getJobStatus(drawing.id) as unknown as Status & { pictures?: Record<number, number> };
        if (now.pictures) { setPaid((before) => ({ ...before, ...now.pictures })); setAgain((before) => Object.fromEntries(Object.entries(before).filter(([n]) => now.pictures![Number(n)] === undefined || now.pictures![Number(n)] === paid[Number(n)]))); }
        setDrawing((current) => (current?.id !== drawing.id ? current : { ...current, state: stateOf(now), progress: now.progress, phase: now.status === 'queued' ? 'Waiting for another video to finish…' : now.phase ?? '', error: now.error ?? undefined }));
      } catch { setDrawing((current) => (current?.id === drawing.id ? { ...current } : current)); }
    }, 900);
    return () => clearTimeout(timer);
  }, [drawing, paid]);

  const close = useCallback(() => setOpen(false), []);
  const fresh = () => { setPaid({}); setSwapped({}); setAgain({}); plan.current = null; };  // Another song: none of its pictures are right.
  const startOver = () => { setStep('song'); setSong(null); setName(''); setWords(''); setPhotos([]); setListening(null); setMaking(null); setDrawing(null); setLike(null); fresh(); setProblem(''); };
  latest.current = { making, startOver };
  const takeSong = async (file: File) => {
    setBusy(true); setProblem('');
    try {
      const added = await uploadVideoAudio(file);
      setSong({ id: added.asset_id, name: file.name, seconds: added.duration }); setName(songTitle(file.name)); fresh();
      if (added.embedded_lyrics) setWords((now) => now.trim() ? now : added.embedded_lyrics!);
    } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  };
  const several = (files: File[] = []) => { setOpen(false); openSeveralSongs(files); };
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
      setListening({ id: job_id, key, state: 'on', progress: 0, phase: '' }); fresh(); setStep('feel');
    } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  };
  const heard = listening?.state === 'done' ? listening.heard : undefined;
  let lineCount = 0;
  if (song) try { const read = readSongLyrics(words, song.seconds); lineCount = read.cues.length || read.lines.length; } catch { /* Said when they go on. */ }
  const wanted = song ? picturesWanted(song.seconds, heard?.cues.length ?? lineCount) : 0;
  const own = from === 'photos' ? photos : [];
  const useRest: Rest = from === 'ai' ? 'ai' : rest;
  const short = Math.max(0, wanted - own.length);
  const withAI = useRest === 'ai' && short > 0, mood = like?.style.mood ?? feel;
  const planKey = JSON.stringify([listening?.key, mood, shape, scenesToPlan(wanted, own.length, heard?.cues.length ?? 1), withAI && [who, where, askAI, own.length]]);
  const kept = withAI && plan.current?.key === planKey ? Object.keys(paid).filter((n) => Number(n) >= own.length && Number(n) < wanted).length : 0;
  const count = withAI ? short - kept : 0;
  const ready = Boolean(heard) && (from === 'ai' || own.length > 0) && (!withAI || Boolean(settings?.configured));

  const planned = plan.current?.plan;
  const scenes = planned ? fillScenes(planned.scenes, own, useRest, paid) : [];
  const looked = afterLook(scenes, swapped, again), missing = toMake(looked);

  /** On from the pictures step: their own photos go straight into the video, AI pictures are made and looked at first. */
  const onward = async () => {
    if (!song || !heard) return;
    setBusy(true); setProblem('');
    try {
      let made = paid;
      if (plan.current?.key !== planKey) {
        const next = await post<Plan>('/api/song-video/plan', { cues: heard.cues, seconds: song.seconds, feel: mood, who, where, canvas: shape, use_ai: withAI && askAI, count: scenesToPlan(wanted, own.length, heard.cues.length) });
        plan.current = { key: planKey, plan: next }; made = {}; setPaid({}); setSwapped({}); setAgain({});
      }
      const filled = fillScenes(plan.current.plan.scenes, own, useRest, made);
      if (!withAI) await build(filled);
      else if (count) await draw(filled, count);
      else setStep('look');
    } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  };
  /** `agreed`: the number on the button; the backend refuses to make more. */
  const draw = async (wantedScenes: SceneToMake[], agreed: number) => {
    const { job_id } = await post<{ job_id: string }>('/api/song-video/pictures', { name: name.trim(), canvas: shape, scenes: wantedScenes, bible: plan.current!.plan.bible, pictures_to_make: Math.min(agreed, toMake(wantedScenes)) });
    setDrawing({ id: job_id, state: 'on', progress: 0, phase: '' }); setStep('look');
  };
  const drawAgain = async () => { setBusy(true); setProblem(''); try {
    await draw(looked, missing);
    for (const n of Object.keys(again)) plan.current!.plan.scenes[Number(n)].visual = looked[Number(n)].visual;  // Their own words for it stay, should it be turned down again.
  } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); } };
  const make = async () => { setBusy(true); setProblem(''); try { await build(looked); } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); } };
  const build = async (ready: SceneToMake[]) => {
    if (!song || !heard) return;
    const { job_id } = await post<{ job_id: string }>('/api/song-video/make', { name: name.trim(), asset_id: song.id, seconds: song.seconds, canvas: shape, cues: heard.cues, scenes: ready, like: like?.from ?? null, build: await buildChoices(credits, mood) });
    setMaking({ id: job_id, name: name.trim(), state: 'on', progress: 0, phase: '' }); setStep('making');
  };
  const see = async () => {
    if (!making?.project) return;
    try {
      if (await window.kanaaFlush?.() === false) { setProblem('Your latest edit could not be saved. Check the connection and try Back again.'); return; }
      onOpen(await requestJson<Project>(`/api/projects/${making.project}`));
      setOpen(false); startOver();
    } catch (error) { setProblem((error as Error).message); }
  };

  if (!open) {
    if (step === 'look' && (drawing?.state === 'done' || drawing?.state === 'failed')) return <div className="tall-ready song-ready" role="status">{drawing.state === 'done' && <CheckCircle2 size={17}/>}<span>{t(drawing.state === 'done' ? 'Your pictures are ready to look at' : 'Some pictures could not be made.')}</span>
      <button onClick={() => setOpen(true)}>{t(drawing.state === 'done' ? 'Look at them' : 'See why')}</button></div>;
    if (!making || making.state === 'on' || making.state === 'stopped') return null;
    return <div className="tall-ready song-ready" role="status">{making.state === 'done' ? <><CheckCircle2 size={17}/><span>{t('Your lyric video is ready')}</span></> : <span>{t('The lyric video could not be made.')}</span>}
      <button onClick={() => { if (making.state === 'done') void see(); else setOpen(true); }}>{t(making.state === 'done' ? 'Open it' : 'See why')}</button>
      <button className="tall-dismiss" aria-label={t('Dismiss')} onClick={startOver}><X size={15}/></button></div>;
  }
  const title = step === 'look' ? drawing?.state === 'on' ? 'Making the pictures' : 'Look at the pictures' : step !== 'making' ? 'Song to video' : making?.state === 'done' ? 'Your lyric video is ready' : making?.state === 'on' ? 'Making your lyric video' : 'Song to video';
  const steps: Step[] = ['song', 'feel', 'pictures'], place = step === 'look' ? 2 : steps.indexOf(step);
  const belief = heard && trust(heard);
  const check = belief === 'poor' ? <p className="tall-small">{t('This song was hard to follow, so many lines are placed by guess. Lyrics with times (LRC) come out much better.')}</p>
    : belief === 'check' ? <p className="tall-small">{heard!.unsure === 1 ? t('1 line was not clear. Open the video and Kanaa asks you about it.') : t('{count} lines were not clear. Open the video and Kanaa asks you about each.', { count: heard!.unsure })}</p> : null;
  const price = settings?.local ? 'Made on this Mac' : 'Paid, on your own account';
  const said = problem && <p role="alert" className="tall-problem">{t(problem)}</p>;
  return <Dialog title={t(title)} onClose={close} className={`tall-version song-video ${step === 'look' && drawing?.state !== 'on' ? 'wide' : ''}`}>
    {step !== 'making' && <ol className="song-steps" aria-label={t('Step {n} of {total}', { n: place + 1, total: 3 })}>{(['Your song', 'Its feel', 'Pictures'] as const).map((label, n) => <li key={label} aria-current={n === place ? 'step' : undefined} className={n < place ? 'past' : ''}>{t(label)}</li>)}</ol>}
    {step === 'song' && <>
      {!song && !like && <button type="button" className="song-several" onClick={() => several()}><ListMusic size={18}/><span><b>{t('Several songs')}</b><small>{t('A whole album, made one after another')}</small></span></button>}
      {like && <div className="song-like">{like.media_id && <img src={photoThumbUrl(like.media_id)} alt=""/>}<span><small>{t('In the style of')}</small><b>{like.name}</b></span><button type="button" aria-label={t('Not in this style')} onClick={() => setLike(null)}><X size={15}/></button></div>}
      <label className={`song-drop ${song ? 'has' : ''}`} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); const files = [...event.dataTransfer.files]; if (busy || !files.length) return; if (files.length > 1) several(files); else void takeSong(files[0]); }}>
        <input type="file" accept="audio/*" aria-label={t('Choose a song')} disabled={busy} onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ''; if (file) void takeSong(file); }}/>
        {busy ? <LoaderCircle className="spin" size={20}/> : song ? <Check size={20}/> : <Music2 size={20}/>}<span><b>{song ? song.name : t('Choose a song')}</b><small>{song ? `${Math.floor(song.seconds / 60)}:${String(Math.floor(song.seconds % 60)).padStart(2, '0')} · ${t('Click to change')}` : t('Or drop it here')}</small></span></label>
      {song && <label className="release-name"><span>{t('Name of the song')}</span><input value={name} maxLength={100} onChange={(event) => setName(event.target.value)}/></label>}
      <div className="song-words"><div><label htmlFor="song-words">{t('The words')}</label><label className="song-file"><input type="file" accept={LYRICS} onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ''; if (file) void file.text().then(setWords).catch(() => setProblem('This file could not be read.')); }}/><FileText size={15}/>{t('Open a lyrics file')}</label></div>
        <textarea id="song-words" lang="ta" value={words} maxLength={30000} placeholder={t('Paste the words of the song, one line for each sung line')} onChange={(event) => setWords(event.target.value)}/></div>
      <p className="tall-small">{t('Words with times (LRC) are best. Without times, Kanaa listens and finds them.')}</p>
      {said}<button className="primary" disabled={busy || !song || !name.trim() || !words.trim()} onClick={() => { void listen(); }}>{t('Next')}</button></>}
    {step === 'feel' && <>
      <Choice label="How does it feel?" options={FEELS} value={like ? null : feel} onChange={(next) => { setFeel(next); setLike(null); }}/>
      <StylePicker like={like} onChange={setLike} onProblem={setProblem}/>
      <Choice label="What shape?" options={SHAPES} value={shape} onChange={setShape} className="shapes"/>
      <CreditNames credits={credits} onChange={setCredits}/>
      {said}<div className="song-nav"><button className="secondary" onClick={() => setStep('song')}>{t('Back')}</button><button className="primary" onClick={() => { setProblem(''); setStep('pictures'); }}>{t('Next')}</button></div></>}
    {step === 'pictures' && <>
      <Choice label="Where do the pictures come from?" options={[['photos', 'My photos', 'No cost'], ['ai', 'AI pictures', settings?.configured ? price : 'Needs a key in AI settings']]} value={from} onChange={setFrom} className="shapes"/>
      {from === 'photos' && <PhotoPicker chosen={photos} onChange={setPhotos} onProblem={setProblem}/>}
      {from === 'photos' && own.length === 0 && <p className="tall-small">{t('Choose about {count} photos, in the order they should be shown. Fewer is fine.', { count: wanted })}</p>}
      {from === 'photos' && own.length > 0 && short > 0 && <Choice label={t('This song wants about {count} pictures. For the rest:', { count: wanted })} options={[['again', 'Show my photos again', 'No cost'], ['ai', short === 1 ? 'Let AI make 1' : t('Let AI make {count}', { count: short }), price]]} value={rest} onChange={setRest} className="shapes"/>}
      {withAI && <AIPictures {...{ settings, who, where, askAI, count }} onWho={setWho} onWhere={setWhere} onAskAI={setAskAI}/>}
      {listening?.state === 'failed' && <p role="alert" className="tall-problem">{t(listening.error ?? 'Kanaa could not listen to this song.')}</p>}
      {check}{said}
      <div className="song-nav">{listening?.state === 'on' && <div className="song-listening"><progress max={100} value={listening.progress} aria-label={t('Listening to your song')}/><p role="status" className="tall-small">{listening.phase ? phaseText(listening.phase) : t('Listening to your song')}</p></div>}
        <button className="secondary" onClick={() => setStep('feel')}>{t('Back')}</button>
        {listening?.state === 'failed' ? <button className="primary" onClick={() => { void listen(); }}>{t('Listen again')}</button>
          : <button className="primary" disabled={busy || !ready} onClick={() => { void onward(); }}>{busy && <LoaderCircle className="spin" size={16}/>}{!withAI ? t('Make my video') : count === 0 ? t('Look at the pictures') : count === 1 ? t('Make 1 picture') : t('Make {count} pictures', { count })}</button>}</div></>}
    {step === 'look' && drawing?.state === 'on' && <>
      <progress max={100} value={drawing.progress} aria-label={t(title)}/>
      <p role="status">{drawing.phase ? phaseText(drawing.phase) : t('Starting…')}</p>
      <p className="tall-small">{t('About a minute each, three at a time. You can close this and keep working; Kanaa tells you when they are ready.')}</p>
      <button className="secondary" onClick={() => { void cancelRenderJob(drawing.id); }}>{t('Stop')}</button></>}
    {step === 'look' && drawing?.state !== 'on' && planned && <>
      {drawing?.state === 'failed' && <p role="alert" className="tall-problem">{t(drawing.error ?? 'That did not work.')}</p>}
      <p className="tall-small">{t('Each picture with the words it is shown with. Only the ones you turn down are made again.')}</p>
      <Looking scenes={scenes.map((scene, n) => (swapped[n] !== undefined ? { ...scene, media_id: swapped[n], drawn: false } : scene))} words={planned.scenes.map((scene) => scene.lines)} again={again} onAgain={setAgain} onBusy={setBusy} onProblem={setProblem}
        onSwap={(n, media) => { setSwapped((now) => ({ ...now, [n]: media })); setAgain(({ [n]: _gone, ...others }) => others); }}/>
      {missing > 0 && <Cost count={missing} settings={settings}/>}{said}
      <div className="song-nav"><button className="secondary" onClick={() => setStep('pictures')}>{t('Back')}</button>
        <button className="primary" disabled={busy} onClick={() => { void (missing ? drawAgain() : make()); }}>{busy && <LoaderCircle className="spin" size={16}/>}{missing === 0 ? t('Make my video') : missing === 1 ? t('Make 1 picture') : t('Make {count} pictures', { count: missing })}</button></div></>}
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
      {Object.keys(paid).length > 0 && <p className="tall-small">{t('Your pictures are kept.')}</p>}
      <button className="primary" onClick={() => { setProblem(''); setStep(withAI ? 'look' : 'pictures'); }}>{t('Try again')}</button></>}
  </Dialog>;
}
