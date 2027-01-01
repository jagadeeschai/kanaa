import { t } from '../../i18n';
import { BIRDS, DOODLES, flight, MANY_PARTS } from '../../timeline/doodles';
import type { ExplainerGraphic, TextItem } from '../../timeline/model';
import { ValueSlider } from '../controls';
import { More } from '../layout';
import { Paints } from './Paints';
import { Chips } from './parts';

const STYLES = [{ id: 'hand-drawn' as const, label: 'With an edge' }, { id: 'clean' as const, label: 'Plain' }, { id: 'neon' as const, label: 'Glowing' }];

/** What a hand-drawn mark is, or how many birds fly and which way. */
export function DoodleGraphicFields({ text, onChange }: { text: TextItem; onChange: (changes: Partial<TextItem>, group?: string) => void }) {
  const graphic = text.graphic!, birds = graphic.kind === 'birds';
  const set = (changes: Partial<ExplainerGraphic>, group?: string) => onChange({ graphic: { ...graphic, ...changes } }, group);
  const turn = (facing: 'right' | 'left') => onChange({ graphic: { ...graphic, facing }, ...(text.transform ? { transform: { ...text.transform, keyframes: { ...text.transform.keyframes, x: flight(text.length, facing).x } } } : {}) });
  const colours = graphic.colors ?? [text.color], several = birds || MANY_PARTS.includes(graphic.doodle ?? 'note');
  const paint = (colors: string[], group?: string) => onChange({ color: colors[0], graphic: { ...graphic, colors } }, group);
  return <>
    {birds ? <>
      <Chips label="What flies" options={BIRDS} value={graphic.bird ?? 'bird'} onPick={(bird) => { const colors = BIRDS.find(({ id }) => id === bird)!.colors; onChange({ color: colors[0], graphic: { ...graphic, bird, colors } }); }}/>
      <ValueSlider label="How many" value={graphic.birds ?? 3} min={1} max={6} step={1} defaultValue={3} onChange={(value, group) => set({ birds: value }, group)}/>
      <Chips label="Which way they fly" options={[{ id: 'right' as const, label: 'To the right' }, { id: 'left' as const, label: 'To the left' }]} value={graphic.facing ?? 'right'} onPick={turn}/>
      {(graphic.bird ?? 'bird') === 'bird' && <label className="ed-check"><input type="checkbox" checked={graphic.from_above ?? false} onChange={(event) => set({ from_above: event.target.checked })}/>{t('Seen from above')}</label>}
    </> : <>
      <Chips label="Mark" options={DOODLES} value={graphic.doodle ?? 'note'} onPick={(doodle) => set({ doodle })}/>
      <Chips label="Style" options={STYLES} value={graphic.style as 'clean'} onPick={(style) => set({ style })}/>
    </>}
    <ValueSlider label="Size" value={graphic.height} min={.03} max={birds ? .4 : .8} step={.01} defaultValue={birds ? .09 : .2} unit="%" factor={100} onChange={(height, group) => set({ height }, group)}/>
    <Paints colours={colours} several={several} id={text.id} onPaint={paint}/>
    {!birds && <More><ValueSlider label="Line width" value={graphic.line_width} min={.004} max={.03} step={.001} defaultValue={.012} unit="%" factor={100} decimals={1} onChange={(line_width, group) => set({ line_width }, group)}/></More>}
  </>;
}
