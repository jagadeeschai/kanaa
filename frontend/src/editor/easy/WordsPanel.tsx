/**
 * What the simple editor shows for a lyric or a title: its words, how they appear, their letters and their place.
 * Every choice shows itself on the picture at once, for all the lyrics or only this one. The full settings are one
 * tap further, under More choices.
 */
import { useContext, useEffect, useMemo, useState, type CSSProperties } from 'react';
import { ArrowLeft, ChevronRight } from 'lucide-react';
import { useEditor, useEditorPanel } from '../state/EditorContext';
import { SimpleContext } from '../layout';
import { TextInspector, type TextInspectorBindings } from '../inspectors/TextInspector';
import { Paints } from '../inspectors/Paints';
import { loadBundledFonts } from '../inspectors/parts';
import { clipLength, mainLayer, type TextItem, type Timeline } from '../../timeline/model';
import { allLyrics, changeWords, ENTRANCES, entranceOf, flowerOf, FLOWERS, isBehindPerson, LETTERS, lettersOf, placeOf, setBehindPerson, setEntrance, setLetters, setPlace, setSungLight, type Place } from '../../timeline/simple-words';
import { ENGLISH_FONTS, TAMIL_FONTS } from '../../timeline/templates';
import { markMine } from '../../timeline/simple-feel';
import { t } from '../../i18n';
import { photoThumbUrl } from '../../api/client';
import { linesToCheck } from '../../timeline/check-lines';
import { removeDepth } from '../../timeline/lyric-depth';
import { LyricDepthSwitch } from './lyric-depth';
import { openCheckLines, toCheck } from '../CheckLines';
import { openLyricTiming } from '../LyricTimingDialog';
import { ez } from './easy-words';
import { Part, Said, Seg, Switch, useSaid } from './parts';

const SHOW_AFTER = 1.2;     // Seconds a line plays on once it has appeared.
const PLACES: [Place, string][] = [['top', 'Top'], ['center', 'Middle'], ['bottom', 'Bottom']];
const LATIN_FONTS = ['Noto Sans', 'Inter', 'Futura', 'Baskerville', 'Georgia', 'Snell Roundhand', 'Marker Felt'].flatMap((family) => ENGLISH_FONTS.find((font) => font.family === family) ?? []);
const TAMIL = /\p{Script=Tamil}/u;
const newId = () => crypto.randomUUID();

/** Short words, so each small picture can show how several of them arrive. */
const SAMPLE = { tamil: ['வா', 'வா', 'நிலவே'], latin: ['Come', 'to', 'me'] };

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

  /** The lines without cinematic depth: another way in, place or person in front takes its place. */
  const flat = () => removeDepth(timeline, ids, newId);

  const [draft, setDraft] = useState(text.text);
  useEffect(() => { setDraft(text.text); }, [text.id, text.text]);
  useEffect(loadBundledFonts, []);

  const [said, setSaid] = useSaid();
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
  const chosen = text.lyric_depth ? null : entrance;
  const behind = isBehindPerson(timeline, text);
  const doubtful = linesToCheck(timeline).length;

  return <div className="ez-words-panel">
    <textarea className="ez-line-text" aria-label={ez(isLyric ? 'Lyric' : 'Title')} lang="ta" value={draft} maxLength={500} rows={2}
      onChange={(event) => { setDraft(event.target.value); setSaid(null); if (event.target.value.trim()) onChange({ text: event.target.value }, `text-${text.id}`); }} onBlur={() => { if (!draft.trim()) setDraft(text.text); }}/>
    {isLyric && <Seg label="Change" options={[['all', 'All lyrics'], ['one', 'Only this one']]} value={scope} onPick={setScope}/>}
    <Part title={all ? 'How they appear' : 'How it appears'} now={text.lyric_depth ? 'Cinematic depth' : entrance ? null : 'Its own way'}>
      {all && <LyricDepthSwitch onOff={() => apply(flat(), true)}/>}
      <div className="ez-tiles">{ENTRANCES.map(({ id, label }) => <button key={id} className={`ez-tile${chosen === id ? ' on' : ''}`} aria-pressed={chosen === id} onClick={() => apply(markMine(setEntrance(flat(), ids, id), ids, 'mine:enter', !all), true)}>
        <span className={`ez-tile-picture ez-show-${id}`} style={{ backgroundImage: picture ? `url("${picture}")` : undefined }}><b data-keep-language style={{ fontFamily: `"${font}"` }}>{words.map((word, index) => <u key={index} style={{ '--i': index } as CSSProperties}>{word}</u>)}</b></span>
        <span>{ez(label)}</span></button>)}</div>
      {entrance === 'flowers' && <Seg label="Which flowers" options={FLOWERS} value={flowerOf(text)} onPick={(flower) => apply(markMine(setEntrance(flat(), ids, 'flowers', flower), ids, 'mine:enter', !all), true)}/>}
      {entrance === 'wood' && <Paints label="Word colours" most={8} colours={text.word_colors ?? [text.color]} id={text.id} onPaint={(word_colors, group) => change(changeWords(flat(), ids, () => ({ word_colors })), group)}/>}
    </Part>
    <Part title="Letters" now={LETTERS.find((item) => item.id === letters)?.label}>
      <div className="ez-letters">{LETTERS.map(({ id, label }) => <button key={id} className={letters === id ? 'on' : ''} aria-pressed={letters === id} aria-label={ez(label)} title={ez(label)} onClick={() => apply(setLetters(timeline, ids, id))}><b className={`ez-letter-${id}`} data-keep-language>{tamil ? 'அ' : 'A'}</b></button>)}</div>
      <div className="ez-letters ez-fonts" role="group" aria-label={t('Font')}>{fonts.map(({ family, label }) => <button key={family} className={font === family ? 'on' : ''} aria-pressed={font === family} aria-label={label} title={label} onClick={() => apply(changeWords(timeline, ids, () => (tamil ? { tamil_font: family } : { font: family })))}><b data-keep-language style={{ fontFamily: `"${family}"` }}>{tamil ? 'அ' : 'Aa'}</b></button>)}</div>
    </Part>
    <Part title="Where on the picture"><Seg label="Where on the picture" options={PLACES} value={placeOf(text)} onPick={(place) => apply(setPlace(flat(), ids, place), true)}/></Part>
    {isLyric && <Switch label="Light up as sung" on={Boolean(text.karaoke)} onChange={(on) => apply(setSungLight(timeline, ids, on), on)}/>}
    <Switch label="Behind the person" note={all ? 'Only this lyric' : undefined} on={behind} onChange={(on) => {
      const next = setBehindPerson(removeDepth(timeline, [text.id], newId), text.id, on, newId);
      if (next === timeline) setSaid(ez('There is no room to do that here.')); else apply(next, false, on ? ez('Finding the person. This can take a minute.') : ez('Changed.'));
    }}/>
    {isLyric && doubtful > 0 && <button className="ez-row" onClick={openCheckLines}>{toCheck(doubtful)}<ChevronRight size={16} strokeWidth={1.6}/></button>}
    {isLyric && <button className="ez-row" onClick={openLyricTiming}>{t('Fix my lyric timing')}<ChevronRight size={16} strokeWidth={1.6}/></button>}
    <button className="ez-row" onClick={onMore}>{ez('More choices')}<ChevronRight size={16} strokeWidth={1.6}/></button>
    <Said said={said} onUndo={() => { undo?.(); setSaid(null); }}/>
  </div>;
}
