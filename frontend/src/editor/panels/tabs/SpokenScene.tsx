import KanaaSelect from '../../../components/KanaaSelect';
import { useEffect, useMemo, useRef, useState } from 'react';
import { t } from '../../../i18n';
import { SCENE_STYLES, spokenScene, type SceneStyle, type SceneAction } from '../../../timeline/spokenScene';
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
  const { change, newId, setSelectedId, engineRef, timelineRef } = useEditorPanel<EditorLeftRailBindings>('left');
  const [open, setOpen] = useState(false);
  const [style, setStyle] = useState<SceneStyle>('warm-paper');
  const [action, setAction] = useState<SceneAction>('Reveal');
  const [cue, setCue] = useState(0);
  const [labels, setLabels] = useState(words.slice(0, 4).map(word => word.text).join('\n'));
  const [previewUrl, setPreviewUrl] = useState('');
  const [error, setError] = useState('');
  const video = useRef<HTMLVideoElement>(null);
  const frameRequest = useRef(0), home = useRef<number | null>(null);
  const names = useMemo(() => labels.split('\n').map(s => s.trim()).filter(Boolean), [labels]);
  const valid = names.length >= (action === 'Reveal' ? 1 : 2) && names.length <= 4 && names.every(s => s.length <= 60);
  const item = useMemo(() => spokenScene(clip, words, words[cue], names, style, action, 'scene-preview'),
    [clip, words, cue, names, style, action]);
  useEffect(() => {
    const controller = new AbortController();
    let url = '';
    setPreviewUrl(''); setError('');
    const timer = window.setTimeout(async () => {
      if (!open || !valid) return;
      const format = timeline.format;
      const ratio = Math.max(1, Math.min(format.width, format.height) / 320);
      const size = { ...format, width: 2 * Math.round(format.width / ratio / 2), height: 2 * Math.round(format.height / ratio / 2) };
      try {
        const response = await fetch('/api/spoken-scene/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: item, format: size }), signal: controller.signal });
        if (!response.ok) throw new Error();
        const blob = await response.blob();
        if (!controller.signal.aborted) { url = URL.createObjectURL(blob); setPreviewUrl(url); }
      } catch { if (!controller.signal.aborted) setError(t('Could not draw the scene preview.')); }
    }, 450);
    return () => {
      clearTimeout(timer); controller.abort();
      if (url) URL.revokeObjectURL(url);
      cancelAnimationFrame(frameRequest.current);
      if (home.current !== null) { engineRef.current?.pause(); engineRef.current?.seek(home.current); home.current = null; }
    };
  }, [item, timeline.format, open, valid, engineRef]);

  async function preview() {
    const engine = engineRef.current, player = video.current;
    if (!engine || !player) return;
    cancelAnimationFrame(frameRequest.current);
    player.currentTime = 0;
    try { await player.play(); } catch { setError(t('Could not play the scene preview.')); return; }
    if (!player.isConnected) return;
    home.current ??= engine.currentTime;
    engine.playRange(item.start, item.start + item.length);
    const update = () => {
      if (engine.playing) {
        const local = Math.max(0, engine.currentTime - item.start);
        if (Math.abs(player.currentTime - local) > .1) player.currentTime = local;
        frameRequest.current = requestAnimationFrame(update);
      } else { player.pause(); if (home.current !== null) engine.seek(home.current); home.current = null; }
    };
    update();
  }

  function apply() {
    if (timelineRef.current !== timeline || !valid) return;
    const scene = { ...item, id: newId() };
    const layers = [...timeline.layers];
    const captions = layers.findIndex(layer => layer.kind === 'captions');
    layers.splice(captions < 0 ? layers.length : captions, 0, { kind: 'text', id: newId(), name: 'Spoken scene', items: [scene] });
    setOpen(false); change({ ...timeline, layers }); setSelectedId(scene.id);
  }

  if (!open) return <button className="ed-button wide" onClick={() => setOpen(true)}>{t('Animate selected words')}</button>;
  return <section className="ed-add ed-scene-form" aria-label={t('Animate selected words')}>
    <label>{t('Scene style')}<KanaaSelect aria-label={t('Scene style')} value={style} onChange={e => setStyle(e.target.value as SceneStyle)}>{Object.entries(SCENE_STYLES).map(([id, label]) => <option key={id} value={id}>{t(label)}</option>)}</KanaaSelect></label>
    <label>{t('Animation')}<KanaaSelect aria-label={t('Animation')} value={action} onChange={e => setAction(e.target.value as SceneAction)}>{(['Reveal', 'Move', 'Connect'] as const).map(a => <option key={a} value={a}>{t(a)}</option>)}</KanaaSelect></label>
    <label>{t('Start on word')}<KanaaSelect aria-label={t('Start on word')} value={cue} onChange={e => setCue(Number(e.target.value))}>{words.map((w, i) => <option key={w.key} value={i}>{w.text}</option>)}</KanaaSelect></label>
    <label>{t('Tile labels, one per line')}<textarea rows={4} value={labels} onChange={e => setLabels(e.target.value)}/></label>
    {!valid && <p role="status">{t('Use up to four labels of 60 characters each. Move and Connect need at least two.')}</p>}
    {previewUrl && <video ref={video} muted playsInline src={previewUrl} aria-label={t('Scene preview')}
      onLoadedMetadata={e => { e.currentTarget.currentTime = Math.max(0, item.length - .05); }}
      style={{ width: '100%', maxHeight: '30vh', objectFit: 'contain' }}/>}
    {error && <p role="alert">{error}</p>}
    {valid && !previewUrl && !error && <p role="status">{t('Preparing preview…')}</p>}
    <div className="ed-chips"><button disabled={!previewUrl} onClick={preview}>{t('Preview with voice')}</button><button disabled={!previewUrl} onClick={apply}>{t('Apply')}</button><button onClick={() => setOpen(false)}>{t('Cancel')}</button></div>
  </section>;
}
