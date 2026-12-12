import { CompareIdeas } from './CompareIdeas';
import { useEffect, useState } from 'react';
import { Plus, X } from 'lucide-react';
import { t } from '../../i18n';
import KanaaSelect from '../../components/KanaaSelect';
import { cloudIconUrl, findCloudIcons, type CloudIcon } from '../../api/client';
import type { DiagramEdge, DiagramNode, TechIcon, TextItem } from '../../timeline/model';
import { diagramSteps } from '../../timeline/diagram';
import { useEditor } from '../state/EditorContext';
import { ValueSlider } from '../controls';
import { More } from '../layout';
import './diagram-fields.css';

const SHAPES: { id: NonNullable<DiagramNode['shape']>; label: string }[] = [
  { id: 'box', label: 'Box' }, { id: 'round', label: 'Rounded' }, { id: 'cylinder', label: 'Database' }, { id: 'cloud', label: 'Cloud' }, { id: 'person', label: 'Person' },
  { id: 'tile', label: 'Icon tile' }, { id: 'brick', label: 'Building brick' }, { id: 'puzzle', label: 'Puzzle piece' },
];
/** An official AWS, Google Cloud or Azure icon for a box, searched by name among the packs on this Mac. */
function CloudIconPick({ value, onPick }: { value?: string | null; onPick: (id: string | null) => void }) {
  const [query, setQuery] = useState('');
  const [found, setFound] = useState<CloudIcon[]>([]);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    if (!query.trim()) { setFound([]); return; }
    let live = true;
    const wait = window.setTimeout(() => {
      findCloudIcons(query).then((answer) => {
        if (!live) return;
        setFound(answer.icons.slice(0, 8));
        setMissing(!Object.values(answer.installed).some(Boolean));
      }).catch(() => live && setFound([]));
    }, 250);
    return () => { live = false; window.clearTimeout(wait); };
  }, [query]);
  return <div className="ed-cloud-icon">
    {value ? <div className="ed-cloud-icon-chosen">
      <img src={cloudIconUrl(value)} alt="" width={28} height={28}/>
      <span>{value}</span>
      <button className="ed-icon small" aria-label={t('Remove cloud icon')} onClick={() => onPick(null)}><X size={14}/></button>
    </div> : null}
    <input className="ed-text" aria-label={t('Cloud icon')} placeholder={t('Cloud icon: S3, Lambda, BigQuery, Azure OpenAI…')} value={query} onChange={(event) => setQuery(event.target.value)}/>
    {missing && <span className="ed-tip">{t('The AWS, Google Cloud and Azure icon packs are not on this Mac.')}</span>}
    {found.length > 0 && <div className="ed-cloud-icon-results" role="listbox" aria-label={t('Cloud icons')}>
      {found.map((icon) => <button key={icon.id} role="option" aria-selected={icon.id === value} title={`${icon.vendor} · ${icon.name}`} onClick={() => { onPick(icon.id); setQuery(''); }}>
        <img src={cloudIconUrl(icon.id)} alt="" width={28} height={28} loading="lazy"/><span>{icon.name}</span>
      </button>)}
    </div>}
  </div>;
}

const STEPS = Array.from({ length: 8 }, (_, n) => n);
const ICONS: { id: TechIcon; label: string }[] = [
  { id: 'database', label: 'Database' }, { id: 'server', label: 'Server' }, { id: 'cloud', label: 'Cloud' }, { id: 'layers', label: 'Layers' },
  { id: 'lock', label: 'Lock' }, { id: 'shield', label: 'Shield' }, { id: 'key', label: 'Key' }, { id: 'user', label: 'Person' },
  { id: 'clock', label: 'Clock' }, { id: 'bolt', label: 'Speed' }, { id: 'gear', label: 'Settings' }, { id: 'chart', label: 'Chart' },
  { id: 'share', label: 'Share' }, { id: 'search', label: 'Search' }, { id: 'snowflake', label: 'Snowflake' }, { id: 'globe', label: 'World' },
  { id: 'money', label: 'Money' }, { id: 'code', label: 'Code' },
  { id: 'table', label: 'Table' }, { id: 'warehouse', label: 'Warehouse' }, { id: 'stream', label: 'Stream' }, { id: 'task', label: 'Task' },
  { id: 'pipe', label: 'Pipe' }, { id: 'stage', label: 'Stage' }, { id: 'bucket', label: 'Bucket' }, { id: 'queue', label: 'Queue' },
  { id: 'api', label: 'API' }, { id: 'function', label: 'Function' }, { id: 'container', label: 'Container' }, { id: 'ai', label: 'AI' },
  { id: 'dashboard', label: 'Dashboard' }, { id: 'laptop', label: 'Laptop' }, { id: 'file', label: 'File' }, { id: 'network', label: 'Network' },
  { id: 'sync', label: 'Replication' }, { id: 'firewall', label: 'Firewall' }, { id: 'mobile', label: 'Phone' }, { id: 'mail', label: 'Email' },
  { id: 'agent', label: 'AI agent' }, { id: 'llm', label: 'LLM' }, { id: 'tool', label: 'Tool' }, { id: 'memory', label: 'Memory' },
  { id: 'vector-store', label: 'Vector store' }, { id: 'retrieval', label: 'Retrieval (RAG)' }, { id: 'mcp', label: 'MCP server' },
  { id: 'guardrail', label: 'Guardrail' }, { id: 'prompt', label: 'Prompt' }, { id: 'orchestrator', label: 'Orchestrator' },
  { id: 'human-review', label: 'Human review' }, { id: 'evaluation', label: 'Evaluation' }, { id: 'embedding', label: 'Embeddings' },
];

/** Boxes and arrows of a diagram, each with the step it appears in; steps timed to the playhead like a step list. */
export function DiagramGraphicFields({ text, onChange }: { text: TextItem; onChange: (changes: Partial<TextItem>, group?: string) => void }) {
  const graphic = text.graphic!, { now } = useEditor();
  const nodes = graphic.diagram_nodes ?? [], edges = graphic.diagram_edges ?? [];
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState('');
  const steps = diagramSteps(text), times = graphic.step_times ?? [];
  const setNodes = (next: DiagramNode[], group?: string) => onChange({ graphic: { ...graphic, diagram_nodes: next, comparison_labels: graphic.comparison_labels ? Object.fromEntries(Object.entries(graphic.comparison_labels).filter(([id]) => next.some(n => n.id === id))) : undefined, diagram_edges: edges.filter((e) => next.some((n) => n.id === e.source) && next.some((n) => n.id === e.target)) } }, group);
  const setEdges = (next: DiagramEdge[], group?: string) => onChange({ graphic: { ...graphic, diagram_edges: next } }, group);
  const node = (index: number, change: Partial<DiagramNode>, group?: string) => setNodes(nodes.map((n, i) => (i === index ? { ...n, ...change } : n)), group);
  const edge = (index: number, change: Partial<DiagramEdge>) => setEdges(edges.map((e, i) => (i === index ? { ...e, ...change } : e)));
  const freeId = () => { let n = nodes.length + 1; while (nodes.some((x) => x.id === `n${n}`)) n += 1; return `n${n}`; };
  const stepPick = (value: number | undefined, pick: (step: number) => void, label: string) => (
    <KanaaSelect aria-label={label} value={String(value ?? 0)} onChange={(event) => pick(Number(event.target.value))}>{STEPS.map((s) => <option key={s} value={String(s)}>{t('Step')} {s + 1}</option>)}</KanaaSelect>
  );
  return <>
    <CompareIdeas key={text.id} source={text}/>
    {text.scene_anchor && <button className="ed-button" onClick={() => onChange({ scene_anchor: null })}>{t('Unlink timing from speech')}</button>}
    <div className="ed-diagram-list" role="list" aria-label={t('Boxes')}>
      <span className="ed-subhead">{t('Boxes')}</span>
      {nodes.map((n, i) => <div key={n.id} className="ed-diagram-row" role="listitem">
        <input className="ed-text" aria-label={t('Box words')} lang="ta" value={n.label} maxLength={60} onChange={(event) => event.target.value.trim() && node(i, { label: event.target.value }, `diagram-label-${n.id}`)}/>
        {stepPick(n.step, (step) => node(i, { step }), t('Appears in'))}
        <button className="ed-icon small" aria-label={t('Box settings')} aria-expanded={open === n.id} onClick={() => setOpen(open === n.id ? null : n.id)}>⋯</button>
        <button className="ed-icon small" aria-label={t('Remove box')} disabled={nodes.length < 2} onClick={() => setNodes(nodes.filter((_, j) => j !== i))}><X size={14}/></button>
        {open === n.id && <div className="ed-diagram-more">
          <input className="ed-text" aria-label={t('Second line')} placeholder={t('Second line')} value={n.sub ?? ''} maxLength={60} onChange={(event) => node(i, { sub: event.target.value || null }, `diagram-sub-${n.id}`)}/>
          <KanaaSelect aria-label={t('Icon')} value={n.icon ?? ''} onChange={(event) => node(i, { icon: (event.target.value || null) as TechIcon | null })}><option value="">{t('No icon')}</option>{ICONS.map((icon) => <option key={icon.id} value={icon.id}>{t(icon.label)}</option>)}</KanaaSelect>
          <CloudIconPick value={n.logo} onPick={(logo) => node(i, { logo })}/>
          <KanaaSelect aria-label={t('Shape')} value={n.shape ?? 'box'} onChange={(event) => node(i, { shape: event.target.value as DiagramNode['shape'] })}>{SHAPES.map((s) => <option key={s.id} value={s.id}>{t(s.label)}</option>)}</KanaaSelect>
          <ValueSlider label={t('Across')} value={n.x} min={0} max={1} step={.01} defaultValue={.5} factor={100} unit="%" onChange={(x, group) => node(i, { x }, group)}/>
          <ValueSlider label={t('Down')} value={n.y} min={0} max={1} step={.01} defaultValue={.5} factor={100} unit="%" onChange={(y, group) => node(i, { y }, group)}/>
          <ValueSlider label={t('Width')} value={n.w ?? .22} min={.06} max={1} step={.01} defaultValue={.22} factor={100} unit="%" onChange={(w, group) => node(i, { w }, group)}/>
          <ValueSlider label={t('Height')} value={n.h ?? .14} min={.06} max={1} step={.01} defaultValue={.14} factor={100} unit="%" onChange={(h, group) => node(i, { h }, group)}/>
        </div>}
      </div>)}
      <button className="ed-btn" disabled={nodes.length >= 12} onClick={() => setNodes([...nodes, { id: freeId(), label: t('New box'), x: .5, y: .5, step: Math.min(7, steps) }])}><Plus size={14}/>{t('Add box')}</button>
    </div>
    <div className="ed-diagram-list" role="list" aria-label={t('Arrows')}>
      <span className="ed-subhead">{t('Arrows')}</span>
      {edges.map((e, i) => <div key={i} className="ed-diagram-row arrow" role="listitem">
        <KanaaSelect aria-label={t('From')} value={e.source} onChange={(event) => edge(i, { source: event.target.value })}>{nodes.map((n) => <option key={n.id} value={n.id}>{n.label}</option>)}</KanaaSelect>
        <span aria-hidden="true">→</span>
        <KanaaSelect aria-label={t('To')} value={e.target} onChange={(event) => edge(i, { target: event.target.value })}>{nodes.filter((n) => n.id !== e.source).map((n) => <option key={n.id} value={n.id}>→ {n.label}</option>)}</KanaaSelect>
        <button className="ed-icon small" aria-label={t('Remove arrow')} onClick={() => setEdges(edges.filter((_, j) => j !== i))}><X size={14}/></button>
        <input className="ed-text" aria-label={t('Arrow words')} placeholder={t('Arrow words')} lang="ta" value={e.label ?? ''} maxLength={50} onChange={(event) => edge(i, { label: event.target.value || null })}/>
        <span className="ed-diagram-step">{stepPick(e.step, (step) => edge(i, { step }), t('Appears in'))}</span>
        <label className="ed-check"><input type="checkbox" checked={e.flow ?? false} onChange={(event) => edge(i, { flow: event.target.checked })}/>{t('Data flows')}</label>
        <label className="ed-check"><input type="checkbox" checked={e.dashed ?? false} onChange={(event) => edge(i, { dashed: event.target.checked })}/>{t('Dashed')}</label>
      </div>)}
      <button className="ed-btn" disabled={nodes.length < 2 || edges.length >= 16} onClick={() => setEdges([...edges, { source: nodes[0].id, target: nodes[1].id, step: Math.min(7, steps - 1) }])}><Plus size={14}/>{t('Add arrow')}</button>
    </div>
    {error && <p className="ed-error">{t(error)}</p>}
    <button className="ed-btn" disabled={times.length >= steps} onClick={() => {
      const at = Math.round((now - text.start) * 1000000) / 1000000;
      if (at < 0 || at >= text.length || (times.length > 0 && at <= times[times.length - 1])) { setError('Move the playhead forward inside this clip.'); return; }
      setError(''); onChange({ scene_anchor: null, graphic: { ...graphic, step_times: [...times, at] } });
    }}>{times.length >= steps ? t('All steps timed') : t('Time each step to the playhead')} ({Math.min(times.length + 1, steps)}/{steps})</button>
    {times.length > 0 && <More><p>{times.map((at, i) => `${i + 1}: ${at.toFixed(2)}s`).join(' · ')}</p><button className="ed-btn" onClick={() => onChange({ scene_anchor: null, graphic: { ...graphic, step_times: null } })}>{t('Use even timing')}</button></More>}
  </>;
}
