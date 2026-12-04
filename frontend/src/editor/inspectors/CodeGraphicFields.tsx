import { useEffect, useState } from 'react';
import { t } from '../../i18n';
import type { ExplainerGraphic, TextItem } from '../../timeline/model';
import { codeSteps } from '../../timeline/code';
import { useEditor } from '../state/EditorContext';
import { More } from '../layout';
import { Chips } from './parts';
import './diagram-fields.css';

const LANGUAGES = [{ id: 'sql' as const, label: 'SQL' }, { id: 'python' as const, label: 'Python' }, { id: 'bash' as const, label: 'Shell' },
  { id: 'json' as const, label: 'JSON' }, { id: 'yaml' as const, label: 'YAML' }, { id: 'text' as const, label: 'Plain' }];

/** The code, its language and window title, and which lines each step types in (timed to the playhead). */
export function CodeGraphicFields({ text, onChange }: { text: TextItem; onChange: (changes: Partial<TextItem>, group?: string) => void }) {
  const graphic = text.graphic!, { now } = useEditor();
  const canonical = (graphic.code_lines ?? []).join('\n');
  const [draft, setDraft] = useState(canonical), [stepsDraft, setStepsDraft] = useState((graphic.code_steps ?? []).join(', ')), [error, setError] = useState('');
  useEffect(() => { setDraft(canonical); setStepsDraft((graphic.code_steps ?? []).join(', ')); setError(''); }, [text.id]);
  const set = (change: Partial<ExplainerGraphic>, group?: string) => onChange({ graphic: { ...graphic, ...change } }, group);
  const steps = codeSteps(text), times = graphic.step_times ?? [];
  return <>
    <label><span>{t('Code')}</span><textarea className="ed-text ed-code" aria-label={t('Code')} rows={8} spellCheck={false} value={draft} onChange={(event) => {
      const value = event.target.value; setDraft(value);
      const lines = value.replace(/\t/g, '  ').split('\n').slice(0, 24).map((line) => line.slice(0, 100));
      if (!lines.some((line) => line.trim())) { setError('Add the code, one line per line.'); return; }
      setError('');
      set({ code_lines: lines, code_steps: (graphic.code_steps ?? []).filter((n) => n <= lines.length).length ? (graphic.code_steps ?? []).filter((n) => n <= lines.length) : null }, `code-${text.id}`);
    }}/></label>
    <Chips label="Language" options={LANGUAGES} value={graphic.code_language ?? 'sql'} onPick={(code_language) => set({ code_language })}/>
    <label><span>{t('Window title')}</span><input className="ed-text" value={graphic.code_title ?? ''} maxLength={60} placeholder="worksheet.sql" onChange={(event) => set({ code_title: event.target.value || null }, `code-title-${text.id}`)}/></label>
    <label><span>{t('Steps end at lines')}</span><input className="ed-text" value={stepsDraft} placeholder={t('e.g. 1, 4, 7 (empty: a step per line)')} onChange={(event) => {
      setStepsDraft(event.target.value);
      const numbers = event.target.value.split(/[,\s]+/).filter(Boolean).map(Number);
      const lines = graphic.code_lines?.length ?? 0;
      if (!numbers.length) { setError(''); set({ code_steps: null }); return; }
      if (numbers.some((n) => !Number.isInteger(n) || n < 1 || n > lines) || numbers.some((n, i) => i && n <= numbers[i - 1]) || numbers.length > 8) { setError('Each step must show more lines than the last, up to the last line.'); return; }
      setError(''); set({ code_steps: numbers }, `code-steps-${text.id}`);
    }}/></label>
    {error && <p className="ed-error">{t(error)}</p>}
    <button className="ed-btn" disabled={times.length >= steps.length} onClick={() => {
      const at = Math.round((now - text.start) * 1000000) / 1000000;
      if (at < 0 || at >= text.length || (times.length > 0 && at <= times[times.length - 1])) { setError('Move the playhead forward inside this clip.'); return; }
      setError(''); set({ step_times: [...times, at] });
    }}>{times.length >= steps.length ? t('All steps timed') : t('Time each step to the playhead')} ({Math.min(times.length + 1, steps.length)}/{steps.length})</button>
    {times.length > 0 && <More><p>{times.map((at, i) => `${i + 1}: ${at.toFixed(2)}s`).join(' · ')}</p><button className="ed-btn" onClick={() => set({ step_times: null })}>{t('Use even timing')}</button></More>}
  </>;
}
