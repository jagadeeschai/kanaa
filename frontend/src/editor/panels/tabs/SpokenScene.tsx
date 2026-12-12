import { SceneReview } from './SceneReview';
import KanaaSelect from '../../../components/KanaaSelect';
import { useMemo, useState } from 'react';
import { t } from '../../../i18n';
import { SCENE_STYLES, placeScene, spokenScene, type SceneStyle, type SceneAction } from '../../../timeline/spokenScene';
import type { Clip, Timeline } from '../../../timeline/model';
import type { Token } from '../../../timeline/words';
import { useEditorPanel } from '../../state/EditorContext';
import type { EditorLeftRailBindings } from '../EditorLeftRail';

export function SpokenScene() {
  const { timeline, wordSelection, tokens, mainClips } = useEditorPanel<EditorLeftRailBindings>('left');
  const words = useMemo(() => tokens.filter(word => word.text && wordSelection.has(word.key)), [tokens, wordSelection]);
  const clip = mainClips.find(item => item.id === words[0]?.clipId);
  if (!timeline || !clip || !words.length) return null;
  if (words.some(word => word.clipId !== clip.id)) return <p>{t('Select words from one clip to animate a scene.')}</p>;
  return <SceneForm key={JSON.stringify(words.map(word => word.key))} timeline={timeline} clip={clip} words={words}/>;
}

function SceneForm({ timeline, clip, words }: { timeline: Timeline; clip: Clip; words: Token[] }) {
  const { change, newId, setSelectedId, timelineRef } = useEditorPanel<EditorLeftRailBindings>('left');
  const [open, setOpen] = useState(false);
  const [style, setStyle] = useState<SceneStyle>('warm-paper');
  const [action, setAction] = useState<SceneAction>('Reveal');
  const [cue, setCue] = useState(0);
  const [labels, setLabels] = useState(words.slice(0, 4).map(word => word.text).join('\n'));
  const names = useMemo(() => labels.split('\n').map(s => s.trim()).filter(Boolean), [labels]);
  const valid = names.length >= (action === 'Reveal' ? 1 : 2) && names.length <= 4 && names.every(s => s.length <= 60);
  const item = useMemo(() => spokenScene(clip, words, words[cue], names, style, action, 'scene-preview'),
    [clip, words, cue, names, style, action]);
  function apply() {
    if (timelineRef.current !== timeline || !valid) return;
    const scene = { ...item, id: newId() };
    setOpen(false); change(placeScene(timeline, scene, newId)); setSelectedId(scene.id);
  }

  if (!open) return <button className="ed-button wide" onClick={() => setOpen(true)}>{t('Animate selected words')}</button>;
  return <section className="ed-add ed-scene-form" aria-label={t('Animate selected words')}>
    <label>{t('Scene style')}<KanaaSelect aria-label={t('Scene style')} value={style} onChange={e => setStyle(e.target.value as SceneStyle)}>{Object.entries(SCENE_STYLES).map(([id, label]) => <option key={id} value={id}>{t(label)}</option>)}</KanaaSelect></label>
    <label>{t('Animation')}<KanaaSelect aria-label={t('Animation')} value={action} onChange={e => setAction(e.target.value as SceneAction)}>{(['Reveal', 'Move', 'Connect'] as const).map(a => <option key={a} value={a}>{t(a)}</option>)}</KanaaSelect></label>
    <label>{t('Start on word')}<KanaaSelect aria-label={t('Start on word')} value={cue} onChange={e => setCue(Number(e.target.value))}>{words.map((w, i) => <option key={w.key} value={i}>{w.text}</option>)}</KanaaSelect></label>
    <label>{t('Tile labels, one per line')}<textarea rows={4} value={labels} onChange={e => setLabels(e.target.value)}/></label>
    {!valid && <p role="status">{t('Use up to four labels of 60 characters each. Move and Connect need at least two.')}</p>}
    <SceneReview item={item} timeline={timeline} valid={valid} apply={apply} close={() => setOpen(false)}/>
  </section>;
}
