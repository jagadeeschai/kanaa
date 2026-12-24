/** What a release pack is made of (backend release_service.py makes it): the Shorts' stretches and the words to post. */
import { credits as layersCredits, lyricCaptions, type CaptionTrack } from '../publish/youtube-details.ts';
import { duration, type Timeline } from './model.ts';
import { chorusSections, lyricLines, sectionStarts, SHORT_LEAD, SHORT_LEAST, SHORT_TAIL, shortRange } from './song-sections.ts';

export type Piece = 'wide' | 'tall' | 'shorts' | 'thumbnails' | 'words';
export type Post = { title: string; description: string; hashtags: string[] };
export type ReleaseWords = { ta: Post; en: Post; credits: string; captions: Pick<CaptionTrack, 'language' | 'srt'>[] };
export type Stretch = { range: [number, number]; chorus: boolean };
export type ReleaseMade = { folder: string; folder_name: string; files: string[]; problems: { piece: Piece | 'ai'; why: string }[]; tall_project_id: number | null };

export const MOST_SHORTS = 3;
const LONG = 40;  // A Short that is not the chorus ends with the last whole line inside this many seconds.
const TAMIL = /[\u0B80-\u0BFF]/;
const round = (value: number) => Math.round(value * 1000) / 1000;

/** Up to three stretches that don't overlap: the chorus, then how the song begins, then other parts, each cut at whole lines. */
export function shortStretches(timeline: Timeline): Stretch[] {
  const total = duration(timeline), lines = lyricLines(timeline), chosen: Stretch[] = [];
  const add = (range: [number, number], chorus = false) => {
    if (chosen.length < MOST_SHORTS && range[1] - range[0] >= SHORT_LEAST - 0.01 && chosen.every((each) => range[1] <= each.range[0] || range[0] >= each.range[1])) chosen.push({ range, chorus });
  };
  const choruses = chorusSections(timeline);
  // The longest: a line sung again on its own, over the opening credits, counts as a chorus too.
  const best = choruses.reduce((one, other) => (one && one[1] - one[0] >= other[1] - other[0] - 0.5 ? one : other), choruses[0]);
  if (best) add(shortRange([best], total), true);
  const from = (first: number) => {
    const start = Math.max(0, first - SHORT_LEAD);
    // It stops before a stretch already chosen, never in the middle of a line.
    const wall = Math.min(total, start + LONG, ...chosen.map((each) => each.range[0]).filter((at) => at > start));
    const last = lines.filter((line) => line.start >= first - 1e-6 && line.start + line.length <= wall + 1e-6).pop();
    if (last) add([round(start), round(Math.min(wall, last.start + last.length + SHORT_TAIL))]);
  };
  const starts = sectionStarts(timeline);
  starts.forEach(from);
  // A song without pauses has few parts: any line may begin one.
  if (chosen.length < MOST_SHORTS) lines.forEach((line) => from(line.start));
  return chosen;
}

/** The song's own name: from its opening credits, else the project's name without what kind of video it is. */
export function songName(projectName: string, timeline: Timeline): string {
  const opening = timeline.layers.flatMap((layer) => (layer.kind === 'text' ? layer.items : [])).find((item) => item.id === 'credit-open-1' || item.id === 'signature-song');
  const said = opening?.text.split('\n')[0].trim();
  return (said || projectName.split(/\s+[–—]\s+/)[0].trim() || projectName).slice(0, 100);
}

/** The credits once: a video often says them at both its beginning and its end. */
function creditText(timeline: Timeline): string {
  const parts = layersCredits(timeline, '\n\n').split(/\n\s*\n/).map((part) => part.trim());
  return parts.filter((part, n) => part && parts.indexOf(part) === n).join('\n\n');
}

/** Words to post in Tamil and in English, from the project alone. */
export function postWords(song: string, timeline: Timeline): ReleaseWords {
  const flat = (text: string) => text.replace(/\s+/g, ' ').trim(), bare = (text: string) => flat(text.replace(/[^\p{L}\p{M}\p{N}\s]/gu, ' '));
  const lines = lyricLines(timeline).filter((line, index, all) => all.findIndex((other) => bare(other.text) === bare(line.text)) === index).slice(0, 4);
  const own = lines.map((line) => flat(line.text)), english = lines.map((line) => flat(line.subtitle ?? '')).filter((text) => text && !TAMIL.test(text));
  const tamil = own.some((text) => TAMIL.test(text));
  const tag = `#${song.replace(/[^\p{L}\p{M}\p{N}]/gu, '')}`;
  return {
    ta: { title: `${song} | ${tamil ? 'தமிழ் பாடல் வரிகள்' : 'பாடல் வரிகள்'}`, description: [`“${song}” பாடல், வரிகளுடன்.`, own.join('\n')].filter(Boolean).join('\n\n'), hashtags: [tag, ...(tamil ? ['#தமிழ்பாடல்', '#தமிழ்'] : []), '#பாடல்வரிகள்'] },
    en: { title: `${song} | ${tamil ? 'Tamil Lyric Video' : 'Lyric Video'}`, description: [`“${song}”, a ${tamil ? 'Tamil song' : 'song'} with its lyrics.`, (english.length ? english : own).join('\n')].filter(Boolean).join('\n\n'), hashtags: [tag, ...(tamil ? ['#TamilSong', '#TamilLyrics'] : []), '#LyricVideo'] },
    credits: creditText(timeline), captions: lyricCaptions(timeline, lyricLines(timeline)).map(({ language, srt }) => ({ language, srt })),
  };
}

/** All the AI is given when it is asked to write the words: names and lyrics, never media. */
export function postSummary(song: string, timeline: Timeline) {
  return { format: 'lyric video', music: song, titles: creditText(timeline).split('\n').filter(Boolean), captions: lyricLines(timeline).map((line) => line.text.replace(/\n/g, ' ')) };
}
