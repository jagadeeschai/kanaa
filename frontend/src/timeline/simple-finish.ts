/** Where a finished video is going, and what each place needs. The project itself is never changed. */
import { chorusSections, shortRange } from './song-sections.ts';
import { duration, type Format, type Timeline } from './model.ts';

export type Place = 'big' | 'send' | 'status';
/** `quality` is the short side in pixels; `status` is a tall piece of the video, made by shorts.py. */
export type Showing = { id: Place; label: string; about: string; quality: number };
const STATUS_MOST = 60, STATUS_LEAST = 5;
const isTall = (format: Format) => format.height > format.width * 1.05;

export function showings(timeline: Timeline): Showing[] {
  const tall = isTall(timeline.format), short = Math.min(timeline.format.width, timeline.format.height);
  return [
    tall ? { id: 'big', label: 'Reels and Shorts', about: 'The whole video, sharp', quality: Math.max(1080, short) } : { id: 'big', label: 'YouTube or TV', about: 'The whole video, sharp', quality: Math.max(1080, short) },
    { id: 'send', label: 'Family and friends', about: 'The whole video, a smaller file', quality: 720 },
    ...(!tall && duration(timeline) >= STATUS_LEAST ? [{ id: 'status' as const, label: 'Status, Reels or Shorts', about: 'A tall piece, up to a minute', quality: 1080 }] : []),
  ];
}

/** Megabits a second of a fast export, by its short side: as gpu_export.py and timeline_service.py ask for. */
const hardwareMbps = (short: number) => ({ 720: 9, 1080: 16, 1440: 28 } as Record<number, number>)[short] ?? (short >= 2160 ? 50 : Math.round(short * 0.015));
/** What the slower, smaller export came to at 1080p, in megabytes a second. It has no set rate, so it is only a guess by the picture's area. */
const SMALLER_1080 = 1.1;
/** About how big the file is, in megabytes. The fast rate is already for that size of picture. */
export const fileSize = (seconds: number, quality: number, fast = true) => Math.round(seconds * (fast ? hardwareMbps(quality) / 8 : SMALLER_1080 * (quality / 1080) ** 2));
/** 1.6 GB, 522 MB. */
export const sizeText = (megabytes: number) => (megabytes >= 1000 ? `${(megabytes / 1000).toFixed(1)} GB` : `${megabytes} MB`);

/** The stretch for a status: the song's first chorus, or a minute from where the person is in the video. */
export function statusRange(timeline: Timeline, now: number): { range: [number, number]; chorus: boolean } {
  const total = duration(timeline), sections = chorusSections(timeline);
  if (sections.length) return { range: shortRange(sections, total), chorus: true };
  const start = Math.max(0, Math.min(now, total - Math.min(STATUS_MOST, total) / 2));
  return { range: [Math.round(start * 1000) / 1000, Math.min(total, start + STATUS_MOST)], chorus: false };
}
