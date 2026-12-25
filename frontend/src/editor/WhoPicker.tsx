/** Whom the light and the dust are for: everyone, or those whose small round pictures are tapped (people_apart.py finds them). */
import { useEffect, useState } from 'react';
import { Users } from 'lucide-react';
import { peopleInPart, personPictureUrl } from '../api/client';
import { t } from '../i18n';
import type { Clip, Who } from '../timeline/model';
import { originalPart } from '../timeline/stack';
import { isChosen, toggled, type Person } from '../timeline/video-magic';

const SETTLED_MS = 500, ASK_AGAIN_MS = 700;  // Nothing is looked at while the person is only passing over the clips.

/** The people in the clip's own part of its video: null while Kanaa is still looking. Nobody, too, when it could not look. */
export function usePeopleInPart(clip: Clip): Person[] | null {
  const { media, start, end } = originalPart(clip), key = `${media}:${start}:${end}`;
  const [found, setFound] = useState<{ key: string; people: Person[] } | null>(null);
  useEffect(() => {
    let here = true, timer = 0;
    const ask = async () => {
      try {
        const answer = await peopleInPart(media, start, end);
        if (!here) return;
        if (answer.status === 'ready') setFound({ key, people: answer.people ?? [] });
        else timer = window.setTimeout(ask, ASK_AGAIN_MS);
      } catch { if (here) setFound({ key, people: [] }); }  // The effects are still there, for everyone.
    };
    timer = window.setTimeout(ask, SETTLED_MS);
    return () => { here = false; window.clearTimeout(timer); };
  }, [key]);  // eslint-disable-line react-hooks/exhaustive-deps
  return found?.key === key ? found.people : null;
}

export function WhoPicker({ clip, people, who, disabled, onPick }: { clip: Clip; people: Person[] | null; /** Undefined: nobody has been chosen yet. */ who: Who | null | undefined; disabled?: boolean; onPick: (who: Who | null) => void }) {
  const { media, start, end } = originalPart(clip), everyone = who !== undefined && !who?.length;
  return <div className="who" role="group" aria-label={t('Who it is for')} aria-busy={!people}>
    <button className={`who-one${everyone ? ' on' : ''}`} aria-pressed={everyone} disabled={disabled} onClick={() => onPick(null)}><span className="who-face"><Users size={20}/></span><span>{t('Everyone')}</span></button>
    {people?.map((person, index) => { const on = isChosen(who ?? null, person); return <button key={person.id} className={`who-one${on ? ' on' : ''}`} aria-pressed={on} disabled={disabled} aria-label={t('Person {number}', { number: index + 1 })} onClick={() => onPick(toggled(who ?? null, person, people))}>
      <span className="who-face"><img src={personPictureUrl(media, person.id, start, end)} alt="" draggable={false}/></span><span aria-hidden="true">{index + 1}</span></button>; })}
    {!people && [0, 1].map((each) => <span key={each} className="who-one who-looking" aria-hidden="true"><span className="who-face"/><span>&nbsp;</span></span>)}
    {!people && <span className="who-note" role="status">{t('Looking for the people in this video…')}</span>}
  </div>;
}
