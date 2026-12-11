import { useEffect, useMemo, useRef, useState } from 'react';
import { requestJson } from '../../api/client';
import { t } from '../../i18n';
import { timecode, type MusicDip, type Timeline } from '../../timeline/model';
import { passageSounds, withMusicDips, type Passage } from '../../timeline/passageMusic';

type Props = {
  base: Timeline; passage: Passage; stale: boolean; canPlay: boolean;
  audition: (timeline: Timeline) => void; stop: () => void;
  apply: (timeline: Timeline) => void; close: () => void;
};

export default function PassageMusicDialog({ base, passage, stale, canPlay, audition, stop, apply, close }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const options = useMemo(() => passageSounds(base, passage), [base, passage]);
  const [ids, setIds] = useState<string[]>(() => options.length === 1 ? [options[0].id] : []);
  const [proposal, setProposal] = useState<Timeline | null>(null);
  const [error, setError] = useState('');
  const [side, setSide] = useState<'before' | 'after' | null>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    setProposal(null); setError('');
    if (!ids.length || stale) return;
    const controller = new AbortController();
    void requestJson<{ dips: Record<string, MusicDip[]> }>('/api/agent/passage-music', {
      method: 'POST', signal: controller.signal, body: JSON.stringify({ timeline: base, start: passage.start, end: passage.end, sound_ids: ids }),
    }).then(result => { if (!controller.signal.aborted) setProposal(withMusicDips(base, result.dips)); })
      .catch(reason => { if (!controller.signal.aborted) setError(String(reason.message)); });
    return () => controller.abort();
  }, [base, passage, ids, stale]);

  function listen(which: 'before' | 'after') {
    if (!proposal || stale) return;
    setSide(which);
    audition(which === 'before' ? base : proposal);
  }
  return <dialog ref={dialog} className="ed-passage-dialog" aria-labelledby="passage-title"
    onCancel={event => { event.preventDefault(); close(); }} onKeyDown={event => event.stopPropagation()}>
    <h2 id="passage-title">{t('Lower music here')}</h2>
    <p>{timecode(passage.start)} – {timecode(passage.end)} · {t('Half volume during this passage')}</p>
    <blockquote>{passage.text}</blockquote>
    {options.length > 0 ? <fieldset><legend>{t('Music to lower')}</legend>{options.map(option =>
      <label key={option.id}><input type="checkbox" checked={ids.includes(option.id)} disabled={stale}
        onChange={event => { stop(); setSide(null); setProposal(null); setIds(event.target.checked ? [...ids, option.id] : ids.filter(id => id !== option.id)); }}/>{option.label}</label>)}</fieldset>
      : <p role="status">{t('Add or unlock a music clip that plays during this passage.')}</p>}
    <p role="status">{stale ? t('The project changed. Close this review and select the passage again.') : error || (ids.length && !proposal ? t('Preparing preview…') : '')}</p>
    <div className="ed-passage-buttons">
      <button className="ed-button" disabled={!proposal || stale || !canPlay} aria-pressed={side === 'before'} onClick={() => listen('before')}>{t('Hear before')}</button>
      <button className="ed-button" disabled={!proposal || stale || !canPlay} aria-pressed={side === 'after'} onClick={() => listen('after')}>{t('Hear after')}</button>
      {side && <button className="ed-button" onClick={() => { stop(); setSide(null); }}>{t('Stop')}</button>}
    </div>
    <div className="ed-passage-buttons"><button className="ed-button" onClick={close}>{t('Cancel')}</button>
      <button className="ed-primary" disabled={!proposal || stale} onClick={() => { if (proposal) apply(proposal); }}>{t('Apply')}</button></div>
  </dialog>;
}
