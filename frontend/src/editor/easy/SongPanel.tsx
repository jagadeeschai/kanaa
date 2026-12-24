/**
 * The simple editor's Song: the one the video has, how loud it is, and another in its place. When the video carries
 * the old song's lyrics, it asks what should become of them. Everything else about sound is under More choices.
 */
import { useContext, useEffect, useRef, useState } from 'react';
import { ArrowLeft, ChevronRight, LoaderCircle, Music, Pause, Play, Search, Upload } from 'lucide-react';
import { getSongBeats, takeLibraryTrack, uploadVideoAudio, type LibraryTrack, type Mood } from '../../api/client';
import { loopSound } from '../../timeline/loop';
import { allLyrics } from '../../timeline/simple-words';
import { isSongVideo } from '../../timeline/songSafe';
import { changeSong, songEndsEarly, songOf, songVolume, type NewSong } from '../../timeline/simple-song';
import { t } from '../../i18n';
import { SimpleContext, useShort } from '../layout';
import type { EditorLeftRailBindings } from '../panels/EditorLeftRail';
import { AudioTabSection1 } from '../panels/tabs/AudioTab';
import { EffectSoundsPart } from '../effect-sounds';
import { useEditor, useEditorPanel } from '../state/EditorContext';
import { clock } from './EasyShell';
import { ez } from './easy-words';
import { Part, Said, useSaid } from './parts';

const newId = () => crypto.randomUUID();
/** The library's moods in everyday words. */
const MOODS: [Mood, string][] = [['romantic', 'Love'], ['happy', 'Happy'], ['calm', 'Calm'], ['energetic', 'Lively'], ['cinematic', 'Grand'], ['inspiring', 'Hopeful'], ['birthday', 'Birthday'], ['songs', 'Songs']];
const LOUDEST = 1.5;
const CREDITS_LAST = 20;  // Seconds: a lyric video's closing credits run on after its song, as they should.
const songName = (track: LibraryTrack) => (track.genre && /^track\b/i.test(track.name) ? `${track.name} · ${track.genre}` : track.name);

export function SongPanel() {
  const simple = useContext(SimpleContext);
  const { leftTab, timeline } = useEditorPanel<EditorLeftRailBindings>('left');
  const [more, setMore] = useState(false);
  if (leftTab !== 'audio') return null;
  if (!simple || !timeline) return <AudioTabSection1/>;
  if (more) return <><button className="ez-more-back" onClick={() => setMore(false)}><ArrowLeft size={16} strokeWidth={1.6}/>{ez('Simple choices')}</button><AudioTabSection1/></>;
  return <SimpleSong onMore={() => setMore(true)}/>;
}

function SimpleSong({ onMore }: { onMore: () => void }) {
  const { library, libraryFolder, listening, listen } = useEditorPanel<EditorLeftRailBindings>('left');
  const { timeline, change, undo, pause } = useEditor();
  const [search, setSearch] = useState('');
  const [mood, setMood] = useState<Mood | null>(null);
  const [choosing, setChoosing] = useState(false);
  const [bringing, setBringing] = useState<string | null>(null);
  const [asking, setAsking] = useState<NewSong | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [said, setSaid] = useSaid();
  const file = useRef<HTMLInputElement>(null), live = useRef(timeline), question = useRef<HTMLDivElement>(null);
  live.current = timeline;
  useEffect(() => { if (asking) question.current?.querySelector('button')?.focus(); }, [asking]);

  const song = songOf(timeline), early = songEndsEarly(timeline), lyrics = allLyrics(timeline).length;
  const credited = timeline.layers.some((layer) => layer.id.startsWith('credits-') && layer.items.length);
  const open = choosing || !song;

  const put = (next: NewSong, what: 'keep' | 'remove') => {
    change(changeSong(live.current, next, what, newId));
    setAsking(null); setChoosing(false); setProblem(null);
    setSaid(`${ez(song ? 'Song changed.' : 'Song added.')}${song && credited && what === 'remove' ? ` ${ez('The credits still name the old one.')}` : ''}`);
  };
  const bring = (id: string, get: () => Promise<NewSong>) => {
    setBringing(id); setProblem(null); pause();
    get().then((next) => (songOf(live.current) && allLyrics(live.current).length ? setAsking(next) : put(next, 'keep'))).catch((error: Error) => setProblem(t(error.message))).finally(() => setBringing(null));
  };
  const use = (track: LibraryTrack) => { if (listening === track.id) listen(track.id); bring(track.id, async () => ({ ...(await takeLibraryTrack(track.id)), name: songName(track) })); };
  const upload = (chosen: File | undefined) => { if (chosen) bring('file', async () => ({ ...(await uploadVideoAudio(chosen)), name: chosen.name.replace(/\.[^.]+$/, '') })); };
  const repeat = async () => {
    if (!song?.asset_id) return;
    setBringing('repeat');
    const beats = await getSongBeats(song.asset_id).then((found) => found.beats).catch(() => []);  // Without beats it still repeats, end to start.
    const result = loopSound(live.current, song.id, beats, newId);
    if (result.repeats) { change(result.timeline); setSaid(ez('The song now lasts to the end.')); }
    setBringing(null);
  };

  const query = search.trim().toLowerCase();
  const found = (library ?? []).filter((track) => (!mood || track.mood === mood) && (!query || `${track.name} ${track.artist ?? ''} ${track.genre ?? ''}`.toLowerCase().includes(query)));
  const list = useShort(found, () => false, 8);
  const moods = MOODS.filter(([id]) => library?.some((track) => track.mood === id));

  return <div className="ez-words-panel">
    {song && <section className="ez-song-now"><Music size={20} strokeWidth={1.6}/><span><b data-keep-language title={song.name}>{song.name}</b><small>{clock((song.out - song.in) / song.speed)}</small></span></section>}
    {song && <Part title="How loud" now={`${Math.round((song.muted ? 0 : song.volume) * 100)}%`}>
      <input className="ez-slider" type="range" aria-label={ez('How loud')} min={0} max={LOUDEST} step={0.05} value={song.muted ? 0 : Math.min(LOUDEST, song.volume)} aria-valuetext={`${Math.round(song.volume * 100)}%`} onChange={(event) => change(songVolume(timeline, Number(event.target.value)), 'song-volume')}/></Part>}
    {song && early > (isSongVideo(timeline) ? CREDITS_LAST : 1) && <div className="ez-offer"><p>{ez('The song ends {n} seconds before your video.', { n: Math.round(early) })}</p>
      <button className="ez-soft" disabled={bringing !== null} onClick={() => { void repeat(); }}>{bringing === 'repeat' && <LoaderCircle className="spin" size={14}/>}{ez('Repeat it to the end')}</button></div>}
    {asking && <div className="ez-offer ez-ask" role="alertdialog" aria-label={ez('What about the lyrics?')} ref={question}>
      <h3>{ez('What about the lyrics?')}</h3><p>{ez('The {count} lyrics on your video belong to the old song.', { count: lyrics })}</p>
      <button className="ez-soft" onClick={() => put(asking, 'remove')}>{ez('Take the lyrics off')}</button>
      <button className="ez-soft" onClick={() => put(asking, 'keep')}>{ez('Keep them, it is the same song')}</button>
      <button className="ez-plain" onClick={() => setAsking(null)}>{ez('Keep my old song')}</button></div>}
    {problem && <p className="ez-problem" role="alert">{problem}</p>}
    {song && !asking && !choosing && <button className="ez-soft wide" onClick={() => setChoosing(true)}>{ez('Change the song')}</button>}
    {open && !asking && <>
      <input ref={file} type="file" accept="audio/*,.mp3,.wav,.m4a,.aac,.flac,.ogg" hidden aria-label={ez('A song from this Mac')} onChange={(event) => { upload(event.target.files?.[0]); event.target.value = ''; }}/>
      <button className="ez-soft wide" disabled={bringing !== null} onClick={() => file.current?.click()}>{bringing === 'file' ? <LoaderCircle className="spin" size={15}/> : <Upload size={15} strokeWidth={1.6}/>}{ez('A song from this Mac')}</button>
      <Part title="Your music">
        {library === null ? <p className="ez-note">{ez('Reading your music…')}</p> : !library.length ? <p className="ez-note">{ez('No music found in {folder}.', { folder: libraryFolder || 'Music' })}</p> : <>
          <label className="ez-search"><Search size={15} strokeWidth={1.6}/><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder={ez('Find a song')} aria-label={ez('Find a song')}/></label>
          {moods.length > 1 && <div className="ez-moods" role="group" aria-label={ez('Mood')}>{moods.map(([id, label]) => <button key={id} className={mood === id ? 'on' : ''} aria-pressed={mood === id} onClick={() => setMood(mood === id ? null : id)}>{ez(label)}</button>)}</div>}
          <ul className="ez-tracks">{list.shown.map((track) => <li key={track.id} className={listening === track.id ? 'on' : ''}>
            <button className="ez-hear" aria-label={`${ez(listening === track.id ? 'Stop' : 'Listen')}: ${track.name}`} onClick={() => { pause(); listen(track.id); }}>{listening === track.id ? <Pause size={13} fill="currentColor" strokeWidth={0}/> : <Play size={13} fill="currentColor" strokeWidth={0}/>}</button>
            <span><b data-keep-language title={songName(track)}>{songName(track)}</b><small>{clock(track.seconds)}</small></span>
            <button className="ez-use" aria-label={`${ez('Use')}: ${track.name}`} disabled={bringing !== null} onClick={() => use(track)}>{bringing === track.id ? <LoaderCircle className="spin" size={13}/> : ez('Use')}</button></li>)}</ul>
          {!found.length && <p className="ez-note">{ez('No song found.')}</p>}{list.more}</>}
      </Part></>}
    {!asking && <EffectSoundsPart/>}
    <button className="ez-row" onClick={onMore}>{ez('More choices')}<ChevronRight size={16} strokeWidth={1.6}/></button>
    <Said said={said} onUndo={() => { undo?.(); setSaid(null); }}/>
  </div>;
}
