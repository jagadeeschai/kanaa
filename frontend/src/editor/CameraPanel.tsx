import { InfoHead, InfoLine } from './layout';
import { useState } from 'react';
import { Lightbulb, Video } from 'lucide-react';
import KanaaSelect from '../components/KanaaSelect';
import { t } from '../i18n';
import { cameraPreset, DEPTHS, depthName, mainCuts, type CameraMove, type DepthName } from '../timeline/camera';
import { duration, type TextLayer, type Timeline, type VideoLayer } from '../timeline/model';
import { Chips } from './inspectors/parts';
import { useEditor } from './state/EditorContext';
import './narrate.css';

const MOVES: { id: CameraMove; label: string }[] = [
  { id: 'off', label: 'Still' }, { id: 'push', label: 'Slow push in' }, { id: 'drift', label: 'Drift, turning at cuts' },
  { id: 'left', label: 'Drift left' }, { id: 'right', label: 'Drift right' }];
const DEPTH_LABELS: Record<DepthName, string> = { near: 'Near', main: 'Main', back: 'Back', far: 'Far' };

/** The camera (camera.ts): one move over the whole video, each layer at a depth so near layers move more than far ones
 * (parallax), and pictures away from the focus going soft. */
export default function CameraPanel() {
  const { timeline, change } = useEditor();
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const lit = timeline.layers.some((layer) => layer.id.startsWith('backlights'));
  const light = async (off: boolean) => {
    setBusy(true); setError('');
    try {
      const response = await fetch('/api/documentary/light', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ timeline, off }) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail);
      change(result as Timeline);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const camera = timeline.camera;
  const soft = (camera?.depth_blur ?? 0) > 0;
  const layers = timeline.layers.filter((layer): layer is VideoLayer | TextLayer => (layer.kind === 'video' || layer.kind === 'text') && !layer.id.startsWith('__'));
  const move = (name: CameraMove, blur = soft) => change({ ...timeline, camera: cameraPreset(name, duration(timeline), mainCuts(timeline), blur ? 1 : 0) } as Timeline);
  const setDepth = (id: string, name: DepthName) => change({ ...timeline, layers: timeline.layers.map((layer) => (layer.id === id && (layer.kind === 'video' || layer.kind === 'text') ? { ...layer, depth: DEPTHS[name] } : layer)) } as Timeline);
  const backAll = () => change({ ...timeline, layers: timeline.layers.map((layer, index) => (layer.kind === 'video' && index === timeline.layers.findIndex((l) => l.kind === 'video') ? { ...layer, depth: DEPTHS.back } : layer)) } as Timeline);
  return <section className="ed-add" aria-label={t('Camera')}>
    <InfoHead info={<>{t('A gentle camera over the whole video. Layers further back move less, so the picture feels deep.')}</>}><Video size={14}/> {t('Camera')}</InfoHead>
    <Chips label="Camera move" options={MOVES} value={camera?.move && camera.move !== 'custom' ? camera.move : camera ? null : 'off'} onPick={(id) => move(id)}/>
    <label className="ed-check"><input type="checkbox" checked={soft} disabled={!camera} onChange={(event) => camera && change({ ...timeline, camera: { ...camera, depth_blur: event.target.checked ? 1 : 0 } } as Timeline)}/>{t('Soften the background (depth of field)')}</label>
    <button className="ed-button wide" onClick={backAll}>{t('Put the main track at the back')}</button>
    <h4 className="ed-sub"><Lightbulb size={13}/> {t('Light')}</h4>
    <InfoLine>{t('A vignette, soft glow and grain over the video, and a gentle light behind each big graphic.')}</InfoLine>
    <div className="ed-narrate-actions">
      <button className={`ed-button ${lit ? 'on' : ''}`} disabled={busy} aria-pressed={lit} onClick={() => void light(false)}>{t(lit ? 'Light again' : 'Light the explainer')}</button>
      <button className="ed-button" disabled={busy || !lit} onClick={() => void light(true)}>{t('Remove the backlights')}</button>
    </div>
    {error && <p className="ed-error" role="alert">{t(error)}</p>}
    <h4 className="ed-sub">{t('Layer depth')}</h4>
    {layers.map((layer) => <label key={layer.id} className="ed-narrate-field"><span>{layer.name || layer.id}</span>
      <KanaaSelect aria-label={`${t('Depth of')} ${layer.name || layer.id}`} value={depthName(layer.depth)} onChange={(event) => setDepth(layer.id, event.target.value as DepthName)}>
        {(Object.keys(DEPTHS) as DepthName[]).map((name) => <option key={name} value={name}>{t(DEPTH_LABELS[name])}</option>)}
      </KanaaSelect></label>)}
  </section>;
}
