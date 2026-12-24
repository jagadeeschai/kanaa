/**
 * Several songs overnight: songs and their words dropped in together, one set of choices, and Kanaa makes a lyric video
 * of each (backend app/services/song_batch_service.py keeps the list and does the work, so closing this window or Kanaa
 * loses nothing). AI pictures are counted over all the songs before any is paid for, and looked at in one sitting, a song
 * at a time, before any video is built. The host lives in App. The parts come from Song to video (song-parts.tsx).
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, CircleAlert, Clock, FileText, Image as ImageIcon, ListMusic, LoaderCircle, PenLine, RotateCcw, X } from 'lucide-react';
import { getAISettings, requestJson, uploadVideoAudio, type AISettings, type Project } from '../api/client';
import { t } from '../i18n';
import { allPictures, countOf, isLyricsFile, leftToMake, matchWords, MOST_SONGS, picturesFor, songBody, space, turnedDown, wordsOf, type Batch, type BatchSong, type DraftSong, type Look, type Room } from '../timeline/several-songs';
import { songTitle, type Like, type StyleList } from '../timeline/song-video';
import { useAISettingsSaved } from './AISettings';
import Dialog from './Dialog';
import FileButton from './FileButton';
import KanaaSelect from './KanaaSelect';
import { rememberedBuild } from './LyricBuildOptions';
import { AIPictures, askedAI, buildChoices, Choice, Cost, CreditNames, CREDITS, FEELS, Looking, LYRICS, PhotoPicker, post, SHAPES, StylePicker, type Credits, type Feel, type Shape, type Where, type Who } from './song-parts';
import { phaseText } from './TallVersion';
import './song-video.css';
import './several-songs.css';

const OPEN = 'kanaa:several-songs', SEEN = 'kanaa-songs-seen';
const NOTHING: Look = { swapped: {}, again: {} };
export function openSeveralSongs(files: File[] = []) { window.dispatchEvent(new CustomEvent<File[]>(OPEN, { detail: files })); }

type Step = 'songs' | 'feel' | 'pictures';
const minutes = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;

/** One song of the list: its name, whether its words are here, and where to put them. */
function SongRow({ song, onChange, onRemove, onProblem }: { song: DraftSong; onChange: (next: Partial<DraftSong>) => void; onRemove: () => void; onProblem: (text: string) => void }) {
  const [writing, setWriting] = useState(false);
  const words = wordsOf(song);
  return <li className={words ? 'ok' : ''}>
    <span className="songs-mark">{words ? <Check size={16}/> : <CircleAlert size={16}/>}</span>
    <div><input value={song.name} maxLength={100} aria-label={t('Name of the song')} onChange={(event) => onChange({ name: event.target.value })}/>
      <small>{minutes(song.seconds)} · {!words ? t('Needs its words') : words.timed ? t('{count} lines, with times', { count: words.lines }) : t('{count} lines. Kanaa will find their times', { count: words.lines })}</small></div>
    <button type="button" className="songs-words" aria-expanded={writing} aria-label={`${t('The words')}: ${song.name}`} onClick={() => setWriting((now) => !now)}><PenLine size={14}/>{t('The words')}</button>
    <button type="button" className="songs-gone" aria-label={`${t('Take out')}: ${song.name}`} title={t('Take out')} onClick={onRemove}><X size={15}/></button>
    {writing && <div className="songs-writing"><textarea lang="ta" aria-label={`${t('The words of')} ${song.name}`} value={song.words} maxLength={30000} placeholder={t('Paste the words of the song, one line for each sung line')} onChange={(event) => onChange({ words: event.target.value })}/>
      <FileButton label={t('Open a lyrics file')} name={`${t('Open a lyrics file')}: ${song.name}`} accept={LYRICS} icon={<FileText size={15}/>} onFile={(file) => { void file.text().then((text) => onChange({ words: text })).catch(() => onProblem('This file could not be read.')); }}/></div>}
  </li>;
}

/** A song that should not be like the others: its own style, and its own names in the credits. */
function OneDifferent({ songs, shared, onChange }: { songs: DraftSong[]; shared: Credits; onChange: (key: string, next: Partial<DraftSong>) => void }) {
  const [list, setList] = useState<StyleList | null>(null);
  const different = songs.filter((song) => song.own || Object.values(song.credits).some(Boolean)).length;
  return <details className="song-credits songs-different" onToggle={(event) => { if (event.currentTarget.open && !list) requestJson<StyleList>('/api/song-styles').then(setList).catch(() => setList({ saved: [], videos: [] })); }}>
    <summary>{t('Something different for one song')}<small>{different ? t(different === 1 ? '1 song has its own' : '{count} songs have their own', { count: different }) : t('Its own style, or another singer')}</small></summary>
    <div>{songs.map((song) => <details key={song.key}><summary>{song.name}</summary><div>
      <label><span>{t('Its style')}</span><KanaaSelect aria-label={`${t('Its style')}: ${song.name}`} value={song.own} searchable onChange={(event) => onChange(song.key, { own: event.target.value })}>
        {[<option key="" value="">{t('Same as the others')}</option>, ...FEELS.map(([id, name]) => <option key={id} value={id}>{t(name)}</option>),
          ...(list?.saved ?? []).map((each) => <option key={each.id} value={`style:${each.id}`}>{each.name}</option>), ...(list?.videos ?? []).map((each) => <option key={each.id} value={`video:${each.id}`}>{each.name}</option>)]}</KanaaSelect></label>
      {CREDITS.map(([id, label]) => <label key={id}><span>{t(label)}</span><input value={song.credits[id] ?? ''} placeholder={shared[id]} maxLength={120} onChange={(event) => onChange(song.key, { credits: { ...song.credits, [id]: event.target.value } })}/></label>)}</div></details>)}</div></details>;
}

const STEPS: Record<string, string> = { listen: 'Listening to your song', plan: 'Planning the scenes', pictures: 'Making the pictures', make: 'Making your lyric video' };
function Progress({ songs, onOpen }: { songs: BatchSong[]; onOpen: (song: BatchSong) => void }) {
  return <ul className="songs-list songs-progress">{songs.map((song) => <li key={song.id} className={song.state}>
    <span className="songs-mark">{song.state === 'working' ? <LoaderCircle className="spin" size={16}/> : song.state === 'done' ? <Check size={16}/> : song.state === 'ready' ? <ImageIcon size={16}/> : song.state === 'waiting' ? <Clock size={16}/> : <CircleAlert size={16}/>}</span>
    <div><b>{song.name}</b><small>{song.state === 'working' ? (song.phase ? phaseText(song.phase) : t(STEPS[song.step ?? 'listen'])) : song.state === 'done' ? (song.unsure ? t(song.unsure === 1 ? 'Ready to review. 1 line to check' : 'Ready to review. {count} lines to check', { count: song.unsure }) : t('Ready to review'))
      : song.state === 'ready' ? t('Its pictures are ready') : song.state === 'waiting' ? t('Waiting') : song.note ? t(song.note) : t('Stopped.')}</small>
      {song.state === 'working' && <progress max={100} value={song.progress} aria-label={song.name}/>}</div>
    {song.state === 'done' && <button type="button" className="secondary small" aria-label={`${t('Open it')}: ${song.name}`} onClick={() => onOpen(song)}>{t('Open it')}</button>}
  </li>)}</ul>;
}

export function SeveralSongsHost({ onOpen }: { onOpen: (project: Project) => void }) {
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<Step>('songs');
  const [songs, setSongs] = useState<DraftSong[]>([]);
  const [adding, setAdding] = useState('');  // The file on its way in.
  const [feel, setFeel] = useState<Feel>('romantic');
  const [like, setLike] = useState<Like | null>(null);
  const [shape, setShape] = useState<Shape>('landscape');
  const [credits, setCredits] = useState<Credits>({ song_by: '', music: '', singers: '', presented_by: '' });
  const [from, setFrom] = useState<'photos' | 'ai'>('ai');
  const [picking, setPicking] = useState('');  // The song whose photos are being chosen.
  const [who, setWho] = useState<Who>('couple');
  const [where, setWhere] = useState<Where>('song');
  const [settings, setSettings] = useState<AISettings | null>(null);
  const [askAI, setAskAI] = useState(false);
  const [batch, setBatch] = useState<Batch | null>(null);
  const [room, setRoom] = useState<Room | null>(null);
  const [looks, setLooks] = useState<Record<string, Look>>({});
  const [at, setAt] = useState('');  // The song being looked at.
  const [seen, setSeen] = useState<string[]>([]);
  const [sure, setSure] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [noted, setNoted] = useState(() => localStorage.getItem(SEEN) ?? '');  // The news already dismissed or seen.
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const queue = useRef<Promise<void>>(Promise.resolve());
  const here = useRef(songs);
  here.current = songs;
  useAISettingsSaved(setSettings);

  const refresh = useCallback(async () => { const now = await requestJson<{ batch: Batch | null; room: Room }>('/api/song-batch'); setBatch(now.batch); setRoom(now.room); return now.batch; }, []);
  const change = (key: string, next: Partial<DraftSong>) => { here.current = here.current.map((song) => (song.key === key ? { ...song, ...next } : song)); setSongs(here.current); };
  /** Songs and lyric files in any mix: the songs come in one after another, then the words go to the songs of their names. */
  const add = useCallback((files: File[]) => {
    queue.current = queue.current.then(async () => {
      setProblem('');
      for (const file of files.filter((each) => !isLyricsFile(each.name))) {
        if (here.current.length >= MOST_SONGS) { setProblem('Choose between 1 and 20 songs.'); break; }
        setAdding(file.name);
        try {
          const added = await uploadVideoAudio(file);
          here.current = [...here.current, { key: `${added.asset_id}-${here.current.length}-${file.name}`, file: file.name, name: songTitle(file.name) || file.name.slice(0, 100), asset: added.asset_id, seconds: added.duration, words: added.embedded_lyrics ?? '', own: '', credits: {}, photos: [] }];
          setSongs(here.current);
        } catch (error) { setProblem((error as Error).message); }
      }
      setAdding('');
      const texts = await Promise.all(files.filter((each) => isLyricsFile(each.name)).map(async (file) => ({ file: file.name, text: await file.text() })));
      if (!texts.length) return;
      const { words, left } = matchWords(here.current, texts);
      here.current = here.current.map((song) => (words[song.key] !== undefined ? { ...song, words: words[song.key] } : song));
      setSongs(here.current);
      if (left.length) setProblem(t('No song has the same name as: {names}. Open it from the song it belongs to.', { names: left.join(', ') }));
    }).catch(() => { setAdding(''); setProblem('This file could not be read.'); });
  }, []);

  useEffect(() => { refresh().catch(() => {}); }, [refresh]);
  useEffect(() => {
    const show = (event: Event) => {
      setOpen(true); setProblem(''); setSure(false);
      refresh().catch((error: Error) => setProblem(error.message));
      getAISettings().then((found) => { setSettings(found); setAskAI(askedAI(found)); if (!found.configured) setFrom('photos'); }).catch(() => setSettings(null));
      setCredits((now) => { if (Object.values(now).some(Boolean)) return now; const { song_by, music, singers, presented_by } = rememberedBuild(); return { song_by, music, singers, presented_by }; });
      const files = (event as CustomEvent<File[]>).detail;
      if (files?.length) add(files);
    };
    window.addEventListener(OPEN, show);
    return () => window.removeEventListener(OPEN, show);
  }, [add, refresh]);
  useEffect(() => {
    if (batch?.state !== 'working') { setStopping(false); return; }
    const timer = setTimeout(() => { refresh().catch(() => setBatch((now) => now && { ...now })); }, open ? 1500 : 5000);  // One missed answer doesn't end it.
    return () => clearTimeout(timer);
  }, [batch, open, refresh]);

  const news = batch && batch.state !== 'working' ? `${batch.id}-${batch.state}-${countOf(batch, 'done')}` : '';
  const note = useCallback((what: string) => {
    setNoted(what);
    if (what.includes('-look-')) return;  // Waiting for the person: said again each time Kanaa opens, until it is done.
    try { localStorage.setItem(SEEN, what); } catch { /* shown again next time */ }
  }, []);
  useEffect(() => { if (open && news) note(news); }, [open, news, note]);
  const close = useCallback(() => setOpen(false), []);
  const run = async (work: () => Promise<void>) => { setBusy(true); setProblem(''); try { await work(); } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); } };

  const withAI = from === 'ai', count = withAI ? allPictures(songs) : 0;
  const takes = room && songs.length ? space(songs, room) : null;
  const complete = songs.length > 0 && !adding && songs.every((song) => song.name.trim() && wordsOf(song));
  const ready = complete && (withAI ? Boolean(settings?.configured) : songs.every((song) => song.photos.length)) && takes?.fits !== false;
  const start = () => run(async () => {
    const mood = like?.style.mood ?? feel, shared = { feel: mood, like: like?.from ?? null };
    await post('/api/song-batch', { songs: songs.map((song) => songBody(song, shared)), ai: withAI, who, where, use_ai: withAI && askAI, canvas: shape, build: await buildChoices(credits, mood), pictures_to_make: count });
    await refresh();
    setSongs([]); setStep('songs'); setLike(null); setPicking(''); setLooks({}); setSeen([]); setAt('');
  });
  const waiting = batch?.state === 'look' ? batch.songs.filter((song) => song.state === 'ready') : [];
  const now = waiting.find((song) => song.id === at) ?? waiting[0];
  const next = waiting.find((song) => song.id !== now?.id && !seen.includes(song.id));
  const again = turnedDown(looks);
  const show = (song: BatchSong) => { setSeen((all) => [...new Set([...all, now!.id, song.id])]); setAt(song.id); document.querySelector('.several-songs')?.scrollTo?.(0, 0); };
  const goOn = () => run(async () => { await post('/api/song-batch/go-on', { looks, pictures_to_make: again });
    const changed = waiting.filter((song) => Object.keys(looks[song.id]?.again ?? {}).length).map((song) => song.id);  // Only these are to be looked at again.
    setSeen(waiting.map((song) => song.id).filter((id) => !changed.includes(id))); setAt(changed[0] ?? ''); setLooks({}); await refresh(); });
  const tryAgain = () => run(async () => { await post('/api/song-batch/try-again', { pictures_to_make: batch ? leftToMake(batch) : 0 }); await refresh(); });
  const stop = () => run(async () => { setStopping(true); await post('/api/song-batch/stop', {}); await refresh(); });
  const forget = () => run(async () => { await requestJson('/api/song-batch', { method: 'DELETE' }); setSure(false); setLooks({}); setSeen([]); setAt(''); await refresh(); });
  const openOne = (song: BatchSong) => run(async () => {
    if (await window.kanaaFlush?.() === false) throw new Error('Your latest edit could not be saved. Check the connection and try Back again.');
    onOpen(await requestJson<Project>(`/api/projects/${song.project_id}`)); setOpen(false);
  });

  if (!open) {
    if (!batch || !news || news === noted) return null;
    const done = countOf(batch, 'done');
    return <div className="tall-ready songs-ready" role="status">{(batch.state === 'look' || done > 0) && <CheckCircle2 size={17}/>}<span>{batch.state === 'look' ? t('The pictures of your songs are ready to look at') : done ? t(done === 1 ? '1 lyric video is ready' : '{count} lyric videos are ready', { count: done }) : t('Your songs are not finished.')}</span>
      <button onClick={() => openSeveralSongs()}>{t(batch.state === 'look' ? 'Look at them' : done ? 'See them' : 'See why')}</button>
      <button className="tall-dismiss" aria-label={t('Dismiss')} onClick={() => note(news)}><X size={15}/></button></div>;
  }
  const steps: Step[] = ['songs', 'feel', 'pictures'], place = steps.indexOf(step);
  const said = problem && <p role="alert" className="tall-problem">{t(problem)}</p>;
  const title = !batch ? 'Several songs' : batch.state === 'working' ? 'Making your songs' : batch.state === 'look' ? 'Look at the pictures' : 'Your songs';
  const chosen = songs.find((song) => song.key === picking) ?? songs[0];
  const left = batch ? leftToMake(batch) : 0, unfinished = batch ? countOf(batch, 'failed') + countOf(batch, 'stopped') : 0;
  const carryOn = left ? t(left === 1 ? 'Try again and make 1 picture' : 'Try again and make {count} pictures', { count: left }) : t('Try again');
  return <Dialog title={t(title)} onClose={close} className={`tall-version song-video several-songs ${batch?.state === 'look' ? 'wide' : ''}`}>
    {!batch && <>
      <ol className="song-steps" aria-label={t('Step {n} of {total}', { n: place + 1, total: 3 })}>{(['Your songs', 'Their feel', 'Pictures'] as const).map((label, n) => <li key={label} aria-current={n === place ? 'step' : undefined} className={n < place ? 'past' : ''}>{t(label)}</li>)}</ol>
      {step === 'songs' && <>
        <FileButton label={adding ? t('Adding {name}', { name: adding }) : t(songs.length ? 'Add more songs' : 'Choose your songs')} name={t('Choose your songs')} about={t('Songs and their lyric files together. Files of the same name find each other.')} accept={`audio/*,${LYRICS}`} icon={adding ? <LoaderCircle className="spin" size={18}/> : <ListMusic size={18}/>} onFiles={add}/>
        {songs.length > 0 && <ul className="songs-list">{songs.map((song) => <SongRow key={song.key} song={song} onChange={(nextSong) => change(song.key, nextSong)} onProblem={setProblem} onRemove={() => { here.current = here.current.filter((each) => each.key !== song.key); setSongs(here.current); }}/>)}</ul>}
        <p className="tall-small">{t('Words with times (LRC) are best. Without times, Kanaa listens and finds them.')}</p>
        {said}<button className="primary" disabled={!complete} onClick={() => { setProblem(''); setStep('feel'); }}>{t('Next')}</button></>}
      {step === 'feel' && <>
        <Choice label="How do they feel?" options={FEELS} value={like ? null : feel} onChange={(picked) => { setFeel(picked); setLike(null); }}/>
        <StylePicker like={like} onChange={setLike} onProblem={setProblem}/>
        <Choice label="What shape?" options={SHAPES} value={shape} onChange={setShape} className="shapes"/>
        <CreditNames credits={credits} onChange={setCredits}/>
        <OneDifferent songs={songs} shared={credits} onChange={change}/>
        {said}<div className="song-nav"><button className="secondary" onClick={() => setStep('songs')}>{t('Back')}</button><button className="primary" onClick={() => { setProblem(''); setStep('pictures'); }}>{t('Next')}</button></div></>}
      {step === 'pictures' && <>
        <Choice label="Where do the pictures come from?" options={[['photos', 'My photos', 'No cost'], ['ai', 'AI pictures', settings?.configured ? (settings.local ? 'Made on this Mac' : 'Paid, on your own account') : 'Needs a key in AI settings']]} value={from} onChange={setFrom} className="shapes"/>
        {!withAI && chosen && <><div className="songs-tabs" role="group" aria-label={t('Your songs')}>{songs.map((song) => <button type="button" key={song.key} aria-pressed={song === chosen} onClick={() => setPicking(song.key)}>{song.photos.length > 0 && <Check size={13}/>}{song.name}</button>)}</div>
          <PhotoPicker key={chosen.key} chosen={chosen.photos} onChange={(photos) => change(chosen.key, { photos })} onProblem={setProblem}/>
          <p className="tall-small">{t('About {count} photos for {name}, in the order they should be shown. Fewer is fine; they are shown again.', { count: picturesFor(chosen), name: chosen.name })}</p></>}
        {withAI && <AIPictures {...{ settings, who, where, askAI, count }} onWho={setWho} onWhere={setWhere} onAskAI={setAskAI}/>}
        {takes && <p className={takes.fits ? 'tall-small' : 'tall-problem'}>{t(takes.fits ? 'They need about {needs} GB on this Mac. {free} GB is free.' : 'They need about {needs} GB, and only {free} GB is free. Take some songs out, or clear space first.', { needs: takes.needs, free: takes.free })}</p>}
        <p className="tall-small">{t('Usually 5 to 15 minutes a song. Kanaa keeps this Mac awake while it works; leave it open and plugged in.')}</p>
        {said}<div className="song-nav"><button className="secondary" onClick={() => setStep('feel')}>{t('Back')}</button>
          <button className="primary" disabled={busy || !ready} onClick={() => { void start(); }}>{busy && <LoaderCircle className="spin" size={16}/>}{withAI ? t(count === 1 ? 'Make 1 picture' : 'Make {count} pictures', { count }) : songs.length === 1 ? t('Make 1 video') : t('Make {count} videos', { count: songs.length })}</button></div></>}
    </>}
    {batch?.state === 'working' && <>
      <p role="status">{t('{done} of {total} ready', { done: countOf(batch, 'done') + countOf(batch, 'ready'), total: batch.songs.length })}</p>
      <Progress songs={batch.songs} onOpen={(song) => { void openOne(song); }}/>
      <p className="tall-small">{t('You can close this and keep working. Kanaa keeps this Mac awake; leave it open and plugged in.')}</p>
      {said}<button className="secondary" disabled={stopping} onClick={() => { void stop(); }}>{t(stopping ? 'Stopping…' : 'Stop')}</button></>}
    {batch?.state === 'look' && now && <>
      {batch.songs.length > 1 && <div className="songs-tabs" role="group" aria-label={t('Your songs')}>{waiting.map((song) => <button type="button" key={song.id} aria-pressed={song === now} onClick={() => show(song)}>{Object.keys(looks[song.id]?.again ?? {}).length ? <RotateCcw size={13} aria-label={t('Make again')}/> : seen.includes(song.id) && song !== now && <Check size={13}/>}{song.name}</button>)}</div>}
      <p className="tall-small">{t('Each picture with the words it is shown with. Only the ones you turn down are made again.')}</p>
      <Looking key={now.id} scenes={now.scenes.map((scene, n) => { const swapped = looks[now.id]?.swapped[n]; return swapped === undefined ? scene : { ...scene, media_id: swapped, drawn: false }; })} words={now.scenes.map((scene) => scene.lines)} again={looks[now.id]?.again ?? {}} onBusy={setBusy} onProblem={setProblem}
        onAgain={(marked) => setLooks((all) => ({ ...all, [now.id]: { ...(all[now.id] ?? NOTHING), again: marked } }))}
        onSwap={(n, media) => setLooks((all) => { const { swapped, again: { [n]: _gone, ...others } } = all[now.id] ?? NOTHING; return { ...all, [now.id]: { swapped: { ...swapped, [n]: media }, again: others } }; })}/>
      {unfinished > 0 && <div className="songs-left"><p>{t('Not ready yet: {names}.', { names: batch.songs.filter((song) => song.state === 'failed' || song.state === 'stopped').map((song) => song.name).join(', ') })}</p>{left > 0 && <Cost count={left} settings={settings}/>}
        <button type="button" className="secondary small" disabled={busy} onClick={() => { void tryAgain(); }}>{carryOn}</button></div>}
      {!next && again > 0 && <Cost count={again} settings={settings}/>}{said}
      <div className="song-nav">{sure ? <><button className="secondary" onClick={() => setSure(false)}>{t('Keep')}</button><button className="danger" disabled={busy} onClick={() => { void forget(); }}>{t('Give up these songs')}</button></>
        : <><button className="secondary" onClick={() => setSure(true)}>{t('Give up')}</button>
          {next ? <button className="primary" disabled={busy} onClick={() => show(next)}>{t('Next song')}</button>
            : <button className="primary" disabled={busy} onClick={() => { void goOn(); }}>{busy && <LoaderCircle className="spin" size={16}/>}{again ? t(again === 1 ? 'Make 1 picture' : 'Make {count} pictures', { count: again }) : waiting.length === 1 ? t('Make 1 video') : t('Make {count} videos', { count: waiting.length })}</button>}</>}</div>
      {sure && <p className="tall-small">{t('The pictures stay in Media. No video is made from this list.')}</p>}</>}
    {batch?.state === 'finished' && <>
      {countOf(batch, 'done') > 0 && <p>{t('The videos are in Projects. Look through each one, change what you like, then export it.')}</p>}
      <Progress songs={batch.songs} onOpen={(song) => { void openOne(song); }}/>
      {unfinished > 0 && left > 0 && <Cost count={left} settings={settings}/>}{said}
      {unfinished > 0 && <button className="primary" disabled={busy} onClick={() => { void tryAgain(); }}>{carryOn}</button>}
      <button className={unfinished ? 'secondary' : 'primary'} disabled={busy} onClick={() => { void forget(); }}>{t('Make more songs')}</button></>}
  </Dialog>;
}
