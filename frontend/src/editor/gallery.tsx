/**
 * Memory gallery, storybook and scenes in the letters of a title: choose the photos, put them in order, write under them if you like, pick a look, and this
 * Mac makes the video (memory_gallery_service.py, storybook_service.py, letter_film_service.py). The host stays mounted, so the making goes on with the window closed, and it lands on the
 * timeline as one step. Everything it does to the video is in timeline/gallery.ts.
 */
import { useContext, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, ArrowRight, BookOpen, Clapperboard, GalleryHorizontalEnd, ImagePlus, LoaderCircle, Search, X } from 'lucide-react';
import { cancelRenderJob, getPhoto, photoThumbUrl, requestJson, uploadMedia, waitForJob } from '../api/client';
import Dialog from '../components/Dialog';
import FileButton from '../components/FileButton';
import { t } from '../i18n';
import { BOOK_STYLES, CAPTION, eachIn, FEWEST, GALLERY_STYLES, galleryLength, kindOf, layGallery, LETTER_STYLES, linkOf, mostIn, PACES, photosIn, planGallery, type GalleryKind, type GalleryPlace, type GalleryPlan, type GalleryStyle, type NoGallery } from '../timeline/gallery';
import { clipLength, findClip, mainLayer, type Clip } from '../timeline/model';
import { isSongVideo } from '../timeline/songSafe';
import type { Photo } from '../types/photo';
import { useSongBeats } from './hooks/useSongBeats';
import { newId } from './editor-constants';
import { EditorContext } from './state/EditorContext';
import './gallery.css';

const OPEN = 'kanaa:gallery', SHOWN = 48, SHOWN_FROM = 2;  // Seconds into it, when it is out of the dark.
type Opened = { clip: string | null; kind?: GalleryKind };
/** Opens the window: for a new one of any kind, or to change the one a clip holds. */
export const openGallery = (clip: string | null = null, kind: GalleryKind = 'air') => window.dispatchEvent(new CustomEvent<Opened>(OPEN, { detail: { clip, kind } }));

const WHY: Record<NoGallery, string> = {
  few: 'Choose at least 3 photos.', many: 'These are too many photos. Take some out.', words: 'Write the title first.',
  short: 'There is not enough of the song left here for these photos. Choose fewer, or another place.',
  fixed: 'With these photos it would be longer or shorter, and the pictures after it would leave the song. Choose about as many as before.',
};
/** What each kind calls itself and its parts. */
const SLOWLY = 7;  // Seconds for the camera to draw back over the wall.
const SAID: Record<GalleryKind, { name: string; change: string; lead: string; doing: string; where: string; look: string; words: string; placeholder: string; make: string; first: GalleryStyle; styles: typeof GALLERY_STYLES; icon: typeof BookOpen; speed: number }> = {
  air: { name: 'Memory gallery', change: 'Change the memory gallery', lead: 'Your photos hang in the night air among lamps, and the camera flies from one to the next.', doing: 'Hanging your photos', where: 'In the night air', look: 'The night', words: 'Words in the air', placeholder: 'A name, a date, a few words', make: 'Make the gallery', first: 'lamps', styles: GALLERY_STYLES, icon: GalleryHorizontalEnd, speed: 1.2 },
  book: { name: 'Storybook', change: 'Change the storybook', lead: 'Your photos are on the pages of a book that opens and turns by itself.', doing: 'Making your storybook', where: 'In a storybook', look: 'The book', words: 'Words on the cover', placeholder: 'A name, a date, a few words', make: 'Make the storybook', first: 'classic', styles: BOOK_STYLES, icon: BookOpen, speed: 1.9 },
  letters: { name: 'Scenes in the letters', change: 'Change the scenes in the letters', lead: 'The camera rushes from scene to scene, faster and faster, then draws back until all of them are inside the letters of your title.', doing: 'Putting your scenes in the letters', where: 'In the letters of a title', look: 'The letters', words: 'The title', placeholder: 'The name of the video', make: 'Make it', first: 'red', styles: LETTER_STYLES, icon: Clapperboard, speed: 1.6 },
};
const clock = (seconds: number) => `${Math.floor(Math.round(seconds) / 60)}:${String(Math.round(seconds) % 60).padStart(2, '0')}`;
/** The person's own photos, and pictures made for scenes; not what Kanaa made along the way. */
const isPhoto = (item?: Photo) => Boolean(item) && item!.media_type === 'image' && !item!.is_export && (/^AI scene/.test(item!.filename) || !(item!.absolute_path ?? '').split('/').pop()!.includes('-'));

export function GalleryHost() {
  const store = useContext(EditorContext), live = useRef(store);
  live.current = store;
  const [open, setOpen] = useState<Opened | null>(null);
  const [part, setPart] = useState<number | null>(null);
  const [doing, setDoing] = useState('');
  const [note, setNote] = useState<{ text: string; problem?: boolean } | null>(null);
  const work = useRef<{ stopped: boolean; job: string | null }>({ stopped: true, job: null });
  useEffect(() => {
    const show = (event: Event) => { setNote(null); setOpen((event as CustomEvent<Opened>).detail); };
    window.addEventListener(OPEN, show);
    return () => { window.removeEventListener(OPEN, show); work.current.stopped = true; if (work.current.job) void cancelRenderJob(work.current.job).catch(() => {}); };
  }, []);
  const stop = () => { work.current.stopped = true; if (work.current.job) void cancelRenderJob(work.current.job).catch(() => {}); setPart(null); };

  const make = async (plan: GalleryPlan) => {
    const asked = live.current!.timeline!, project = live.current!.projectId, mine: typeof work.current = { stopped: false, job: null };
    work.current = mine;
    setNote(null); setPart(0); setDoing(SAID[kindOf(plan.style)].doing);
    try {
      const started = await requestJson<{ media_id?: number; job_id?: string }>('/api/memory-gallery', { method: 'POST', body: JSON.stringify({ ...linkOf(plan), seconds: plan.length, format: asked.format }) });
      mine.job = started.job_id ?? null;
      if (mine.stopped) { if (mine.job) void cancelRenderJob(mine.job).catch(() => {}); return; }
      const id = started.media_id ?? (await waitForJob<{ media_id: number }>(started.job_id!, (done) => { if (!mine.stopped) setPart(done); })).media_id;
      mine.job = null;
      const video = await getPhoto(id), now = live.current;
      if (mine.stopped) return;
      mine.stopped = true; setPart(null);
      if (!now?.timeline || now.projectId !== project) return;  // Another video is open: never touch it.
      if (plan.replaces && !findClip(now.timeline, plan.replaces)) { setNote({ text: 'What you were changing is no longer in the video, so nothing was changed.', problem: true }); setOpen({ clip: null }); return; }
      const next = layGallery(now.timeline, plan, id, newId), clip = plan.replaces ?? mainLayer(next).items.find((item) => item.gallery && item.media_id === id && !findClip(now.timeline!, item.id))?.id ?? null;
      now.addMedia(video); now.change(next); now.select(clip);
      // Once the video is as long as it now is: until then there is nothing there to go to.
      window.setTimeout(() => live.current?.seek((findClip(next, clip)?.start ?? plan.start) + SHOWN_FROM), 80);
      setOpen(null);
    } catch (error) { if (!mine.stopped) { mine.stopped = true; setPart(null); setNote({ text: (error as Error).message, problem: true }); setOpen((was) => was ?? { clip: plan.replaces }); } }
  };
  if (!store?.timeline) return null;
  return <>
    {open && <GalleryWindow key={open.clip ?? 'new'} clipId={open.clip} asked={open.kind ?? 'air'} doing={doing} part={part} note={note} onMake={(plan) => { void make(plan); }} onStop={stop} onClose={() => setOpen(null)}/>}
    {!open && part !== null && createPortal(<button className="ed-living-chip ed-gallery-chip" onClick={() => setOpen({ clip: null })}><LoaderCircle className="spin" size={13}/> {t(doing)} {Math.round(part)}%</button>, document.querySelector('.ed') ?? document.body)}
  </>;
}

function Choice<T extends string>({ label, value, choices, pick }: { label: string; value: T; choices: { id: T; label: string }[]; pick: (id: T) => void }) {
  return <div className="gal-choice"><h3>{t(label)}</h3><div className="gal-seg" role="group" aria-label={t(label)}>{choices.map((each) => <button key={each.id} className={each.id === value ? 'on' : ''} aria-pressed={each.id === value} onClick={() => pick(each.id)}>{t(each.label)}</button>)}</div></div>;
}

function GalleryWindow({ clipId, asked, doing, part, note, onMake, onStop, onClose }: { clipId: string | null; asked: GalleryKind; doing: string; part: number | null; note: { text: string; problem?: boolean } | null; onMake: (plan: GalleryPlan) => void; onStop: () => void; onClose: () => void }) {
  const store = useContext(EditorContext)!, timeline = store.timeline!, known = store.mediaById ?? new Map<number, Photo>();
  const was = findClip(timeline, clipId), before = was?.gallery ?? null;
  const own = useMemo(() => photosIn(timeline, (id) => isPhoto(known.get(id))), [timeline, known]);
  const [picked, setPicked] = useState<number[]>(() => before?.photos ?? own.slice(0, asked === 'letters' ? mostIn('letters') : 8));
  const [words, setWords] = useState(before?.words ?? '');
  const [style, setStyle] = useState<GalleryStyle>(before?.style ?? SAID[asked].first), kind = kindOf(style), said = SAID[kind], most_ = mostIn(kind), Icon = said.icon;
  const { beats } = useSongBeats(kind === 'letters' ? timeline : null);
  // Kept with its photo, wherever that is moved to, and still there when it is taken out and put back.
  const [captions, setCaptions] = useState(() => new Map<number, string>((before?.captions ?? []).map((caption, n) => [before!.photos[n], caption])));
  const [pace, setPace] = useState(() => { if (!was || !before) return 'easy'; const each = eachIn(before.photos.length, before.words, clipLength(was), kindOf(before.style)); return PACES.reduce((best, one) => (Math.abs(one.each - each) < Math.abs(best.each - each) ? one : best)).id; });
  const [place, setPlace] = useState<GalleryPlace>(asked === 'letters' ? 'end' : 'here');
  const [back, setBack] = useState<number | null>(before?.back ?? null), [over, setOver] = useState<number | null>(before?.over ?? null), [printed, setPrinted] = useState(Boolean(before?.printed));
  const [query, setQuery] = useState(''), [most, setMost] = useState(SHOWN);
  const [adding, setAdding] = useState<string | null>(null), [problem, setProblem] = useState<string | null>(null);
  const [dragged, setDragged] = useState<number | null>(null);
  const song = isSongVideo(timeline), making = part !== null;
  const each = PACES.find((one) => one.id === pace)!.each;
  const plan = planGallery(timeline, { photos: picked, words, style, captions: picked.map((id) => captions.get(id) ?? ''), ...(before?.hold ? { hold: before.hold } : {}), ...(back ? { back } : {}), ...(over !== null ? { over } : {}), ...(printed ? { printed } : {}) }, each, place, store.now, was?.id ?? null, beats ?? []);
  const why = typeof plan === 'string' ? plan : null, seconds = typeof plan === 'string' ? galleryLength(picked.length, words, each, kind) : plan.length;
  const minutes = Math.max(1, Math.round(seconds * (timeline.format.width * timeline.format.height / 2073600) * (timeline.format.fps / 30) * said.speed / 60));
  const library = useMemo(() => {
    const all = [...own.map((id) => known.get(id)!), ...[...known.values()].filter((item) => isPhoto(item) && !own.includes(item.id)).sort((a, b) => b.id - a.id)];
    const wanted = query.toLowerCase().split(/\s+/).filter(Boolean);
    return all.filter((item) => wanted.every((word) => item.filename.toLowerCase().includes(word)));
  }, [own, known, query]);

  const flip = (id: number) => setPicked((now) => (now.includes(id) ? now.filter((one) => one !== id) : now.length < most_ ? [...now, id] : now));
  const move = (from: number, to: number) => setPicked((now) => { if (to < 0 || to >= now.length || from === to) return now; const next = [...now]; next.splice(to, 0, ...next.splice(from, 1)); return next; });
  const bring = async (files: File[]) => {
    setProblem(null);
    const failed: string[] = [];
    for (const [n, file] of files.entries()) {
      setAdding(files.length > 1 ? `${n + 1}/${files.length}` : '');
      try { const item = await uploadMedia(file); store.addMedia(item); if (item.media_type === 'image') setPicked((now) => (now.length < most_ ? [...now, item.id] : now)); } catch (error) { failed.push(`${file.name}: ${(error as Error).message}`); }
    }
    setAdding(null);
    if (failed.length) setProblem(failed.join('\n'));
  };
  const paint = async ([file]: File[]) => {
    if (!file) return;
    setProblem(null); setAdding('');
    try { const item = await uploadMedia(file); store.addMedia(item); setOver(item.id); setBack((now) => now ?? SLOWLY); } catch (error) { setProblem(`${file.name}: ${(error as Error).message}`); }
    setAdding(null);
  };
  const cover = known.get(picked[0]) ? `url("${photoThumbUrl(picked[0])}")` : undefined;

  return <Dialog title={t(was ? said.change : said.name)} wide className="gal" onClose={onClose}>
    <p className="gal-lead">{t(said.lead)}</p>
    {note && <p className={note.problem ? 'gal-problem' : 'gal-note'} role={note.problem ? 'alert' : 'status'}>{t(note.text)}</p>}
    {making ? <div className="gal-making" role="status">
      <div className={`gal-look gal-${style}`}><i style={{ backgroundImage: cover }}/><i style={{ backgroundImage: cover }}/></div>
      <p><LoaderCircle className="spin" size={15}/>{t(doing)} {Math.round(part)}%</p><progress max={100} value={part} aria-label={t(doing)}/>
      <p className="gal-note">{t('You can close this and keep working. It goes into your video when it is ready.')}</p>
    </div> : <div className="gal-body">
      <section className="gal-photos">
        <h3>{t('Photos, in the order they are seen')} <small>{t('{count} chosen', { count: picked.length })}</small></h3>
        {picked.length ? <ol className="gal-order">{picked.map((id, n) => <li key={id} className={dragged === n ? 'held' : ''}
          onDragOver={(event) => { if (dragged === null) return; event.preventDefault(); if (dragged !== n) { move(dragged, n); setDragged(n); } }} onDrop={(event) => event.preventDefault()}>
          <div draggable onDragStart={(event) => { event.dataTransfer.effectAllowed = 'move'; setDragged(n); }} onDragEnd={() => setDragged(null)}><img src={photoThumbUrl(id)} alt={known.get(id)?.filename ?? ''} draggable={false}/><b>{n + 1}</b>
          <span><button disabled={!n} aria-label={t('Move photo {number} earlier', { number: n + 1 })} onClick={() => move(n, n - 1)}><ArrowLeft size={13}/></button>
            <button aria-label={t('Take out photo {number}', { number: n + 1 })} onClick={() => flip(id)}><X size={13}/></button>
            <button disabled={n === picked.length - 1} aria-label={t('Move photo {number} later', { number: n + 1 })} onClick={() => move(n, n + 1)}><ArrowRight size={13}/></button></span></div>
          {kind !== 'letters' && <input data-keep-language value={captions.get(id) ?? ''} maxLength={CAPTION} placeholder={t('Name or date')} aria-label={t('Written under photo {number}', { number: n + 1 })} onChange={(event) => { const { value } = event.target; setCaptions((now) => new Map(now).set(id, value)); }}/>}</li>)}</ol>
          : <p className="gal-empty">{t('Press photos below to choose them.')}</p>}
        <div className="gal-find"><label><Search size={14} aria-hidden="true"/><input value={query} placeholder={t('Search photos')} aria-label={t('Search photos')} onChange={(event) => setQuery(event.target.value)}/></label>
          <FileButton label={adding !== null ? `${t('Adding…')} ${adding}` : t('Add photos')} icon={adding !== null ? <LoaderCircle className="spin" size={15}/> : <ImagePlus size={15}/>} accept="image/jpeg,image/png,image/webp,image/tiff" disabled={adding !== null} onFiles={(files) => { void bring(files); }}/></div>
        {problem && <p className="gal-problem" role="alert">{problem}</p>}
        {library.length ? <div className="gal-library">{library.slice(0, most).map((item) => { const at = picked.indexOf(item.id); return <button key={item.id} className={at >= 0 ? 'on' : ''} aria-pressed={at >= 0} disabled={at < 0 && picked.length >= most_} title={item.filename} aria-label={item.filename} onClick={() => flip(item.id)}>
          <img src={photoThumbUrl(item.id)} alt="" loading="lazy"/>{at >= 0 && <b>{at + 1}</b>}</button>; })}</div> : <p className="gal-empty">{t(query ? 'No photo has that name.' : 'Add photos from this Mac to begin.')}</p>}
        {library.length > most && <button className="gal-more" onClick={() => setMost(most + SHOWN)}>{t('Show more ({count} left)', { count: library.length - most })}</button>}
      </section>
      <section className="gal-settings">
        <Choice<GalleryKind> label="Where your photos are" value={kind} choices={(['air', 'book', 'letters'] as const).map((id) => ({ id, label: SAID[id].where }))} pick={(next) => { if (next !== kind) setStyle(SAID[next].first); }}/>
        <div className="gal-choice"><h3>{t(said.look)}</h3><div className="gal-looks">{said.styles.map((one) => <button key={one.id} className={one.id === style ? 'on' : ''} aria-pressed={one.id === style} onClick={() => setStyle(one.id)}>
          <span className={`gal-look gal-${one.id}`}><i style={{ backgroundImage: cover }}/><i style={{ backgroundImage: cover }}/></span>{t(one.label)}</button>)}</div></div>
        <label className="gal-choice"><h3>{t(said.words)}{kind !== 'letters' && <> <small>{t('if you like')}</small></>}</h3><input className="gal-words" data-keep-language value={words} maxLength={80} placeholder={t(said.placeholder)} onChange={(event) => setWords(event.target.value)}/></label>
        {!(was && song) && <Choice  label={kind === 'letters' ? 'How fast' : 'Time with each photo'} value={pace} choices={PACES} pick={setPace}/>}
        {kind === 'letters' && <Choice label="Looking at the whole wall" value={back ? 'slow' : 'short'} choices={[{ id: 'short', label: 'Short' }, { id: 'slow', label: 'Slow and long' }]} pick={(id) => setBack(id === 'slow' ? back ?? SLOWLY : null)}/>}
        {kind === 'letters' && <Choice label="The scenes on the wall" value={printed ? 'prints' : 'plain'} choices={[{ id: 'plain', label: 'Edge to edge' }, { id: 'prints', label: 'Printed photos' }]} pick={(id) => setPrinted(id === 'prints')}/>}
        {kind === 'letters' && <div className="gal-choice"><h3>{t('A portrait on the wall')} <small>{t('if you like')}</small></h3>
          {over !== null ? <div className="gal-portrait"><img src={photoThumbUrl(over)} alt={known.get(over)?.filename ?? ''}/><button className="gal-quiet" onClick={() => setOver(null)}>{t('Take it out')}</button></div>
            : <FileButton label={t('Choose a drawing with a clear background')} icon={<ImagePlus size={15}/>} accept="image/png,image/webp" disabled={adding !== null} onFiles={(files) => { void paint(files); }}/>}</div>}
        {!was && mainLayer(timeline).items.length > 0 && <Choice<GalleryPlace> label="Where in the video" value={place} choices={[{ id: 'start', label: 'At the start' }, { id: 'here', label: 'Where the line is' }, { id: 'end', label: 'At the end' }]} pick={setPlace}/>}
        <p className="gal-note">{song && !was ? t('It takes the place of the pictures there, so your lyrics stay with the song.') : song ? t('It keeps its place and length, so your lyrics stay with the song.') : t('Your other pictures stay, before and after it.')}</p>
      </section>
    </div>}
    <footer className="gal-foot"><p role="status" className={why && picked.length ? 'gal-problem' : ''}>{making ? '' : why ? t(WHY[why]) : t('{length} long, from {start}. About {minutes} min to make.', { length: clock(seconds), start: clock((plan as GalleryPlan).start), minutes })}</p>
      {making ? <button className="gal-quiet" onClick={onStop}>{t('Stop')}</button>
        : <button className="gal-go" disabled={why !== null || adding !== null || (kind === 'letters' && beats === null)} onClick={() => onMake(plan as GalleryPlan)}><Icon size={16}/>{t(was ? 'Make it again' : said.make)}</button>}</footer>
  </Dialog>;
}

/** The ways in, among the pictures. */
export function GalleryCards() {
  const store = useContext(EditorContext), timeline = store?.timeline;
  if (!timeline) return null;
  const shown = photosIn(timeline, (id) => store.mediaById?.get(id)?.media_type === 'image').slice(0, 2).map((id) => `url("${photoThumbUrl(id)}")`);
  const card = (kind: GalleryKind, about: string, look = SAID[kind].first, { name } = SAID[kind]) => <button className={`gal-card gal-look gal-${look}`} title={t(about)} onClick={() => openGallery(null, kind)}><i style={{ backgroundImage: shown[0] }}/><i style={{ backgroundImage: shown[1] ?? shown[0] }}/><span><b>{t(name)}</b></span></button>;
  return <div className="gal-cards">{card('air', 'Fly past your photos, hanging among lamps')}{card('book', 'Your photos in a book that turns by itself')}{card('letters', 'A strong finish: all your scenes inside the letters of the title')}</div>;
}

/** Above the settings of a clip that is one. */
export function GalleryNote({ clip }: { clip: Clip }) {
  if (!clip.gallery) return null;
  const { photos, words, style } = clip.gallery, said = SAID[kindOf(style)], Icon = said.icon;
  return <div className="gal-own"><div className={`gal-look gal-${clip.gallery.style}`}>{photos.slice(0, 2).map((id) => <i key={id} style={{ backgroundImage: `url("${photoThumbUrl(id)}")` }}/>)}</div>
    <b>{words ? <span data-keep-language>{words}</span> : t(said.name)}</b><small>{t('{count} photos', { count: photos.length })}</small>
    <button className="gal-go" onClick={() => openGallery(clip.id)}><Icon size={15}/>{t('Change photos, words or look')}</button></div>;
}
