import { Video } from 'lucide-react';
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
  const camera = timeline.camera;
  const soft = (camera?.depth_blur ?? 0) > 0;
  const layers = timeline.layers.filter((layer): layer is VideoLayer | TextLayer => (layer.kind === 'video' || layer.kind === 'text') && !layer.id.startsWith('__'));
  const move = (name: CameraMove, blur = soft) => change({ ...timeline, camera: cameraPreset(name, duration(timeline), mainCuts(timeline), blur ? 1 : 0) } as Timeline);
  const setDepth = (id: string, name: DepthName) => change({ ...timeline, layers: timeline.layers.map((layer) => (layer.id === id && (layer.kind === 'video' || layer.kind === 'text') ? { ...layer, depth: DEPTHS[name] } : layer)) } as Timeline);
  const backAll = () => change({ ...timeline, layers: timeline.layers.map((layer, index) => (layer.kind === 'video' && index === timeline.layers.findIndex((l) => l.kind === 'video') ? { ...layer, depth: DEPTHS.back } : layer)) } as Timeline);
  return <section className="ed-add" aria-label={t('Camera')}>
    <h3 className="ed-sub"><Video size={14}/> {t('Camera')}</h3>
    <p className="ed-tip">{t('A gentle camera over the whole video. Layers further back move less, so the picture feels deep.')}</p>
    <Chips label="Camera move" options={MOVES} value={camera?.move && camera.move !== 'custom' ? camera.move : camera ? null : 'off'} onPick={(id) => move(id)}/>
    <label className="ed-check"><input type="checkbox" checked={soft} disabled={!camera} onChange={(event) => camera && change({ ...timeline, camera: { ...camera, depth_blur: event.target.checked ? 1 : 0 } } as Timeline)}/>{t('Soften the background (depth of field)')}</label>
    <button className="ed-button wide" onClick={backAll}>{t('Put the main track at the back')}</button>
    <h4 className="ed-sub">{t('Layer depth')}</h4>
    {layers.map((layer) => <label key={layer.id} className="ed-narrate-field"><span>{layer.name || layer.id}</span>
      <KanaaSelect aria-label={`${t('Depth of')} ${layer.name || layer.id}`} value={depthName(layer.depth)} onChange={(event) => setDepth(layer.id, event.target.value as DepthName)}>
        {(Object.keys(DEPTHS) as DepthName[]).map((name) => <option key={name} value={name}>{t(DEPTH_LABELS[name])}</option>)}
      </KanaaSelect></label>)}
  </section>;
}
