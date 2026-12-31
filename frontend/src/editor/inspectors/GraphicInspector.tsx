import { Circle, MoveRight } from 'lucide-react';
import { t } from '../../i18n';
import type { GraphicKind, GraphicStyle, TextItem } from '../../timeline/model';
import { Timing, timingSummary } from '../Timing';
import type { TimeFieldProps } from '../controls';
import { ValueSlider } from '../controls';
import { Group, More, Panel, Hint } from '../layout';
import { AnimationPicker, Chips } from './parts';
import { useEffect, useState } from 'react';
import { CompareGraphicFields } from './CompareGraphicFields';
import { chartDataText, parseChartData } from '../../timeline/chart-data';
import { SequenceGraphicFields } from './SequenceGraphicFields';
import { DiagramGraphicFields } from './DiagramGraphicFields';
import { CodeGraphicFields } from './CodeGraphicFields';
import { TimelineGraphicFields } from './TimelineGraphicFields';
import { DoodleGraphicFields } from './DoodleGraphicFields';
import { isDoodle } from '../../timeline/doodles';
import { IconGraphicFields } from './IconGraphicFields';
import { withGraphicKind } from '../../timeline/graphic-defaults';
import { MapGraphicFields } from './MapGraphicFields';
import { SourceField } from './SourceField';

const KINDS: { id: GraphicKind; label: string }[] = [
  { id: 'arrow-straight', label: 'Straight arrow' }, { id: 'arrow-curved', label: 'Curved arrow' },
  { id: 'circle', label: 'Circle' }, { id: 'box', label: 'Rounded box' }, { id: 'callout', label: 'Callout label' }, { id: 'spotlight', label: 'Spotlight' }, { id: 'backlight', label: 'Backlight' },
  { id: 'lower-third', label: 'Lower third' },
  { id: 'count-up', label: 'Count-up number' },
  { id: 'visualizer', label: 'Music visualizer' },
  { id: 'chapter-card', label: 'Chapter card' },
  { id: 'bar-chart', label: 'Bar chart' },
  { id: 'line-chart', label: 'Line chart' },
  { id: 'pie-chart', label: 'Pie or donut chart' },
  { id: 'diagram', label: 'Diagram' },
  { id: 'code', label: 'Code' },
  { id: 'step-list', label: 'Step list' },
  { id: 'timeline-bar', label: 'Timeline bar' },
  { id: 'icon', label: 'Icon' },
  { id: 'doodle', label: 'Hand-drawn mark' },
  { id: 'birds', label: 'Birds' },
  { id: 'map', label: 'Map' },
];
const STYLES: { id: GraphicStyle; label: string }[] = [
  { id: 'clean', label: 'Clean white' }, { id: 'hand-drawn', label: 'Hand-drawn' },
  { id: 'neon', label: 'Neon' }, { id: 'documentary', label: 'Documentary yellow' },
];
const BOARD_STYLES: { id: GraphicStyle; label: string }[] = [{ id: 'warm-paper', label: 'Warm paper' }, { id: 'cards', label: 'Floating cards' }, { id: 'chalkboard', label: 'Chalkboard' }, { id: 'whiteboard', label: 'Whiteboard' }];
const LOWER_STYLES: { id: GraphicStyle; label: string }[] = [
  { id: 'clean', label: 'Clean white' }, { id: 'documentary', label: 'Documentary yellow' },
  { id: 'dark-band', label: 'Dark band' }, { id: 'bold-colour', label: 'Bold colour' },
];
const CARD_MODES = [{ id: 'full' as const, label: 'Full frame' }, { id: 'corner' as const, label: 'Corner card' }];
const BAR_ORIENTATIONS = [{ id: 'horizontal' as const, label: 'Horizontal' }, { id: 'vertical' as const, label: 'Vertical' }];
const PIE_KINDS = [{ id: 'pie', label: 'Pie' }, { id: 'donut', label: 'Donut' }];
const ENTRANCES = [{ id: 'reveal' as const, label: 'Draw on' }, { id: 'pop' as const, label: 'Pop' }, { id: 'fade' as const, label: 'Fade' }];

export function GraphicInspector({ text, timing, onChange, onEnter, follow }: { text: TextItem; timing: TimeFieldProps[]; onChange: (changes: Partial<TextItem>, group?: string) => void; onEnter: () => void; follow?: React.ReactNode }) {
  const graphic = text.graphic!;
  const sequence = graphic.kind === 'step-list' || graphic.kind === 'timeline-bar' || graphic.kind === 'map' || graphic.kind === 'diagram' || graphic.kind === 'code';
  const drawn = isDoodle(graphic);  // A hand-drawn mark or birds: their own colours and style.
  const [draft, setDraft] = useState(text.text);
  const [dataDraft, setDataDraft] = useState(chartDataText(graphic.data));
  const [dataError, setDataError] = useState('');
  const chartLimit = graphic.kind === 'bar-chart' ? 8 : graphic.kind === 'line-chart' ? 12 : 6;
  useEffect(() => setDraft(text.text), [text.id, text.text]);
  // Only replace what is being typed when the data changed some other way (another item, undo); a half-typed row or
  // "2,00" must stay as typed.
  useEffect(() => setDataDraft((typed) => JSON.stringify(parseChartData(typed, 99).rows ?? null) === JSON.stringify(graphic.data ?? null) ? typed : chartDataText(graphic.data)), [text.id, graphic.data]);
  useEffect(() => setDataError(''), [text.id]);
  const setStyle = (style: GraphicStyle) => onChange({ graphic: { ...graphic, style } });
  if(graphic.kind==='source')return <Panel id="source" tabs={[{id:'look',label:'Source',Icon:Circle}]}><Group title="Timing" summary={timingSummary(timing)}><Timing fields={timing}/></Group><Group title="Source" tab="look" startOpen><SourceField text={text} onChange={onChange}/></Group></Panel>;
  return <Panel id="graphic" tabs={[{ id: 'look', label: 'Graphic', Icon: Circle }, { id: 'motion', label: 'Motion', Icon: MoveRight, changed: Boolean(text.enter) }]}>
    <Group title="Timing" summary={timingSummary(timing)} keywords="when start length duration" help="timing-and-trimming"><Timing fields={timing}/></Group>
    <Group title="Graphic" tab="look" startOpen keywords="arrow circle box callout label pointer explainer steps timeline icon" help="explainer-graphics" tip="The point you right-clicked is the arrow tip or the centre of the highlight. A glow outline traces what you right-clicked.">
      {graphic.kind === 'compare-divider' && <CompareGraphicFields text={text} onChange={onChange}/>}
      {graphic.kind !== 'outline' && graphic.kind !== 'compare-divider' && <Chips label="Kind" options={KINDS} value={graphic.kind} onPick={(kind) => onChange({ text: kind === 'callout' && !text.text.trim() ? 'Type your label' : text.text, graphic: withGraphicKind(graphic,kind) })}/>}
      <SourceField text={text} onChange={onChange}/>
      {drawn && <DoodleGraphicFields text={text} onChange={onChange}/>}
      {graphic.kind === 'icon' && <><IconGraphicFields text={text} onChange={onChange}/><Chips label="Style" options={LOWER_STYLES} value={graphic.style} onPick={setStyle}/><AnimationPicker label="Exit" presets={ENTRANCES} value={text.exit} onChange={(exit,group)=>onChange({exit},group)} onShow={onEnter}/></>}
      {sequence && <>{graphic.kind === 'code' ? <CodeGraphicFields key={text.id} text={text} onChange={onChange}/> : graphic.kind === 'diagram' ? <DiagramGraphicFields key={text.id} text={text} onChange={onChange}/> : graphic.kind === 'step-list' ? <SequenceGraphicFields key={text.id} text={text} onChange={onChange}/> : graphic.kind === 'map' ? <MapGraphicFields key={text.id} text={text} onChange={onChange}/> : <TimelineGraphicFields key={text.id} text={text} onChange={onChange}/>}<ValueSlider label="Text size" value={text.size} min={20} max={100} step={1} defaultValue={44} onChange={(size, group) => onChange({ size }, group)}/><Chips label="Style" options={graphic.kind === 'step-list' || graphic.kind === 'diagram' ? [...LOWER_STYLES, ...BOARD_STYLES] : LOWER_STYLES} value={graphic.style} onPick={setStyle}/><More><ValueSlider label="Width" value={graphic.width} min={.3} max={.95} step={.01} defaultValue={.78} onChange={(width,group)=>onChange({graphic:{...graphic,width}},group)}/><ValueSlider label="Height" value={graphic.height} min={.3} max={.95} step={.01} defaultValue={.78} onChange={(height,group)=>onChange({graphic:{...graphic,height}},group)}/></More><AnimationPicker label="Exit" presets={ENTRANCES} value={text.exit} onChange={(exit, group) => onChange({ exit }, group)} onShow={onEnter}/></>}
      {graphic.kind === 'callout' && (
        <textarea className="ed-text" aria-label={t('Callout label')} lang="ta" value={draft} maxLength={200} rows={2}
          onChange={(event) => { setDraft(event.target.value); if (event.target.value.trim()) onChange({ text: event.target.value }, `graphic-text-${text.id}`); }} onBlur={() => { if (!draft.trim()) setDraft(text.text); }}/>
      )}
      {graphic.kind === 'lower-third' && <><label className="ed-field"><span>{t('Name')}</span><input value={text.text} maxLength={120} onChange={(event) => event.target.value.trim() && onChange({ text: event.target.value }, `graphic-name-${text.id}`)}/></label><label className="ed-field"><span>{t('Role')}</span><input value={graphic.role ?? ''} maxLength={160} onChange={(event) => onChange({ graphic: { ...graphic, role: event.target.value } }, `graphic-role-${text.id}`)}/></label></>}
      {graphic.kind === 'count-up' && <><label className="ed-field"><span>{t('From')}</span><input type="number" value={graphic.count_from ?? 0} onChange={(event) => onChange({ graphic: { ...graphic, count_from: Number(event.target.value) } }, `graphic-count-from-${text.id}`)}/></label><label className="ed-field"><span>{t('To')}</span><input type="number" value={graphic.count_to ?? 2000} onChange={(event) => onChange({ graphic: { ...graphic, count_to: Number(event.target.value) } }, `graphic-count-to-${text.id}`)}/></label><label className="ed-field"><span>{t('Label')}</span><input value={graphic.label ?? ''} maxLength={120} onChange={(event) => onChange({ graphic: { ...graphic, label: event.target.value } }, `graphic-count-label-${text.id}`)}/></label><More><label className="ed-field"><span>{t('Prefix')}</span><input value={graphic.prefix ?? ''} maxLength={20} onChange={(event) => onChange({ graphic: { ...graphic, prefix: event.target.value } })}/></label><label className="ed-field"><span>{t('Suffix')}</span><input value={graphic.suffix ?? ''} maxLength={20} onChange={(event) => onChange({ graphic: { ...graphic, suffix: event.target.value } })}/></label><label className="ed-check"><input type="checkbox" checked={graphic.indian_grouping ?? false} onChange={(event) => onChange({ graphic: { ...graphic, indian_grouping: event.target.checked } })}/>{t('Indian grouping')}</label><label className="ed-check"><input type="checkbox" checked={graphic.tamil_numerals ?? false} onChange={(event) => onChange({ graphic: { ...graphic, tamil_numerals: event.target.checked } })}/>{t('Tamil numerals')}</label></More></>}
      {graphic.kind === 'visualizer' && <><Chips label="Shape" options={[{ id: 'bars', label: 'Bars' }, { id: 'mirror', label: 'Mirror' }, { id: 'wave', label: 'Wave' }]} value={graphic.viz_mode ?? 'bars'} onPick={(viz_mode) => onChange({ graphic: { ...graphic, viz_mode: viz_mode as 'bars' | 'mirror' | 'wave' } })}/><ValueSlider label="Bars" value={graphic.viz_bars ?? 48} min={8} max={96} step={1} defaultValue={48} onChange={(viz_bars, group) => onChange({ graphic: { ...graphic, viz_bars } }, group)}/><Hint>{t('The bars follow the song\'s loudness from when you added it. Delete and add again over another moment to re-sync.')}</Hint></>}
      {graphic.kind === 'chapter-card' && <><label className="ed-field"><span>{t('Chapter title')}</span><input value={text.text} maxLength={200} onChange={(event) => event.target.value.trim() && onChange({ text: event.target.value }, `graphic-chapter-${text.id}`)}/></label><Chips label="Layout" options={CARD_MODES} value={graphic.card_mode ?? 'full'} onPick={(card_mode) => onChange({ graphic: { ...graphic, card_mode } })}/></>}
      {(graphic.kind === 'bar-chart' || graphic.kind === 'line-chart' || graphic.kind === 'pie-chart') && <><label><span>{t('Data')}</span><textarea className="ed-text" lang="ta" rows={6} value={dataDraft} placeholder={t('label, value')} onChange={(event) => { const value = event.target.value; setDataDraft(value); const parsed = parseChartData(value, chartLimit); setDataError(parsed.error ?? ''); if (parsed.rows) onChange({ graphic: { ...graphic, data: parsed.rows } }, `graphic-data-${text.id}`); }}/></label>{dataError && <p className="ed-error">{t(dataError)}</p>}{graphic.kind === 'bar-chart' && <Chips label="Direction" options={BAR_ORIENTATIONS} value={graphic.chart_orientation ?? 'horizontal'} onPick={(chart_orientation) => onChange({ graphic: { ...graphic, chart_orientation } })}/>} {graphic.kind === 'pie-chart' && <Chips label="Shape" options={PIE_KINDS} value={graphic.donut ? 'donut' : 'pie'} onPick={(shape) => onChange({ graphic: { ...graphic, donut: shape === 'donut' } })}/>}<More>{graphic.kind === 'bar-chart' && <label className="ed-field"><span>{t('Highlight bar')}</span><input type="number" min={0} max={graphic.data?.length ?? 1} value={(graphic.highlight_index ?? -1)+1 || ''} onChange={(event) => { const picked=Number(event.target.value)-1; onChange({ graphic: { ...graphic, highlight_index: picked >= 0 ? picked : null } }); }}/></label>}{graphic.kind !== 'pie-chart' && <label className="ed-check"><input type="checkbox" checked={graphic.indian_grouping ?? false} onChange={(event) => onChange({ graphic: { ...graphic, indian_grouping: event.target.checked } })}/>{t('Indian grouping')}</label>}<label className="ed-check"><input type="checkbox" checked={graphic.show_values ?? true} onChange={(event) => onChange({ graphic: { ...graphic, show_values: event.target.checked } })}/>{t(graphic.kind === 'line-chart' ? 'Show end value' : graphic.kind === 'pie-chart' ? 'Show percentages' : 'Show values')}</label></More></>}
      {(graphic.kind === 'lower-third' || graphic.kind === 'count-up' || graphic.kind === 'chapter-card' || graphic.kind === 'bar-chart' || graphic.kind === 'line-chart' || graphic.kind === 'pie-chart') && <ValueSlider label="Text size" value={text.size} min={20} max={100} step={1} defaultValue={44} onChange={(size, group) => onChange({ size }, group)}/>}
      {!sequence && !drawn && graphic.kind !== 'icon' && graphic.kind !== 'compare-divider' && <Chips label="Style" options={graphic.kind === 'lower-third' || graphic.kind === 'count-up' || graphic.kind === 'chapter-card' || graphic.kind === 'bar-chart' || graphic.kind === 'line-chart' || graphic.kind === 'pie-chart' ? LOWER_STYLES : STYLES} value={graphic.style} onPick={setStyle}/>}
      {graphic.kind !== 'pie-chart' && !drawn && <label className="ed-color"><span>{t('Colour')}</span><input type="color" aria-label={t('Graphic colour')} value={text.color} onChange={(event) => onChange({ color: event.target.value }, `graphic-colour-${text.id}`)}/></label>}
      {graphic.kind !== 'icon' && !drawn && <ValueSlider label="Line width" value={graphic.line_width} min={.001} max={.025} step={.001} defaultValue={.006} unit="%" factor={100} decimals={1} onChange={(line_width, group) => onChange({ graphic: { ...graphic, line_width } }, group)}/>}
      {graphic.kind === 'backlight' && <ValueSlider label="Glow strength" value={graphic.dim ?? .45} min={.1} max={.95} step={.05} defaultValue={.45} unit="%" factor={100} onChange={(dim, group) => onChange({ graphic: { ...graphic, dim } }, group)}/>}
      {graphic.kind === 'spotlight' && <ValueSlider label="Darken the rest" value={graphic.dim ?? .6} min={.1} max={.95} step={.05} defaultValue={.6} unit="%" factor={100} onChange={(dim, group) => onChange({ graphic: { ...graphic, dim } }, group)}/>}
      {(graphic.kind === 'circle' || graphic.kind === 'box' || graphic.kind === 'spotlight' || graphic.kind === 'backlight' || graphic.kind === 'lower-third' || graphic.kind === 'bar-chart' || graphic.kind === 'line-chart' || graphic.kind === 'pie-chart' || graphic.kind === 'visualizer' || (graphic.kind === 'chapter-card' && graphic.card_mode === 'corner')) && <><ValueSlider label="Width" value={graphic.width} min={.05} max={.9} step={.01} defaultValue={.25} unit="%" factor={100} onChange={(width, group) => onChange({ graphic: { ...graphic, width } }, group)}/><ValueSlider label="Height" value={graphic.height} min={.05} max={.9} step={.01} defaultValue={.18} unit="%" factor={100} onChange={(height, group) => onChange({ graphic: { ...graphic, height } }, group)}/></>}
    </Group>
    {graphic.kind === 'spotlight' || graphic.kind === 'backlight' ? <Hint>{t('A spotlight stays where you put it. To light something that moves, use a glow outline or a circle and choose Follow.')}</Hint> : follow}
    <Group title="Entrance" tab="motion" startOpen changed={Boolean(text.enter)} keywords="draw on pop fade animation entrance">
      <AnimationPicker label="Enter" presets={ENTRANCES} value={text.enter} onChange={(enter, group) => onChange({ enter }, group)} onShow={onEnter}/>
      {(graphic.kind === 'lower-third' || graphic.kind === 'count-up' || graphic.kind === 'chapter-card' || graphic.kind === 'bar-chart' || graphic.kind === 'line-chart' || graphic.kind === 'pie-chart') && <AnimationPicker label="Exit" presets={ENTRANCES} value={text.exit} onChange={(exit, group) => onChange({ exit }, group)} onShow={onEnter}/>}
    </Group>
  </Panel>;
}
