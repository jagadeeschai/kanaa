import { useEffect, useRef, useState } from 'react';
import { getPhoto } from '../../api/client';
import { t } from '../../i18n';
import KanaaSelect from "../../components/KanaaSelect";
import { frontChoices, makeDepthPair, PAIR_GAPS, pairFor, spacePair, type PairGap } from '../../timeline/depthPair';
import { clipLength, mainLayer, updateClip, type TextItem } from '../../timeline/model';
import { newId } from '../editor-constants';
import { stillVideo } from '../photoToVideo';
import { Group } from '../layout';
import { useEditor } from '../state/EditorContext';

export function DepthPairGroup({ text }: { text: TextItem }) {
  const { timeline, change, select, addMedia, pause } = useEditor();
  const pair = pairFor(timeline,text.id);
  const choices = frontChoices(timeline,text);
  const [choice,setChoice] = useState<string | null>(null);
  const frontId = choice === '' ? null : choices.find(c => c.id === choice)?.id ?? choices[0]?.id ?? null;
  const [words,setWords] = useState(text.subtitle || (/\p{Script=Tamil}/u.test(text.text) ? 'முன் தலைப்பு' : 'Front title'));
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const latest = useRef(timeline);
  latest.current = timeline;
  const active = useRef(true);
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);
  async function build() {
    if (busy) return;
    pause(); setError(''); setBusy(true);
    try {
      let next = makeDepthPair(timeline,text.id,frontId,words,'Comfortable',newId);
      const mask = pairFor(next,text.id)!.mask;
      for (const source of new Set(mask.items.map(c => c.media_id))) {
        const photo = await getPhoto(source);
        if (!active.current) return;
        if (photo.media_type !== 'image') continue;
        const seconds = Math.max(...mask.items.filter(c => c.media_id === source).map(c => c.out));
        const video = await stillVideo(source,seconds+.2);
        if (!active.current) return;
        addMedia(video);
        for (const c of mask.items.filter(c => c.media_id === source)) {
          next = updateClip(next,c.id,{media_id: video.id});
        }
      }
      if (latest.current !== timeline) throw Error(t('The timeline changed. Apply the title pair again.'));
      change(next);
    } catch (e) { if (active.current) setError((e as Error).message); }
    finally { if (active.current) setBusy(false); }
  }
  const hasScene = mainLayer(timeline).items.some(c => c.enabled !== false && c.start < text.start+text.length && c.start+clipLength(c) > text.start);
  return <Group title="Front and back title" tab="design" changed={Boolean(pair)} startOpen keywords="3d depth foreground background people two titles layers gap space" help="cinema-titles"
    tip="Place one line behind the people and another in front.">
    {pair ? <>
      <div className="ed-chips">{[pair.back,pair.front].map(layer => <button key={layer.id} aria-pressed={layer.items[0].id===text.id} onClick={() => select(layer.items[0].id)}>{t(layer===pair.back ? 'Edit back title' : 'Edit front title')}</button>)}</div>
      <div className="ed-chips" aria-label={t('Title spacing')}>{(Object.keys(PAIR_GAPS) as PairGap[]).map(gap =>
        <button key={gap} aria-pressed={pair.mask.items[0]?.depth_gap === ({Close:1,Comfortable:3,Wide:5}[gap])} onClick={() => change(spacePair(timeline,text.id,gap))}>{t(gap === 'Close' ? 'Close by' : gap)}</button>)}</div>
    </> : <>
      {choices.length > 0 && <label>{t('Front title')} <KanaaSelect aria-label={t('Front title')} value={frontId ?? ''} onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setChoice(e.target.value)}>
        {choices.map(c => <option key={c.id} value={c.id}>{c.text}</option>)}<option value="">{t('New front title')}</option>
      </KanaaSelect></label>}
      {!frontId && <input aria-label={t('Foreground words')} maxLength={500} value={words} onChange={e => setWords(e.target.value)}/>}
      <button className="ed-button wide" disabled={busy || !hasScene || (!frontId && !words.trim())} onClick={build}>{t(busy ? 'Preparing title pair…' : 'Place titles around people')}</button>
      {!hasScene && <p className="ed-tip">{t('Place the back title over a clip on the main track.')}</p>}
    </>}
    {error && <p className="ed-error" role="alert">{error}</p>}
  </Group>;
}
