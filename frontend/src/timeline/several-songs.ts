/**
 * Several songs overnight: what the window (components/SeveralSongs.tsx) works out before it asks the backend
 * (app/services/song_batch_service.py) for anything. No page in here, so it is tested by itself.
 */
import { hasLyricTimings } from '../utils/lyrics.ts';
import { picturesWanted, readSongLyrics, songTitle, type SceneToMake } from './song-video.ts';

export type Names = { song_by: string; music: string; singers: string; presented_by: string };
/** `own`: its own style, as ownStyle reads it; empty for the one all the songs share. */
export type DraftSong = { key: string; file: string; name: string; asset: string; seconds: number; words: string; own: string; credits: Partial<Names>; photos: number[] };
type Mood = 'romantic' | 'energetic' | 'calm';
type From = { project_id: number } | { style_id: string };

export type BatchScene = SceneToMake & { lines: string[] };
export type BatchSong = { id: string; name: string; seconds: number; state: 'waiting' | 'working' | 'ready' | 'done' | 'failed' | 'stopped'; step: 'listen' | 'plan' | 'pictures' | 'make' | null;
  note: string | null; unsure: number; project_id: number | null; progress: number; phase: string | null; missing: number; scenes: BatchScene[] };
export type Batch = { id: string; state: 'working' | 'look' | 'finished'; ai: boolean; songs: BatchSong[] };
export type Room = { free: number; spare: number; a_second: number };
/** What the person decided about one song's pictures. */
export type Look = { swapped: Record<number, number>; again: Record<number, string> };

export const MOST_SONGS = 20;
export const isLyricsFile = (file: string) => /\.(lrc|srt|txt)$/i.test(file);
const plain = (file: string) => songTitle(file).toLocaleLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, '');

/** Lyric files laid beside the songs of the same name; a single one left over goes to the single song without words. `left`: files that fit no song. */
export function matchWords(songs: { key: string; file: string; words: string }[], files: { file: string; text: string }[]): { words: Record<string, string>; left: string[] } {
  const words: Record<string, string> = {};
  const free = () => songs.filter((song) => words[song.key] === undefined);
  const only = <T,>(found: T[]) => (found.length === 1 ? found[0] : undefined);
  let left = files;
  const pass = (fits: (song: string, file: string) => boolean) => {
    left = left.filter(({ file, text }) => {
      const song = only(free().filter((each) => fits(plain(each.file), plain(file))));
      if (song) words[song.key] = text;
      return !song;
    });
  };
  pass((song, file) => song === file);
  pass((song, file) => song.length > 2 && file.length > 2 && (song.startsWith(file) || file.startsWith(song)));  // நிலா வா lyrics.txt
  const bare = only(free().filter((song) => !song.words.trim()));
  if (bare && left.length === 1) { words[bare.key] = left[0].text; left = []; }
  return { words, left: left.map((each) => each.file) };
}

/** How many sung lines a song's words have, and whether they came with times. None when there are no words yet. */
export function wordsOf(song: Pick<DraftSong, 'words' | 'seconds'>): { lines: number; timed: boolean } | null {
  if (!song.words.trim()) return null;
  try {
    const { cues, lines } = readSongLyrics(song.words, song.seconds);
    return cues.length || lines.length ? { lines: cues.length || lines.length, timed: hasLyricTimings(song.words) } : null;
  } catch { return null; }
}

export const picturesFor = (song: DraftSong) => picturesWanted(song.seconds, wordsOf(song)?.lines ?? 1);
export const allPictures = (songs: DraftSong[]) => songs.reduce((sum, song) => sum + picturesFor(song), 0);

/** 'calm', 'style:<id>' or 'video:<id>'; empty for the shared one. */
export function ownStyle(own: string, shared: { feel: Mood; like: From | null }): { feel: Mood; like: From | null } {
  if (own.startsWith('style:')) return { feel: shared.feel, like: { style_id: own.slice(6) } };  // Its mood is read from the style by the backend.
  if (own.startsWith('video:')) return { feel: shared.feel, like: { project_id: Number(own.slice(6)) } };
  return own ? { feel: own as Mood, like: null } : shared;
}

/** Gigabytes these songs will take, and whether they fit beside what this Mac should keep free. */
export function space(songs: { seconds: number }[], room: Room): { needs: number; free: number; fits: boolean } {
  const bytes = songs.reduce((sum, song) => sum + song.seconds, 0) * room.a_second;
  return { needs: Math.max(1, Math.ceil(bytes / 1e9)), free: Math.floor(room.free / 1e9), fits: room.free - room.spare >= bytes };
}

export const songBody = (song: DraftSong, shared: { feel: Mood; like: From | null }) => ({
  name: song.name.trim(), asset_id: song.asset, seconds: song.seconds, ...readSongLyrics(song.words, song.seconds), ...ownStyle(song.own, shared),
  credits: Object.fromEntries(Object.entries(song.credits).filter(([, name]) => name?.trim())), photos: song.photos,
});

/** Pictures turned down over all the songs: what the next press will make. */
export const turnedDown = (looks: Record<string, Look>) => Object.values(looks).reduce((sum, look) => sum + Object.keys(look.again).length, 0);
/** What Try again would have to make for the songs that did not finish. */
export const leftToMake = (batch: Batch) => batch.songs.filter((song) => song.state === 'failed' || song.state === 'stopped').reduce((sum, song) => sum + song.missing, 0);
export const countOf = (batch: Batch, state: BatchSong['state']) => batch.songs.filter((song) => song.state === state).length;
