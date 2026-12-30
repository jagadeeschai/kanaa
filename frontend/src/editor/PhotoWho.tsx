/** Whom the dust and the light in a photo are for: tap people in the picture, and tap a mark to take it off again. Nobody tapped means everyone. */
import { useRef } from 'react';
import { X } from 'lucide-react';
import { photoImageUrl } from '../api/client';
import { t } from '../i18n';
import type { Place } from '../timeline/model';
import { MOST_WHO, tapped } from '../timeline/living';

export function PhotoWho({ picture, who, disabled, onPick }: { picture: number; who: Place[]; disabled?: boolean; onPick: (who: Place[]) => void }) {
  const frame = useRef<HTMLDivElement>(null);
  const tap = (event: React.MouseEvent) => {
    const box = frame.current?.getBoundingClientRect();
    if (disabled || !box?.width || !box.height) return;
    onPick(tapped(who, (event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height));
  };
  return <div className="photo-who">
    <div ref={frame} className={`photo-who-frame${disabled ? ' off' : ''}`} onClick={tap}>
      <img src={photoImageUrl(picture)} alt={t('The picture: tap the people you mean')} draggable={false}/>
      {who.map(([x, y], index) => <button key={`${x}-${y}`} type="button" className="photo-who-mark" style={{ left: `${x * 100}%`, top: `${y * 100}%` }} disabled={disabled} aria-label={t('Take off person {number}', { number: index + 1 })}
        onClick={(event) => { event.stopPropagation(); onPick(who.filter((_, each) => each !== index)); }}><X size={12} aria-hidden="true"/></button>)}
    </div>
    <p className="photo-who-note" role="status">{who.length ? t(who.length >= MOST_WHO ? 'That is as many as can be chosen.' : 'Only those you tapped. The others stay as they are.') : t('Everyone. To choose, tap people in the picture.')}</p>
  </div>;
}
