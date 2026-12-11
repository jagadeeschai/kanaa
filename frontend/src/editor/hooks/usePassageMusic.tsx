import { useEffect, useState, type RefObject } from 'react';
import { t } from '../../i18n';
import { duration, type Timeline } from '../../timeline/model';
import type { Passage } from '../../timeline/passageMusic';
import type { PlaybackEngine } from '../playback';
import PassageMusicDialog from '../dialogs/PassageMusicDialog';

type Review = { base: Timeline; passage: Passage; home: number };
type Audition = { timeline: Timeline };
export function usePassageMusic(timeline: Timeline | null, timelineRef: RefObject<Timeline | null>,
  engineRef: RefObject<PlaybackEngine>, playhead: { current: number }, showWords: () => void,
  setNote: (note: string) => void, change: (next: Timeline) => void) {
  const [musicReview, setMusicReview] = useState<Review | null>(null);
  const [audition, setAudition] = useState<Audition | null>(null);
  const reviewing = musicReview !== null && musicReview.base === timeline;
  const open = (passage: Passage | null) => {
    if (!timeline) return;
    if (!passage) {
      setNote(t('Select words in the transcript, a narration clip, or a caption first.'));
      showWords();
      return;
    }
    engineRef.current?.pause();
    setAudition(null);
    setMusicReview({ base: timeline, passage, home: playhead.current });
  };
  const closeMusicReview = () => {
    engineRef.current?.pause();
    if (musicReview) engineRef.current?.seek(musicReview.home);
    setAudition(null); setMusicReview(null);
  };
  const passageDialog = musicReview && <PassageMusicDialog base={musicReview.base} passage={musicReview.passage} stale={!reviewing} canPlay={Boolean(engineRef.current)}
      audition={next => setAudition({ timeline: next })} stop={() => { engineRef.current?.pause(); setAudition(null); }} close={closeMusicReview}
      apply={next => { if (timelineRef.current !== musicReview.base) return; closeMusicReview(); change(next); setNote(t('Music lowered. Undo restores the previous mix.')); }}/>;
  return { reviewing, audition, musicReview, open, passageDialog };
}

export function usePassagePlayback(engineRef: RefObject<PlaybackEngine>, musicReview: Review | null, audition: Audition | null, reviewing: boolean) {
  useEffect(() => {
    const engine = engineRef.current;
    if (!engine || !musicReview) return;
    if (!reviewing || !audition) { engine.pause(); return; }
    engine.playRange(Math.max(0, musicReview.passage.start - .4),
      Math.min(duration(musicReview.base), musicReview.passage.end + .4), true);
  }, [engineRef, musicReview, audition, reviewing]);
}
