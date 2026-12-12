import { useMemo, useState } from 'react';
import KanaaSelect from '../../components/KanaaSelect';
import { t } from '../../i18n';
import { compareIdeas, placeComparison } from '../../timeline/compareIdeas';
import { tokenTime } from '../../timeline/words';
import type { TextItem } from '../../timeline/model';
import { useEditorPanel } from '../state/EditorContext';
import type { EditorLeftRailBindings } from '../panels/EditorLeftRail';
import { SceneReview } from '../panels/tabs/SceneReview';

export function CompareIdeas({ source }: { source: TextItem }) {
  const [open, setOpen] = useState(false);
  return open ? <CompareForm source={source} close={() => setOpen(false)}/> :
    <button className="ed-button wide" onClick={() => setOpen(true)}>{t('Compare labels side by side')}</button>;
}

function CompareForm({ source, close }: { source: TextItem; close: () => void }) {
  const { timeline, timelineRef, mainClips, tokens, wordSelection, newId, change, setSelectedId, setPanelOpen, setLeftTab } = useEditorPanel<EditorLeftRailBindings>('left');
  const [replacements, setReplacements] = useState<Record<string, string>>(source.graphic?.comparison_labels ?? {});
  const [cueKey, setCueKey] = useState('');
  const nodes = source.graphic?.diagram_nodes ?? [];
  const choices = useMemo(() => {
    const selected = tokens.filter(token => token.text && wordSelection.has(token.key));
    if (selected.length) return selected;
    return tokens.filter(token => {
      const clip = mainClips.find(c => c.id === token.clipId);
      if (!clip || !token.text) return false;
      const at = tokenTime(clip, token.from);
      return at >= source.start && at < source.start + source.length;
    });
  }, [tokens, wordSelection, mainClips, source.start, source.length]);
  const anchor = source.scene_anchor;
  const savedCue = anchor && choices.find(word => word.clipId === anchor.clip_id && word.from === anchor.cue);
  const cue = choices.find(word => word.key === cueKey) ?? savedCue ?? choices[Math.min(1, choices.length - 1)];
  const clip = mainClips.find(c => c.id === cue?.clipId);
  const draft = useMemo(() => {
    if (!clip || !cue) return null;
    const phrase = choices.filter(word => word.clipId === clip.id);
    try {
      return compareIdeas(source, replacements, clip, { clip_id: clip.id, from: phrase[0].from, cue: cue.from,
        to: phrase[phrase.length - 1].to }, 'comparison-preview');
    } catch { return null; }
  }, [clip, cue, choices, replacements, source]);
  if (!timeline) return null;
  function apply() {
    if (!draft || !timeline || timelineRef.current !== timeline) return;
    const editExisting = Boolean(Object.keys(source.graphic?.comparison_labels ?? {}).length);
    const layer = timeline.layers.find(layer => layer.kind === 'text' && layer.items.some(text => text.id === source.id));
    const item = { ...draft, id: editExisting && !layer?.locked ? source.id : newId() };
    change(placeComparison(timeline, source.id, item, newId())); close(); setSelectedId(item.id);
  }
  return <section className="ed-add ed-scene-form" aria-label={t('Compare labels side by side')}>
    <h3>{t('Compare labels side by side')}</h3>
    <p>{t('Edit the right side. Until the word, each box you change shows “?”; the others stay the same.')}</p>
    {nodes.map(node => <label key={node.id}>{node.label}<input className="ed-text" maxLength={60}
      aria-label={t('Right side') + ' · ' + node.label} value={replacements[node.id] ?? node.label}
      onChange={e => setReplacements({ ...replacements, [node.id]: e.target.value })}/></label>)}
    {cue ? <label>{t('Start on word')}<KanaaSelect aria-label={t('Start on word')} value={cue.key}
      onChange={e => setCueKey(e.target.value)}>{choices.map(word => <option key={word.key} value={word.key}>{word.text}</option>)}</KanaaSelect></label>
      : <button className="ed-button" onClick={() => { setPanelOpen(true); setLeftTab('words'); }}>{t('Select a passage in Words')}</button>}
    {draft ? <SceneReview item={draft} timeline={timeline} valid apply={apply} close={close}/> : <>
      <p role="status">{t('Choose a spoken word and change a label on the right.')}</p><button className="ed-button" onClick={close}>{t('Cancel')}</button></>}
  </section>;
}
