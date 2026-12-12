import { useEffect, useRef, useState } from 'react';
import { t } from '../../../i18n';
import type { TextItem, Timeline } from '../../../timeline/model';
import { useEditorPanel } from '../../state/EditorContext';
import type { EditorLeftRailBindings } from '../EditorLeftRail';

export function SceneReview({ item, timeline, valid, apply, close }: {
  item: TextItem; timeline: Timeline; valid: boolean; apply: () => void; close: () => void;
}) {
  const { engineRef } = useEditorPanel<EditorLeftRailBindings>('left');
  const [previewUrl, setPreviewUrl] = useState('');
  const [error, setError] = useState('');
  const video = useRef<HTMLVideoElement>(null);
  const frameRequest = useRef(0), home = useRef<number | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let url = '';
    setPreviewUrl(''); setError('');
    const timer = window.setTimeout(async () => {
      if (!valid) return;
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
  }, [item, timeline.format, valid, engineRef]);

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

  return <>
    {previewUrl && <video ref={video} muted playsInline src={previewUrl} aria-label={t('Scene preview')}
      onLoadedMetadata={e => { e.currentTarget.currentTime = Math.max(0, item.length - .05); }}
      style={{ width: '100%', maxHeight: '30vh', objectFit: 'contain' }}/>}
    {error && <p role="alert">{error}</p>}
    {valid && !previewUrl && !error && <p role="status">{t('Preparing preview…')}</p>}
    <div className="ed-chips"><button disabled={!previewUrl} onClick={preview}>{t('Preview with voice')}</button><button disabled={!previewUrl} onClick={apply}>{t('Apply')}</button><button onClick={close}>{t('Cancel')}</button></div>
  </>;
}
