import { useCallback, useEffect, useMemo, useRef, type Dispatch, type SetStateAction } from 'react';
import { getPhoto, listPhotos } from '../../api/client';
import type { Photo } from '../../types/photo';
import type { SourceFacts } from '../../timeline/model';

const AT_ONCE = 6;
/** How many the library gives at a time (the most the route allows). */
export const LIBRARY_PAGE = 500;

/** The library's older media, after the first page has shown: search and folders then cover everything. */
export async function loadRestOfLibrary(total: number, setMedia: Dispatch<SetStateAction<Photo[]>>, stopped: () => boolean) {
  for (let offset = LIBRARY_PAGE; offset < total && !stopped(); offset += LIBRARY_PAGE) {
    const { photos } = await listPhotos({ collection: 'imports', limit: LIBRARY_PAGE, offset });
    if (stopped() || !photos.length) return;
    setMedia((current) => { const known = new Set(current.map((item) => item.id)); return [...current, ...photos.filter((item) => !known.has(item.id))]; });
  }
}

/** Every media item a timeline names, wherever it names it: clips, backgrounds, a living picture's photo, sounds. */
export function mediaUsed(value: unknown, found = new Set<number>()): Set<number> {
  if (Array.isArray(value)) value.forEach((each) => mediaUsed(each, found));
  else if (value && typeof value === 'object') for (const [key, each] of Object.entries(value)) {
    if (typeof each === 'number' && (key === 'media_id' || key.endsWith('_media_id'))) found.add(each);
    else mediaUsed(each, found);
  }
  return found;
}

/** The library list starts with only the newest media. Whatever else the timeline uses is looked up here by its id at once: without
 *  it the editor can't tell a photo from a video, so the clip has no name, no preview and few settings. Gives the media
 *  by id, and the facts the timeline's maths needs. */
export function useUsedMedia(timeline: unknown, media: Photo[], setMedia: Dispatch<SetStateAction<Photo[]>>) {
  const asked = useRef(new Set<number>());
  useEffect(() => {
    if (!timeline) return;
    const known = new Set(media.map((item) => item.id));
    const missing = [...mediaUsed(timeline)].filter((id) => !known.has(id) && !asked.current.has(id));
    if (!missing.length) return;
    missing.forEach((id) => asked.current.add(id));  // Asked once: one that was deleted is not asked for on every edit.
    void (async () => {
      for (let from = 0; from < missing.length; from += AT_ONCE) {
        const answers = await Promise.allSettled(missing.slice(from, from + AT_ONCE).map((id) => getPhoto(id)));
        const items = answers.flatMap((answer) => (answer.status === 'fulfilled' ? [answer.value] : []));
        if (items.length) setMedia((current) => [...current, ...items.filter((item) => !current.some((entry) => entry.id === item.id))]);
      }
    })();
  }, [timeline, media, setMedia]);
  const mediaById = useMemo(() => new Map(media.map((item) => [item.id, item])), [media]);
  const facts = useCallback((id: number): SourceFacts | undefined => {
    const item = mediaById.get(id);
    return item && { media_id: id, media_type: item.media_type === 'video' ? 'video' : 'image', duration: item.duration, width: item.width, height: item.height };
  }, [mediaById]);
  return { mediaById, facts };
}
