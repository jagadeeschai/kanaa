import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { ArrowDownToLine, Play, X } from 'lucide-react';
import { photoImageUrl, photoThumbUrl, photoVideoUrl, type Project } from '../api/client';
import { LYRIC_VIDEOS, type Collection, type Shelved } from '../api/shelf';
import type { Photo } from '../types/photo';
import Dialog from './Dialog';
import './cinema.css';

/** A file's or project's name as a poster sets it: the title large, what it belongs to small above it.
 * “Lessons — Ep 3: Streams (v1)” is “Streams” of “Ep 3 · Lessons”; “பாடல் – Lyric video” is “பாடல்”, a “Lyric video”. */
export function billing(name: string): { title: string; line: string } {
  const plain = name.replace(/\.(mp4|mov|m4v|webm)$/i, '').replace(/\s*\(v\d+\)\s*$/, '');
  const series = /^(.+?)\s+[—·]\s+(.+)$/.exec(plain);
  if (series) {
    const part = /^((?:Ep|Ch)\s*\d+|\d+)\s*(?:[:·]\s*)(.+)$/.exec(series[2]);
    return part ? { title: part[2], line: `${part[1]} · ${series[1]}` } : { title: series[2], line: series[1] };
  }
  const kind = /^(.+?)\s+–\s+(.+)$/.exec(plain);
  return kind ? { title: kind[1], line: kind[2] } : { title: plain, line: '' };
}

// A cloth and an ink for each series, so its lessons stand together like the spines of one set. Cool and wine tones only.
const TONES = [['#173a3a', '#a9dcd2'], ['#4a1f2b', '#ecc0c6'], ['#1f2f52', '#c9d3ea'], ['#23402f', '#bfe0c4'], ['#3b2440', '#e6c2d8'], ['#26343d', '#b9d3db'], ['#1b3f58', '#b5dcf2'], ['#33305c', '#cfcbf2']];

const SEED = 5248;  // Chosen so that the owner's Snowflake series, and the AI ones, each differ from their neighbours.
function cloth(series: string) {
  const sum = [...series].reduce((total, c) => (Math.imul(total, 31) + c.codePointAt(0)!) >>> 0, SEED);
  const [tone, ink] = TONES[Math.imul(sum ^ (sum >>> 15), 2654435761) >>> 29];
  return { '--tone': tone, '--ink': ink } as CSSProperties;
}

/** A numbered part of a series: its number, and the series' own colours. */
export function plate(name: string) {
  const found = /^((?:(?:Ep|Ch)\s*)?(\d+)) · (.+)$/.exec(billing(name).line);
  if (!found) return null;
  return { part: found[1], number: found[2], series: found[3], style: cloth(found[3]) };
}

const SCENE_CONTRAST = 18;  // Spread of brightness, of 255: lesson backgrounds measure under 15, real pictures over 25.

const FLAT = 3;  // One plain colour: the cover of a project whose first item is a blank background.

/** How much a cover's brightness varies over its upper part. */
function contrast(img: HTMLImageElement) {
  const canvas = document.createElement('canvas'); canvas.width = 24; canvas.height = 8;
  const pen = canvas.getContext('2d', { willReadFrequently: true });
  if (!pen) return Infinity;
  pen.drawImage(img, 0, 0, img.naturalWidth, img.naturalHeight * 0.6, 0, 0, 24, 8);
  const { data } = pen.getImageData(0, 0, 24, 8);
  let sum = 0, squares = 0;
  for (let i = 0; i < data.length; i += 4) { const light = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]; sum += light; squares += light * light; }
  return Math.sqrt(Math.max(0, squares / 192 - (sum / 192) ** 2));
}
/** Whether it shows a scene, rather than the empty background a lesson starts on. */
const hasScene = (img: HTMLImageElement) => contrast(img) > SCENE_CONTRAST;

const PREVIEW_WAIT_MS = 450;  // Passing over a row should not start every video in it.

/** One film as a poster. `film` plays it, silent, while the pointer rests on it. */
export function Poster({ name, picture, onOpen, label, film, length, away }: { name: string; picture: number; onOpen: () => void; label?: string; film?: number; length?: number; away?: boolean }) {
  const [playing, setPlaying] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const { title, line } = billing(name);
  const card = plate(name);
  const [scene, setScene] = useState(false);
  const plated = card && !scene;
  const rest = () => { if (film && !matchMedia('(prefers-reduced-motion: reduce)').matches) timer.current = setTimeout(() => setPlaying(true), PREVIEW_WAIT_MS); };
  const leave = () => { clearTimeout(timer.current); setPlaying(false); };
  return <button className={`poster ${plated ? 'plate' : ''} ${playing ? 'playing' : ''}`} style={card?.style} disabled={away} aria-label={label} title={name} onClick={() => { leave(); onOpen(); }} onPointerEnter={rest} onPointerLeave={leave}>
    <img src={photoThumbUrl(picture)} alt="" loading="lazy" onLoad={(event) => { if (card) setScene(hasScene(event.currentTarget)); }} onError={(event) => { event.currentTarget.style.visibility = 'hidden'; }}/>
    {playing && film && <video src={`${photoVideoUrl(film)}#t=${Math.round((length ?? 0) * 0.3)}`} muted autoPlay playsInline/>}
    {plated && <span className="poster-number" aria-hidden="true">{card.number}</span>}
    <span className="poster-words" data-keep-language>{line && <small>{plated ? <><span className="unseen">{card.part} · </span>{card.series}</> : line}</small>}<strong>{title}</strong></span>
    {film && !away && <span className="poster-mark"><Play size={18} fill="currentColor"/></span>}
  </button>;
}

/** A collection's name is the owner's word (Snowflake is not snow), except the one Kanaa names. */
export const keepName = (name: string) => (name === LYRIC_VIDEOS ? {} : { 'data-keep-language': true });

const SPINES = 8;

/** A collection as a boxed set: a spine for each of its series, or the pictures of its videos. */
export function BoxedSet<T extends Shelved>({ collection, picture, onOpen }: { collection: Collection<T>; picture: (item: T) => number; onOpen: () => void }) {
  const { name, series, projects } = collection;
  const pictures = [...new Set(projects.filter((item) => !plate(item.name)).map(picture))].slice(0, SPINES);  // Those without a cover drop out as they fail; three fit.
  const spines = series.length > 1 || !pictures.length ? series.slice(0, SPINES).map((item) => ({ key: item, style: cloth(item), picture: 0 })) : pictures.map((id) => ({ key: String(id), style: cloth(name), picture: id }));
  return <article className="film"><button className="poster boxed" aria-label={`Open collection ${name}`} title={name} {...keepName(name)} onClick={onOpen}>
    <span className={`spines ${spines[0].picture ? 'pictures' : ''}`} style={cloth(name)} aria-hidden="true">{spines.map((spine) => <span key={spine.key} style={spine.style}>{spine.picture > 0 && <img src={photoThumbUrl(spine.picture)} alt="" onLoad={(event) => { if (contrast(event.currentTarget) < FLAT) event.currentTarget.parentElement!.style.display = 'none'; }} onError={(event) => { event.currentTarget.parentElement!.style.display = 'none'; }}/>}</span>)}</span>
    <span className="poster-words"><strong>{name}</strong></span></button>
    <div className="film-foot"><span>{series.length > 1 && <><span>{series.length}</span> <span>series</span> · </>}<span>{projects.length}</span> <span>videos</span></span></div>
  </article>;
}

/** The newest project, as the opening shot of the Studio. */
export function Hero({ project, watch, onOpen, note }: { project: Project; watch?: () => void; onOpen: () => void; note: ReactNode }) {
  const { title, line } = billing(project.name);
  const card = plate(project.name);
  const [scene, setScene] = useState(!card);
  const plated = card && !scene;
  const picture = project.media_type === 'image' ? photoImageUrl(project.media_id) : photoThumbUrl(project.media_id);
  return <section className={`hero ${plated ? 'plate' : ''}`} style={card?.style} aria-label={project.name}>
    <div className="hero-shot"><img src={picture} alt="" onLoad={(event) => { if (card) setScene(hasScene(event.currentTarget)); }}/>
      {!plated && project.media_type === 'video' && <video src={`${photoVideoUrl(project.media_id)}#t=2`} muted playsInline preload="metadata" aria-hidden="true"/>}</div>
    {plated && <span className="hero-number" aria-hidden="true">{card.number}</span>}
    <div className="hero-words"><p>{line && <span data-keep-language>{line}</span>}{note}</p><h1 data-keep-language>{title}</h1>
      <div><button className="hero-go" onClick={onOpen}><span>Continue editing</span></button>{watch && <button className="hero-watch" onClick={watch}><Play size={15} fill="currentColor"/><span>Watch</span></button>}</div></div>
  </section>;
}

/** The lights go down: one film on black. */
export function Theatre({ item, onClose }: { item: Photo; onClose: () => void }) {
  const { title, line } = billing(item.filename);
  const video = item.media_type === 'video';
  return <Dialog title={item.filename} className="theatre" onClose={onClose}>
    <div className="theatre-screen">{video ? <video src={photoVideoUrl(item.id)} controls autoPlay/> : <img src={photoImageUrl(item.id)} alt={item.filename}/>}</div>
    <footer><div data-keep-language><strong>{title}</strong><span>{[line, `${item.width} × ${item.height}`].filter(Boolean).join(' · ')}</span></div><a href={`/api/photos/${item.id}/download`} download aria-label="Download" title="Download"><ArrowDownToLine size={18}/></a><button aria-label="Close" title="Close" onClick={onClose}><X size={18}/></button></footer>
  </Dialog>;
}
