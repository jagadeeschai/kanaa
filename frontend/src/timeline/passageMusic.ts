import { audioLayers, findCaption, findSound, mainLayer, soundLength, type MusicDip, type Timeline } from './model.ts';
import { tokenTime, type Token } from './words.ts';

export type Passage = { start: number; end: number; text: string; voiceId?: string };

export function selectedPassage(timeline: Timeline, tokens: Token[], keys: Set<string>, selected: string | null): Passage | null {
  const clips = new Map(mainLayer(timeline).items.map(clip => [clip.id, clip]));
  const words = tokens.filter(token => keys.has(token.key) && token.text && clips.has(token.clipId));
  if (words.length) {
    const first = words[0], last = words[words.length - 1];
    return { start: tokenTime(clips.get(first.clipId)!, first.from), end: tokenTime(clips.get(last.clipId)!, last.to), text: words.map(word => word.text).join(' ') };
  }
  const spoken = findSound(timeline, selected);
  if (spoken && /^(narration|voice)(?:\s|$)/i.test(spoken.layer.name ?? '')) {
    const { sound } = spoken;
    return { start: sound.start, end: sound.start + soundLength(sound), text: sound.name, voiceId: sound.id };
  }
  const item = findCaption(timeline, selected)?.caption;
  return item ? { start: item.start, end: item.start + item.length, text: item.words.map(word => word.w).join(' ') } : null;
}

export function passageSounds(timeline: Timeline, passage: Passage) {
  return audioLayers(timeline).filter(layer => !layer.locked && !layer.hidden && !layer.muted && layer.volume !== 0
    && !/^(narration|voice)(?:\s|$)/i.test(layer.name ?? '')).flatMap(layer => layer.items
    .filter(sound => sound.id !== passage.voiceId && !sound.muted && sound.volume > 0 && sound.start < passage.end && sound.start + soundLength(sound) > passage.start)
    .map(sound => ({ id: sound.id, label: [layer.name, sound.name].filter(Boolean).join(' · ') || sound.id })));
}

export function withMusicDips(timeline: Timeline, dips: Record<string, MusicDip[]>): Timeline {
  return { ...timeline, layers: timeline.layers.map(layer => layer.kind !== 'audio' ? layer : {
    ...layer, items: layer.items.map(sound => dips[sound.id] ? { ...sound, music_dips: dips[sound.id] } : sound),
  }) };
}

/** Lower music here: half level, eased over DIP_RAMP into and out of each passage. As timeline_service.sound_steps. */
export const DIP_GAIN = 0.5, DIP_RAMP = 0.08;
export function passageMusicGain(dips: { start: number; end: number }[] | undefined, sourceTime: number): number {
  const depth = Math.max(0, ...(dips ?? []).map(dip => Math.min(1, Math.max(0, Math.min((sourceTime - dip.start) / DIP_RAMP, (dip.end - sourceTime) / DIP_RAMP)))));
  return 1 - (1 - DIP_GAIN) * depth;
}
