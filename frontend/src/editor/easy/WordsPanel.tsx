/**
 * What the simple editor shows for a lyric or a title: its words, how they appear, their letters and their place.
 * Every choice shows itself on the picture at once, for all the lyrics or only this one. The full settings are one
 * tap further, under More choices.
 */
import { useContext, useEffect, useMemo, useState, type CSSProperties, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, ChevronRight } from 'lucide-react';
import { useEditor, useEditorPanel } from '../state/EditorContext';
import { SimpleContext } from '../layout';
import { TextInspector, type TextInspectorBindings } from '../inspectors/TextInspector';
import { loadBundledFonts } from '../inspectors/parts';
import { clipLength, mainLayer, type TextItem, type Timeline } from '../../timeline/model';
import { allLyrics, changeWords, ENTRANCES, entranceOf, isBehindPerson, LETTERS, lettersOf, placeOf, setBehindPerson, setEntrance, setLetters, setPlace, setSungLight, type Place } from '../../timeline/simple-words';
import { ENGLISH_FONTS, TAMIL_FONTS } from '../../timeline/templates';
import { t } from '../../i18n';
import { photoThumbUrl } from '../../api/client';
import { ez } from './easy-words';

const SHOW_AFTER = 1.2;     // Seconds a line plays on once it has appeared.
const SAID_MS = 4500;
const PLACES: [Place, string][] = [['top', 'Top'], ['center', 'Middle'], ['bottom', 'Bottom']];
const LATIN_FONTS = ['Noto Sans', 'Inter', 'Futura', 'Baskerville', 'Georgia', 'Snell Roundhand', 'Marker Felt'].flatMap((family) => ENGLISH_FONTS.find((font) => font.family === family) ?? []);
const TAMIL = /\p{Script=Tamil}/u;
const newId = () => crypto.randomUUID();

/** Short words, so each small picture can show how several of them arrive. */
const SAMPLE = { tamil: ['வா', 'வா', 'நிலவே'], latin: ['Come', 'to', 'me'] };

export function Seg<T extends string>({ label, options, value, onPick }: { label: string; options: [T, string][]; value: T | null; onPick: (value: T) => void }) {
  return <div className="ez-seg" role="group" aria-label={ez(label)}>{options.map(([id, name]) => <button key={id} className={value === id ? 'on' : ''} aria-pressed={value === id} onClick={() => onPick(id)}>{ez(name)}</button>)}</div>;
}

export function Switch({ label, note, on, onChange }: { label: string; note?: string; on: boolean; onChange: (on: boolean) => void }) {
  return <label className="ez-switch"><span>{ez(label)}{note && <small>{ez(note)}</small>}</span><input type="checkbox" role="switch" checked={on} onChange={(event) => onChange(event.target.checked)}/><i aria-hidden="true"/></label>;
}

const Part = ({ title, now, children }: { title: string; now?: string | null; children: ReactNode }) => <section className="ez-part"><h3>{ez(title)}{now && <span>{ez(now)}</span>}</h3>{children}</section>;

/** The text settings: the simple ones in the simple editor, everything elsewhere. */
export function WordsPanel() {
  const simple = useContext(SimpleContext);
  const { text } = useEditorPanel<TextInspectorBindings>('text');
  const [more, setMore] = useState(false);
  useEffect(() => { setMore(false); }, [text.id]);
  if (!simple || text.graphic) return <TextInspector/>;
  if (more) return <><button className="ez-more-back" onClick={() => setMore(false)}><ArrowLeft size={16} strokeWidth={1.6}/>{ez('Simple choices')}</button><TextInspector/></>;
  return <SimpleWords onMore={() => setMore(true)}/>;
}

function SimpleWords({ onMore }: { onMore: () => void }) {
  const { text, onChange, onShow } = useEditorPanel<TextInspectorBindings>('text');
  const { timeline, change, undo } = useEditor();
  const lyrics = useMemo(() => allLyrics(timeline), [timeline]);
  const isLyric = lyrics.some((line) => line.id === text.id) && lyrics.length > 1;
  const [scope, setScope] = useState<'all' | 'one'>('all');
  const all = isLyric && scope === 'all';
  const ids = all ? lyrics.map((line) => line.id) : [text.id];

  const [draft, setDraft] = useState(text.text);
  useEffect(() => { setDraft(text.text); }, [text.id, text.text]);
  useEffect(loadBundledFonts, []);

  const [said, setSaid] = useState<string | null>(null);
  useEffect(() => { if (!said) return; const timer = window.setTimeout(() => setSaid(null), SAID_MS); return () => window.clearTimeout(timer); }, [said]);
  /** Applies a choice, says what it changed and plays the line, so the choice is seen where it matters. */
  const apply = (next: Timeline, play = false, message?: string) => {
    if (next === timeline) return;
    change(next);
    setSaid(message ?? (all ? ez('All {count} lyrics changed.', { count: ids.length }) : ez(isLyric ? 'Only this lyric changed.' : 'Changed.')));
    if (play) window.setTimeout(() => onShow(text.start, Math.min(text.start + text.length, text.start + 1 + SHOW_AFTER)), 60);
  };

  const picture = useMemo(() => {
    const clip = mainLayer(timeline).items.find((item) => text.start >= item.start - 1e-6 && text.start < item.start + clipLength(item));
    return clip ? photoThumbUrl(clip.media_id) : null;
  }, [timeline, text.start]);
  const tamil = TAMIL.test(text.text);
  const words = tamil ? SAMPLE.tamil : SAMPLE.latin;
  const fonts = tamil ? TAMIL_FONTS : LATIN_FONTS;
  const font = (tamil ? text.tamil_font : text.font) ?? fonts[0].family;
  const entrance = entranceOf(text), letters = lettersOf(text);
  const behind = isBehindPerson(timeline, text);
  const stage = document.querySelector('.ed-stage');

  return <div className="ez-words-panel">
    <textarea className="ez-line-text" aria-label={ez(isLyric ? 'Lyric' : 'Title')} lang="ta" value={draft} maxLength={500} rows={2}
      onChange={(event) => { setDraft(event.target.value); setSaid(null); if (event.target.value.trim()) onChange({ text: event.target.value }, `text-${text.id}`); }} onBlur={() => { if (!draft.trim()) setDraft(text.text); }}/>
    {isLyric && <Seg label="Change" options={[['all', 'All lyrics'], ['one', 'Only this one']]} value={scope} onPick={setScope}/>}
    <Part title={all ? 'How they appear' : 'How it appears'} now={entrance ? null : 'Its own way'}>
      <div className="ez-tiles">{ENTRANCES.map(({ id, label }) => <button key={id} className={`ez-tile${entrance === id ? ' on' : ''}`} aria-pressed={entrance === id} onClick={() => apply(setEntrance(timeline, ids, id), true)}>
        <span className={`ez-tile-picture ez-show-${id}`} style={{ backgroundImage: picture ? `url("${picture}")` : undefined }}><b data-keep-language style={{ fontFamily: `"${font}"` }}>{words.map((word, index) => <u key={index} style={{ '--i': index } as CSSProperties}>{word}</u>)}</b></span>
        <span>{ez(label)}</span></button>)}</div>
    </Part>
    <Part title="Letters" now={LETTERS.find((item) => item.id === letters)?.label}>
      <div className="ez-letters">{LETTERS.map(({ id, label }) => <button key={id} className={letters === id ? 'on' : ''} aria-pressed={letters === id} aria-label={ez(label)} title={ez(label)} onClick={() => apply(setLetters(timeline, ids, id))}><b className={`ez-letter-${id}`} data-keep-language>{tamil ? 'அ' : 'A'}</b></button>)}</div>
      <div className="ez-letters ez-fonts" role="group" aria-label={t('Font')}>{fonts.map(({ family, label }) => <button key={family} className={font === family ? 'on' : ''} aria-pressed={font === family} aria-label={label} title={label} onClick={() => apply(changeWords(timeline, ids, () => (tamil ? { tamil_font: family } : { font: family })))}><b data-keep-language style={{ fontFamily: `"${family}"` }}>{tamil ? 'அ' : 'Aa'}</b></button>)}</div>
    </Part>
    <Part title="Where on the picture"><Seg label="Where on the picture" options={PLACES} value={placeOf(text)} onPick={(place) => apply(setPlace(timeline, ids, place), true)}/></Part>
    {isLyric && <Switch label="Light up as sung" on={Boolean(text.karaoke)} onChange={(on) => apply(setSungLight(timeline, ids, on), on)}/>}
    <Switch label="Behind the person" note={all ? 'Only this lyric' : undefined} on={behind} onChange={(on) => {
      const next = setBehindPerson(timeline, text.id, on, newId);
      if (next === timeline) setSaid(ez('There is no room to do that here.')); else apply(next, false, on ? ez('Finding the person. This can take a minute.') : ez('Changed.'));
    }}/>
    <button className="ez-row" onClick={onMore}>{ez('More choices')}<ChevronRight size={16} strokeWidth={1.6}/></button>
    {said && stage && createPortal(<div className="ez-said" role="status">{said}<button onClick={() => { undo?.(); setSaid(null); }}>{ez('Undo')}</button></div>, stage)}
  </div>;
}
