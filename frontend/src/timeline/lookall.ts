/**
 * Use these looks on every clip: the Cinematic tab's looks, given to every clip on the main track at once, so a whole
 * song edit gets one film look in one click. Each clip keeps its own colour match (who it matches is its own choice);
 * shake on the beat takes the beats inside each clip (none: no shake there). Clips that cannot have looks (reversed,
 * ramped, frozen) are left alone. Clips that already have exactly these looks are skipped, so nothing is made twice.
 */
import { hitsFor } from './beatsync.ts';
import { mainLayer, type Timeline } from './model.ts';
import { cannotLook, looksOf, originalPart, withLook, withoutLook, type Look } from './stack.ts';
import { canStop, isPlain, ringed, STOP, stopAt } from './video-magic.ts';

export function looksForEvery(timeline: Timeline, looks: Look[], beats: number[], /** The video they were chosen on. */ media?: number): { clipId: string; looks: Look[] }[] {
  const shared = withoutLook(looks, 'match');
  return mainLayer(timeline).items.flatMap((clip) => {
    if (cannotLook(clip, 'atmosphere')) return [];
    let mine = shared;
    const own = looksOf(clip).find((look) => look.kind === 'match');
    if (own) mine = withLook(mine, own);
    // Whom light and dust are for is a moment and a place in one video; where that is not seen they are for its largest group.
    const part = originalPart(clip), magic = mine.find((look) => look.kind === 'magic');
    if (magic?.kind === 'magic') {
      const { who, place: _, freeze, ...rest } = magic, here = part.media === media ? who?.filter(([at]) => at >= part.start && at <= part.end) : [];
      // Time stops at the same moment of the same video, and about a third into any other.
      const at = freeze && (part.media === media && freeze[0] >= part.start && freeze[0] <= part.end - STOP.room ? freeze[0] : stopAt(clip, -1));
      const own = { ...rest, ...(here?.length ? { who: here } : {}), ...(freeze && canStop(clip) ? { freeze: [at!, freeze[1]] as [number, number] } : {}) };
      mine = isPlain(own) ? withoutLook(mine, 'magic') : ringed(timeline, clip, withLook(mine, own));  // Each ring shows the scene beside its own clip.
    }
    const shake = mine.find((look) => look.kind === 'shake');
    if (shake?.kind === 'shake' && shake.preset === 'beat') {
      const hits = hitsFor(clip, beats);
      mine = hits.length ? withLook(mine, { ...shake, hits }) : withoutLook(mine, 'shake');
    }
    return JSON.stringify(mine) === JSON.stringify(looksOf(clip)) ? [] : [{ clipId: clip.id, looks: mine }];
  });
}
