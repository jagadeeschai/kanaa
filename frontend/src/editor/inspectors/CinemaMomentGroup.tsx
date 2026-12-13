import { Clapperboard } from 'lucide-react';
import { t } from '../../i18n';
import { adjustLayers, cinemaMoment } from '../../timeline/adjust';
import { barShare, clipLength, type Clip } from '../../timeline/model';
import { newId } from '../editor-constants';
import { Group } from '../layout';
import { useEditor } from '../state/EditorContext';

/** Cinema bars for one scene (adjust.ts cinemaMoment): an adjustment span over this clip whose bars slide in and out. */
export function CinemaMomentGroup({ clip }: { clip: Clip }) {
  const { timeline, change, select } = useEditor();
  const end = clip.start + clipLength(clip);
  const there = adjustLayers(timeline).flatMap((layer) => layer.items).find((span) => span.cinema_bars && span.start < end - 1e-6 && span.start + span.length > clip.start + 1e-6);
  const wide = barShare(timeline.format) > 0;
  const add = () => {
    const ids: [string, string] = [newId(), newId()];
    change(cinemaMoment(timeline, clip, ids));
    select(ids[0]);
  };
  return <Group title="Cinema bars for this scene" tab="cinematic" startOpen={Boolean(there)} keywords="cinema bars letterbox widescreen black bars moment scene dramatic" tip="Widescreen bars slide in for this clip and away after it; titles above stay over them." help="cinema-moment">
    {!wide ? <p className="ed-tip">{t('Bars show only on landscape and square videos.')}</p>
      : there ? <button className="ed-button wide" onClick={() => select(there.id)}><Clapperboard size={14}/>{t('Change the bars')}</button>
      : <button className="ed-button wide" onClick={add}><Clapperboard size={14}/>{t('Add cinema bars to this clip')}</button>}
  </Group>;
}
