/** How the simple editor behaves: which side panel is open, its heading, and when the lights go down. */
import { useEffect, useRef } from 'react';
import type { Photo } from '../../types/photo';
import { findBlur, findCaption, findClip, findSound, findText, mainLayer, type Timeline } from '../../timeline/model';
import { isSongVideo, SONG_LAYER_IDS } from '../../timeline/songSafe';
import { DOORS, useLightsDown, type Door } from './EasyShell';
import { ez } from './easy-words';

type Input = {
  easy: boolean; playing: boolean; timeline: Timeline | null; selectedId: string | null; mediaById: Map<number, Photo>;
  leftTab: string; panelOpen: boolean; /** Nothing in the project yet, and its shape is chosen. */ waiting: boolean;
  setLeftTab: (tab: Door) => void; setPanelOpen: (open: boolean) => void; closeLayerSettings: () => void; setNote: (note: string) => void;
};

/** What the panel calls the selected item. */
export function pickedTitle(timeline: Timeline, id: string, mediaById: Map<number, Photo>): string | null {
  const clip = findClip(timeline, id), text = findText(timeline, id);
  if (clip) return mediaById.get(clip.media_id)?.media_type === 'video' && !clip.living ? 'Video' : 'Picture';
  if (text) return text.text.graphic ? 'Graphic' : SONG_LAYER_IDS.has(text.layer.id) ? 'Lyric' : 'Title';
  return findCaption(timeline, id) ? 'Caption' : findBlur(timeline, id) ? 'Hidden area' : findSound(timeline, id) ? 'Sound' : timeline.layers.some((layer) => layer.items.some((item) => item.id === id)) ? 'Settings' : null;
}

export function useEasyEditor({ easy, playing, timeline, selectedId, mediaById, leftTab, panelOpen, waiting, setLeftTab, setPanelOpen, closeLayerSettings, setNote }: Input) {
  const wasEasy = useRef(easy);
  useEffect(() => {
    if (easy) { setPanelOpen(false); closeLayerSettings(); if (!wasEasy.current) setNote(''); } else if (wasEasy.current) { setPanelOpen(true); setNote(ez('All tools are on. To come back: Settings, then Easy.')); }
    wasEasy.current = easy;
  }, [easy]);
  // An empty project opens on its pictures, the first thing it needs.
  useEffect(() => { if (easy && waiting) { setLeftTab('media'); setPanelOpen(true); } }, [easy, waiting]);
  const door: Door | null = easy && panelOpen ? DOORS.find((item) => item.tab === leftTab)?.tab ?? null : null;
  const picked = timeline && selectedId ? pickedTitle(timeline, selectedId, mediaById) : null;
  return {
    door, picked: !door && picked !== null, dim: useLightsDown(easy && playing),
    title: door ? DOORS.find((item) => item.tab === door)!.label : picked ?? 'Settings',
    // Another copy of a picture would push every later one out of time with the song.
    canCopy: !(timeline && isSongVideo(timeline) && mainLayer(timeline).items.some((clip) => clip.id === selectedId)),
    openDoor: (next: Door | null) => { if (next) setLeftTab(next); setPanelOpen(Boolean(next)); },
  };
}
