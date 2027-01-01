/** The people in a photo moving by themselves (people_moves.py): to the beat of the song, and what they hold. */
import { beatSound, timelineBeats } from './beats.ts';
import { clipLength, findClip, type Act, type ActStyle, type Clip, type Place, type Timeline } from './model.ts';
import type { LivingChoice } from './living.ts';
import { centred } from './simple-pictures.ts';

export const ACTS: { id: ActStyle | 'none'; label: string; /** Where there is little room. */ short: string; about: string }[] = [
  { id: 'none', label: 'Still', short: 'Still', about: 'They stay as they are in the picture.' },
  { id: 'eyes', label: 'Only their eyes', short: 'Eyes', about: 'They blink and look about, and their heads stay still. Best for a face close up.' },
  { id: 'gentle', label: 'Gently', short: 'Gently', about: 'They breathe, sway a little, blink and look about, and the wind moves hair and clothes.' },
  { id: 'beat', label: 'To the beat', short: 'Beat', about: 'They bounce and nod to the song, and strike with what they hold.' },
  { id: 'pull', label: 'Pull together', short: 'Pull', about: 'They all lean back and heave together, on every second beat.' },
];
export const MOST_HELD = 4;
/** Whether people who move so follow the song. */
export const hearsBeat = (act: { style: ActStyle } | null | undefined) => act?.style === 'beat' || act?.style === 'pull';
export const actOf = (choice: { act?: Act | null } | null | undefined): ActStyle | 'none' => choice?.act?.style ?? 'none';
export function withAct(choice: LivingChoice, style: ActStyle | 'none', changes: Partial<Act> = {}): LivingChoice {
  const { act, ...rest } = choice;
  return style === 'none' ? rest : { ...rest, act: { amount: 1, beats: [], holds: [], light: false, ...act, style, ...changes } };
}
export const withHolds = (choice: LivingChoice, holds: Place[]): LivingChoice => (choice.act ? withAct(choice, choice.act.style, { holds, light: holds.length > 0 && choice.act.light }) : choice);

const round = (value: number) => Math.round(value * 1000) / 1000;
/** The song's beats (timeline seconds) as seconds into a made video that plays from `start`, from its own second `from` on. */
export const beatsInto = (beats: number[], start: number, from: number, speed: number, seconds: number) => beats.map((beat) => round(from + (beat - start) * speed)).filter((beat) => beat >= 0 && beat <= seconds);
/** The choice with the beats the clip will hear. `shot`: the video is a little longer than the clip and is shown from its middle. */
export function onBeat(choice: LivingChoice, timeline: Timeline, clipId: string, seconds: number, beats: number[], shot = false): LivingChoice {
  const clip = findClip(timeline, clipId), style = choice.act?.style;
  if (!clip || !style || !hearsBeat(choice.act)) return choice;
  const shown = shot ? centred(clipLength(clip), seconds) : { in: 0, speed: 1 };
  return withAct(choice, style, { beats: beatsInto(beats, clip.start, shown.in, shown.speed, seconds) });
}
/** The same, asking `ask` for the beats of the project's song; without a song they keep a steady time of their own. */
export async function hearing(choice: LivingChoice, timeline: Timeline, clipId: string, seconds: number, shot: boolean, ask: (song: string) => Promise<{ beats: number[] }>): Promise<LivingChoice> {
  const song = beatSound(timeline);
  if (!hearsBeat(choice.act)) return choice;
  const beats = song ? await ask(song.asset_id).then((found) => timelineBeats(song, found.beats)).catch(() => []) : [];
  return onBeat(choice, timeline, clipId, seconds, beats, shot);
}
/** Whether the song now beats elsewhere than when the people of this clip were made to move: the clip or the song was moved. */
export function offBeat(clip: Clip, beats: number[] | null): boolean {
  const act = clip.living?.act;
  if (!act || !hearsBeat(act) || !beats?.length) return false;
  const heard = beatsInto(beats, clip.start, clip.in, clip.speed, clip.out).filter((beat) => beat >= clip.in);
  return heard.some((beat) => !act.beats.some((made) => Math.abs(made - beat) < 0.07));
}
