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

const HARDWARE_MBPS: Record<number, number> = { 720: 9, 1080: 16, 1440: 28, 2160: 50 };
/** About how big the file is, in megabytes. */
export const fileSize = (seconds: number, quality: number) => Math.round(seconds * (HARDWARE_MBPS[quality] ?? 16) / 8);

/** The stretch for a status: the song's first chorus, or a minute from where the person is in the video. */
export function statusRange(timeline: Timeline, now: number): { range: [number, number]; chorus: boolean } {
  const total = duration(timeline), sections = chorusSections(timeline);
  if (sections.length) return { range: shortRange(sections, total), chorus: true };
  const start = Math.max(0, Math.min(now, total - Math.min(STATUS_MOST, total) / 2));
  return { range: [Math.round(start * 1000) / 1000, Math.min(total, start + STATUS_MOST)], chorus: false };
}
