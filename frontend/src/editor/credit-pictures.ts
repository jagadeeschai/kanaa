/** Pictures made ready for credits (portrait_service.py): a person's round cameo, or one whole picture, as a photo or a
 * line drawing. Made on this Mac once for each photo, so asking again answers at once. */
import { requestJson } from '../api/client';
import type { Photo } from '../types/photo';
import type { CreditRole, ReadyPicture } from '../timeline/film-credits';

const ready = (item: Photo): ReadyPicture => ({ media_id: item.id, width: item.width || 960, height: item.height || 960 });
export const creditPicture = (id: number, style: 'photo' | 'drawing', frame: 'round' | 'whole') => requestJson<Photo>(`/api/photos/${id}/portrait`, { method: 'POST', body: JSON.stringify({ style, frame }) });

/** Every person's cameo, by the photo it was made from. `found` hears of each made picture, so the preview can play it. */
export async function cameos(roles: CreditRole[], drawing: boolean, found: (item: Photo) => void): Promise<Map<number, ReadyPicture>> {
  const made = new Map<number, ReadyPicture>();
  for (const id of new Set(roles.flatMap((role) => (role.picture ? [role.picture] : [])))) {
    const item = await creditPicture(id, drawing ? 'drawing' : 'photo', 'round');
    found(item); made.set(id, ready(item));
  }
  return made;
}
export async function wholePicture(photo: Photo, drawing: boolean, found: (item: Photo) => void): Promise<ReadyPicture> {
  if (!drawing) return ready(photo);
  const item = await creditPicture(photo.id, 'drawing', 'whole');
  found(item);
  return ready(item);
}
