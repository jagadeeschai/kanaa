/**
 * Song to video: what the window (components/SongVideo.tsx) works out before it asks the backend
 * (app/api/song_video_routes.py) for anything. No page in here, so it is tested by itself.
 */
import { buildLyricTimeline, hasLyricTimings, plainLyricLines } from '../utils/lyrics.ts';

export type Cue = { text: string; start: number; end: number; review?: boolean };
export type Heard = { cues: Cue[]; language: string; coverage: number; unsure: number; voice: boolean };
export type PlannedScene = { start: number; lines: string[]; visual: string };
export type Plan = { bible: string; by: 'ai' | 'kanaa'; note: string | null; scenes: PlannedScene[] };
export type Rest = 'again' | 'ai';
export type SceneToMake = { start: number; visual: string; media_id: number | null; drawn: boolean };

/** Every line with its time when the lyrics came with times, else only the lines, to be found in the song. */
export function readSongLyrics(text: string, seconds: number): { cues: Cue[]; lines: string[] } {
  if (hasLyricTimings(text)) return { cues: buildLyricTimeline(text, seconds).map(({ text: words, start, end }) => ({ text: words, start, end })), lines: [] };
  return { cues: [], lines: plainLyricLines(text) };
}

/** The song's name from its file: without the ending, a maker after "by", a copy's number or underscores. */
export function songTitle(file: string): string {
  return file.replace(/\.[a-z0-9]{2,5}$/i, '').replace(/_+/g, ' ').replace(/\s*\(\d+\)\s*$/, '').replace(/\s+by\s+\S+\s*$/i, '').replace(/^\d{1,3}\s*[-.]\s+/, '').trim().slice(0, 100);
}

const LEAST = 3, MOST = 8, EACH = 27;
/** How many pictures this song wants, as song_story_service.how_many counts them. */
export const picturesWanted = (seconds: number, lines: number) => Math.max(1, Math.min(lines, MOST, Math.max(LEAST, Math.round(seconds / EACH))));

/** How many scenes to plan: what the song wants, or one for each photo when there are more of them. */
export const scenesToPlan = (wanted: number, photos: number, lines: number) => Math.min(60, Math.max(1, lines), Math.max(wanted, photos));

/** The photos laid over the scenes in their order; what is left is shown from the first photo again, or left to be made. `made`: pictures an earlier try paid for, by scene. */
export function fillScenes(scenes: PlannedScene[], photos: number[], rest: Rest, made: Record<number, number> = {}): SceneToMake[] {
  return scenes.map((scene, n) => {
    const own = n < photos.length ? photos[n] : rest === 'again' && photos.length ? photos[n % photos.length] : null;
    return { start: scene.start, visual: scene.visual, media_id: own ?? made[n] ?? null, drawn: own === null && made[n] !== undefined };
  });
}
export const toMake = (scenes: SceneToMake[]) => scenes.filter((scene) => scene.media_id === null).length;

/** What the listening is worth, in words: nothing to say, some lines to check, or most of them guessed. */
export function trust(heard: Heard): 'good' | 'check' | 'poor' {
  return heard.unsure === 0 ? 'good' : heard.unsure > heard.cues.length * 0.6 ? 'poor' : 'check';
}
