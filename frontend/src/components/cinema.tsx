import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowDownToLine, Play, X } from 'lucide-react';
import { photoImageUrl, photoThumbUrl, photoVideoUrl, type Project } from '../api/client';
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

const PREVIEW_WAIT_MS = 450;  // Passing over a row should not start every video in it.

/** One film as a poster. `film` plays it, silent, while the pointer rests on it. */
export function Poster({ name, picture, onOpen, label, film, length, away }: { name: string; picture: number; onOpen: () => void; label?: string; film?: number; length?: number; away?: ReactNode }) {
  const [playing, setPlaying] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const { title, line } = billing(name);
  const rest = () => { if (film && !matchMedia('(prefers-reduced-motion: reduce)').matches) timer.current = setTimeout(() => setPlaying(true), PREVIEW_WAIT_MS); };
  const leave = () => { clearTimeout(timer.current); setPlaying(false); };
  return <button className={`poster ${playing ? 'playing' : ''}`} disabled={Boolean(away)} aria-label={label} title={name} onClick={() => { leave(); onOpen(); }} onPointerEnter={rest} onPointerLeave={leave}>
    <img src={photoThumbUrl(picture)} alt="" loading="lazy" onError={(event) => { event.currentTarget.style.visibility = 'hidden'; }}/>
    {playing && film && <video src={`${photoVideoUrl(film)}#t=${Math.round((length ?? 0) * 0.3)}`} muted autoPlay playsInline/>}
    <span className="poster-words" data-keep-language>{line && <small>{line}</small>}<strong>{title}</strong></span>
    <span className="poster-mark">{away ?? <Play size={18} fill="currentColor"/>}</span>
  </button>;
}

/** The newest project, as the opening shot of the Studio. */
export function Hero({ project, watch, onOpen, note }: { project: Project; watch?: () => void; onOpen: () => void; note: ReactNode }) {
  const { title, line } = billing(project.name);
  const picture = project.media_type === 'image' ? photoImageUrl(project.media_id) : photoThumbUrl(project.media_id);
  return <section className="hero" aria-label={project.name}>
    <div className="hero-shot" key={project.id}><img src={picture} alt=""/></div>
    <div className="hero-words"><p>{line && <span data-keep-language>{line}</span>}{note}</p><h1 data-keep-language>{title}</h1>
      <div><button className="hero-go" onClick={onOpen}><Play size={17} fill="currentColor"/><span>Continue editing</span></button>{watch && <button className="hero-watch" onClick={watch}>Watch</button>}</div></div>
  </section>;
}

/** The lights go down: one film on black, lit only by its own colours. */
export function Theatre({ item, onClose }: { item: Photo; onClose: () => void }) {
  const { title, line } = billing(item.filename);
  const video = item.media_type === 'video';
  return <Dialog title={item.filename} className="theatre" onClose={onClose}>
    <img className="theatre-glow" src={photoThumbUrl(item.id)} alt=""/>
    <div className="theatre-screen">{video ? <video src={photoVideoUrl(item.id)} controls autoPlay/> : <img src={photoImageUrl(item.id)} alt={item.filename}/>}</div>
    <footer><div data-keep-language><strong>{title}</strong><span>{[line, `${item.width} × ${item.height}`].filter(Boolean).join(' · ')}</span></div><a href={`/api/photos/${item.id}/download`} download aria-label="Download" title="Download"><ArrowDownToLine size={18}/></a><button aria-label="Close" title="Close" onClick={onClose}><X size={18}/></button></footer>
  </Dialog>;
}
