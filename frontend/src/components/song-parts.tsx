/** The parts Song to video (SongVideo.tsx) and Several songs (SeveralSongs.tsx) share: the choices, the styles, picking photos and looking at the pictures. */
import { useEffect, useRef, useState } from 'react';
import { Bookmark, Film, ImagePlus, LoaderCircle, RotateCcw, Sparkles, X } from 'lucide-react';
import { listMediaFolders, listPhotos, photoThumbUrl, requestJson, uploadMedia, type AISettings } from '../api/client';
import { t } from '../i18n';
import { styleWords, type Like, type SceneToMake, type SongStyle, type StyleList } from '../timeline/song-video';
import type { Photo } from '../types/photo';
import { openAISettings } from './AISettings';
import FileButton from './FileButton';
import KanaaSelect from './KanaaSelect';
import { rememberedBuild } from './LyricBuildOptions';

export const LYRICS = '.lrc,.srt,.txt';
export type Status = { status?: string | null; progress: number; phase?: string | null; error?: string | null };
export type Feel = (typeof FEELS)[number][0];
export type Shape = (typeof SHAPES)[number][0];
export type Who = (typeof WHO)[number][0];
export type Where = (typeof WHERE)[number][0];

export type Credits = { song_by: string; music: string; singers: string; presented_by: string };

export const FEELS = [['romantic', 'Romantic', 'Soft and warm'], ['energetic', 'Lively', 'Bold and bright'], ['calm', 'Calm', 'Slow and peaceful']] as const;
export const SHAPES = [['landscape', 'Wide', 'YouTube and TV'], ['portrait', 'Tall', 'Shorts, Reels and status']] as const;
export const WHO = [['couple', 'A couple'], ['woman', 'A woman'], ['man', 'A man'], ['group', 'A group'], ['nobody', 'Nobody, only places']] as const;
export const WHERE = [['song', 'As the song says'], ['village', 'Village'], ['sea', 'Seaside'], ['hills', 'Hills'], ['garden', 'Garden'], ['temple', 'Temple'], ['town', 'Old town'], ['stage', 'Stage']] as const;
export const CREDITS = [['song_by', 'Lyrics by'], ['music', 'Music by'], ['singers', 'Sung by'], ['presented_by', 'Presented by']] as const;
export const post = <T,>(url: string, body: unknown) => requestJson<T>(url, { method: 'POST', body: JSON.stringify(body) });
export const stateOf = (now: Status) => (now.status === 'done' ? 'done' : now.status === 'failed' ? 'failed' : now.status === 'cancelled' ? 'stopped' : 'on');

export function Choice<T extends string>({ label, options, value, onChange, className = '' }: { label: string; options: readonly (readonly [T, string, string?])[]; value: T | null; onChange: (next: T) => void; className?: string }) {
  return <fieldset className={`song-choice ${className}`}><legend>{t(label)}</legend><div>{options.map(([id, name, about]) => <label key={id} className={value === id ? 'on' : ''}>
    <input type="radio" name={label} checked={value === id} onChange={() => onChange(id)}/><b>{t(name)}</b>{about && <small>{t(about)}</small>}</label>)}</div></fieldset>;
}

export function PhotoPicker({ chosen, onChange, onProblem }: { chosen: number[]; onChange: (next: number[]) => void; onProblem: (text: string) => void }) {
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

/** The styles to choose from beside the feels: the ones saved, and any lyric video already made. */
export function StylePicker({ like, onChange, onProblem }: { like: Like | null; onChange: (next: Like | null) => void; onProblem: (text: string) => void }) {
  const [list, setList] = useState<StyleList | null>(null);
  const [choosing, setChoosing] = useState(false);
  const [removing, setRemoving] = useState('');
  const [name, setName] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { requestJson<StyleList>('/api/song-styles').then(setList).catch((error: Error) => onProblem(error.message)); }, [onProblem]);
  const run = async (work: () => Promise<void>) => { setBusy(true); onProblem(''); try { await work(); } catch (error) { onProblem((error as Error).message); } finally { setBusy(false); } };
  const fromVideo = (id: number) => run(async () => { onChange(await styleOf(id)); setName(null); setChoosing(false); });
  const save = () => run(async () => {
    if (!like || !('project_id' in like.from)) return;
    const kept = await post<StyleList['saved'][number]>('/api/song-styles', { name: name!.trim(), project_id: like.from.project_id });
    setList((now) => now && { ...now, saved: [kept, ...now.saved] }); setName(null);
    onChange({ from: { style_id: kept.id }, name: kept.name, media_id: kept.media_id, style: kept.style });
  });
  const remove = (id: string) => run(async () => {
    await requestJson(`/api/song-styles/${id}`, { method: 'DELETE' });
    setList((now) => now && { ...now, saved: now.saved.filter((each) => each.id !== id) }); setRemoving('');
    if (like && 'style_id' in like.from && like.from.style_id === id) onChange(null);
  });
  if (!list || (!list.saved.length && !list.videos.length)) return null;
  const video = like && 'project_id' in like.from ? like : null;
  const row = (key: string, on: boolean, media: number | null, title: string, about: string, choose: () => void, end?: React.ReactNode) => <div key={key} className={`song-style ${on ? 'on' : ''}`}>
    <button type="button" aria-pressed={on} disabled={busy} onClick={choose}>{media ? <img src={photoThumbUrl(media)} alt=""/> : <i><Bookmark size={16}/></i>}<span><b>{title}</b><small>{about}</small></span></button>{end}</div>;
  return <section className="song-styles" aria-label={t('Or like a video you have made')}>
    <h3>{t('Or like a video you have made')}</h3>
    {video && row('video', true, video.media_id, video.name, styleWords(video.style).map((each) => t(each)).join(' · '), () => {}, name === null && <button type="button" className="song-style-act" onClick={() => setName('')}><Bookmark size={15}/>{t('Save this style')}</button>)}
    {video && name !== null && <form className="song-style-name" onSubmit={(event) => { event.preventDefault(); void save(); }}><input autoFocus aria-label={t('Name of the style')} placeholder={t('Romantic night')} value={name} maxLength={60} onChange={(event) => setName(event.target.value)}/><button type="submit" className="secondary small" disabled={busy || !name.trim()}>{t('Save')}</button></form>}
    {list.saved.map((each) => row(each.id, Boolean(like && 'style_id' in like.from && like.from.style_id === each.id), each.media_id, each.name, styleWords(each.style).map((word) => t(word)).join(' · '),
      () => onChange({ from: { style_id: each.id }, name: each.name, media_id: each.media_id, style: each.style }),
      removing === each.id ? <span className="song-style-sure"><button type="button" className="danger" disabled={busy} onClick={() => { void remove(each.id); }}>{t('Remove')}</button><button type="button" onClick={() => setRemoving('')}>{t('Keep')}</button></span>
        : <button type="button" className="song-style-gone" aria-label={`${t('Remove this style')}: ${each.name}`} title={t('Remove this style')} onClick={() => setRemoving(each.id)}><X size={15}/></button>))}
    {list.videos.length > 0 && <button type="button" className="song-style-more" aria-expanded={choosing} onClick={() => setChoosing((now) => !now)}><Film size={16}/>{t(video ? 'Choose another video' : 'Choose a video')}</button>}
    {choosing && <div className="song-style-videos">{list.videos.map((each) => <button type="button" key={each.id} disabled={busy} aria-pressed={Boolean(video && 'project_id' in video.from && video.from.project_id === each.id)} onClick={() => { void fromVideo(each.id); }}><img src={photoThumbUrl(each.media_id)} alt="" loading="lazy"/><span>{each.name}</span></button>)}</div>}
  </section>;
}
export const styleOf = async (id: number): Promise<Like> => { const found = await requestJson<{ name: string; media_id: number; style: SongStyle }>(`/api/song-styles/of/${id}`); return { from: { project_id: id }, ...found }; };

/** Every picture beside the words it is shown with. The ones made by AI can be asked for again, and any can give way to the person's own photo. */
/** `onBusy`: a photo is on its way, and nothing should be paid for or built until it is in its place. */
export function Looking({ scenes, words, again, onAgain, onSwap, onBusy, onProblem }: { onBusy: (now: boolean) => void; scenes: SceneToMake[]; words: string[][]; again: Record<number, string>; onAgain: (next: Record<number, string>) => void; onSwap: (scene: number, media: number) => void; onProblem: (text: string) => void }) {
  const [adding, setAdding] = useState<number | null>(null);
  const flip = (n: number) => { const { [n]: was, ...others } = again; onAgain(was === undefined ? { ...again, [n]: scenes[n].visual } : others); };
  return <ol className="song-look">{scenes.map((scene, n) => <li key={n} className={again[n] !== undefined ? 'again' : ''}>
    <figure>{scene.media_id !== null && <img src={photoThumbUrl(scene.media_id)} alt={t('Picture {n}', { n: n + 1 })}/>}<figcaption lang="ta">{words[n]?.join(' / ')}</figcaption></figure>
    <div>{scene.drawn && <button type="button" aria-pressed={again[n] !== undefined} onClick={() => flip(n)}><RotateCcw size={14}/>{t('Make again')}</button>}
      <FileButton label={t('Use my photo')} name={`${t('Use my photo')} ${n + 1}`} accept="image/*" disabled={adding !== null} icon={adding === n ? <LoaderCircle className="spin" size={14}/> : <ImagePlus size={14}/>} onFile={(file) => {
        setAdding(n); onBusy(true); uploadMedia(file).then((photo) => onSwap(n, photo.id)).catch((error: Error) => onProblem(error.message)).finally(() => { setAdding(null); onBusy(false); }); }}/></div>
    {again[n] !== undefined && <label><span>{t('What it should show, in English')}</span><textarea value={again[n]} maxLength={600} rows={3} onChange={(event) => onAgain({ ...again, [n]: event.target.value })}/></label>}
  </li>)}</ol>;
}

export function CreditNames({ credits, onChange }: { credits: Credits; onChange: (next: Credits) => void }) {
  return <details className="song-credits"><summary>{t('Names in the credits')}<small>{Object.values(credits).filter(Boolean).join(' · ') || t('None yet')}</small></summary><div>{CREDITS.map(([id, label]) => <label key={id}><span>{t(label)}</span><input value={credits[id]} maxLength={120} onChange={(event) => onChange({ ...credits, [id]: event.target.value })}/></label>)}</div></details>;
}

/** What a number of AI pictures costs, said before any is asked for. Nothing on this Mac's own service. */
export function Cost({ count, settings }: { count: number; settings: AISettings | null }) {
  if (!settings || settings.local) return null;
  return <p className="song-cost"><Sparkles size={16}/><span>{count === 1 ? t('1 picture will be made and paid for on your AI account ({model}).', { model: settings.model ?? '' }) : t('{count} pictures will be made and paid for on your AI account ({model}).', { count, model: settings.model ?? '' })}</span></p>;
}

const AI_KEY = 'kanaa-song-ai';
/** Whether AI plans the scenes from the words: as last chosen, else only when nothing leaves this Mac. */
export function askedAI(settings: AISettings): boolean { const kept = localStorage.getItem(AI_KEY); return settings.text_configured && (kept ? kept === 'on' : settings.local); }

export function AIPictures({ settings, who, onWho, where, onWhere, askAI, onAskAI, count }: { settings: AISettings | null; who: Who; onWho: (next: Who) => void; where: Where; onWhere: (next: Where) => void; askAI: boolean; onAskAI: (next: boolean) => void; count: number }) {
  return <>
    <Choice label="Who is in them?" options={WHO} value={who} onChange={onWho} className="chips"/>
    <Choice label="Where are they?" options={WHERE} value={where} onChange={onWhere} className="chips"/>
    {settings?.text_configured && <label className="song-ai"><input type="checkbox" checked={askAI} onChange={(event) => { onAskAI(event.target.checked); localStorage.setItem(AI_KEY, event.target.checked ? 'on' : 'off'); }}/><span><b>{t('Let AI plan the scenes from the words')}</b><small>{t(settings.local ? 'On this Mac.' : 'The words of your song are sent to your AI provider.')}</small></span></label>}
    {settings && !settings.configured ? <div className="ai-connect song-connect"><span><b>{t('AI pictures are not set up')}</b><small>{t('They need a service and its key.')}</small></span><button type="button" className="secondary small" onClick={() => openAISettings()}>{t('Set up')}</button></div>
      : count > 0 && <><Cost count={count} settings={settings}/><p className="tall-small">{t('You see them before the video is made.')}</p></>}</>;
}

/** What the builder is told beyond the song: the brand and names of the last lyric video, these names and this feel; remembered for the next. */
export async function buildChoices(credits: Credits, look: Feel): Promise<Record<string, unknown>> {
  const remembered = rememberedBuild();
  const logo = remembered.logo_media_id ?? (await listPhotos({ folder: 'Brand', media_type: 'image', limit: 1 }).then((found) => found.photos[0]?.id).catch(() => undefined)) ?? null;
  try { localStorage.setItem('kanaa-lyric-build', JSON.stringify({ ...remembered, ...credits, look, logo_media_id: logo })); } catch { /* not remembered */ }
  return { ...remembered, ...credits, look, lyric_motion: 'plain', logo_media_id: logo, brand_intro: Boolean(remembered.brand_intro && logo) };
}
