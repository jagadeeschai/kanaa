/**
 * The simple editor's Feel: one of four ways for the whole video to move. The words and the way pictures arrive change
 * at once; the camera moves take minutes to make, so they are asked for separately. The themes are under More choices.
 */
import { useContext, useMemo, useState } from 'react';
import { ArrowLeft, ChevronRight, Clapperboard, LoaderCircle, Sparkles } from 'lucide-react';
import { photoThumbUrl } from '../../api/client';
import { openMovieMaker } from '../../components/MovieMaker';
import { redress } from '../../timeline/movie';
import { livingSource } from '../../timeline/living';
import { mainLayer } from '../../timeline/model';
import { applyFeel, feelMoves, feelOf, FEELS, feelWords, movesTake, type FeelId } from '../../timeline/simple-feel';
import { arrivingPictures } from '../../timeline/simple-pictures';
import { t } from '../../i18n';
import { SimpleContext } from '../layout';
import type { EditorLeftRailBindings } from '../panels/EditorLeftRail';
import { ThemesTabSection1 } from '../panels/tabs/ThemesTab';
import { useEditor, useEditorPanel } from '../state/EditorContext';
import { makeFeelMoves, stopFeelMoves, useFeelMoves } from './feel-moves';
import { ez } from './easy-words';
import { useMagic } from './magic';
import { MagicPanel } from './MagicPanel';
import { Said, useSaid } from './parts';

const BEFORE = 1.5, AFTER = 3.5;  // Seconds played round a change of picture, long enough for a line to appear too.

export function FeelPanel() {
  const simple = useContext(SimpleContext);
  const { leftTab, timeline } = useEditorPanel<EditorLeftRailBindings>('left');
  const [more, setMore] = useState(false), [magic, setMagic] = useState(false);
  if (leftTab !== 'themes' || !timeline) return null;
  if (!simple) return <ThemesTabSection1/>;
  if (more) return <><button className="ez-more-back" onClick={() => setMore(false)}><ArrowLeft size={16} strokeWidth={1.6}/>{ez('Simple choices')}</button><ThemesTabSection1/></>;
  if (magic) return <MagicPanel onBack={() => setMagic(false)}/>;
  return <SimpleFeel onMore={() => setMore(true)} onMagic={() => setMagic(true)}/>;
}

function SimpleFeel({ onMore, onMagic }: { onMore: () => void; onMagic: () => void }) {
  const { timeline, change, undo, mediaById, now } = useEditor();
  const { engineRef } = useEditorPanel<EditorLeftRailBindings>('left');
  const [said, setSaid] = useSaid();
  const making = useFeelMoves(), magic = useMagic();
  const feel = feelOf(timeline);
  const pictures = mainLayer(timeline).items;
  const nothing = !arrivingPictures(timeline).length && !feelWords(timeline).length;
  const moves = useMemo(() => (feel ? feelMoves(timeline, feel.id, (id) => mediaById?.get(id)?.media_type === 'image') : []), [timeline, feel, mediaById]);
  // Two pictures beside each other in this video, so each small preview shows one really arriving after the other.
  const [first, second] = useMemo(() => { const ids = [...new Set(pictures.map(livingSource))]; const middle = Math.floor(ids.length / 2); return [ids[middle], ids[middle + 1] ?? ids[0]].map((id) => (id === undefined ? undefined : `url("${photoThumbUrl(id)}")`)); }, [pictures]);

  const pick = (id: FeelId) => {
    if (making?.why === 'feel' && 'done' in making) stopFeelMoves();  // They were for the feel before.
    const { timeline: next, kept } = timeline.movie ? redress(timeline, id) : applyFeel(timeline, id);
    change(next);
    // The next change of picture, played at once: that is where the feel shows.
    const arriving = arrivingPictures(next), show = arriving.find((clip) => clip.start >= now) ?? arriving[0];
    if (show) window.setTimeout(() => engineRef?.current?.playRange(Math.max(0, show.start - BEFORE), show.start + AFTER), 60);
    setSaid(`${ez('Your video now feels {feel}.', { feel: ez(FEELS.find((item) => item.id === id)!.label) })}${kept ? ` ${ez('{count} you set yourself stayed as they were.', { count: kept })}` : ''}`);
  };

  return <div className="ez-words-panel">
    {timeline.movie && <button className="ez-row ez-movie" onClick={() => openMovieMaker(timeline)}><Clapperboard size={17} strokeWidth={1.6}/><span><b>{ez('Another version of this film')}</b><small>{ez('Other shots, another song, longer or shorter')}</small></span><ChevronRight size={16} strokeWidth={1.6}/></button>}
    {!nothing && !(timeline.movie && pictures.every((clip) => mediaById?.get(clip.media_id)?.media_type === 'video')) && <button className="ez-magic-card" onClick={onMagic}><i style={{ backgroundImage: second ?? first }}/>
      <span><b><Sparkles size={15}/>{ez('Movie magic')}</b><small>{magic && 'done' in magic ? ez('Being made now…') : ez('Titles, weather, light and glass, placed to the song')}</small></span><ChevronRight size={17} strokeWidth={1.6}/></button>}
    <p className="ez-lead">{ez('How should the whole video move?')}</p>
    {nothing ? <p className="ez-note">{ez('Add a few pictures or words first.')}</p>
      : <div className="ez-feels">{FEELS.map(({ id, label, about }) => <button key={id} className={`ez-feel${feel?.id === id ? ' on' : ''}`} aria-pressed={feel?.id === id} onClick={() => pick(id)}>
        <span className="ez-feel-picture" style={{ backgroundImage: first }}><i className={`ez-shot ez-feels-${id}`} style={{ backgroundImage: second }}/></span>
        <span><b>{ez(label)}</b><small>{ez(about)}</small></span></button>)}</div>}
    <p className="ez-note">{ez('Colours, letters and anything you set on one picture or lyric stay as they are.')}</p>
    {feel && !(making && ('done' in making || making.why === 'feel')) && moves.length > 0 && <div className="ez-offer">
      <p>{ez(moves.length === 1 ? 'The camera can move this way too. 1 picture, about {minutes} min. You can keep working.' : 'The camera can move this way too. {count} pictures, about {minutes} min. You can keep working.', { count: moves.length, minutes: movesTake(timeline, moves) })}</p>
      <button className="ez-soft" onClick={() => makeFeelMoves(moves, timeline)}>{ez('Move the camera too')}</button></div>}
    {making?.why === 'feel' && 'done' in making && <div className="ez-offer" role="status">
      <p className="ez-making"><LoaderCircle className="spin" size={14}/>{ez('Making the camera moves: {done} of {total}', { done: making.done + 1, total: making.total })}</p>
      <progress max={making.total} value={making.done + making.part / 100}/>
      <button className="ez-soft" onClick={stopFeelMoves}>{ez('Stop')}</button></div>}
    {making?.why === 'feel' && 'finished' in making && <p className={making.problem ? 'ez-problem' : 'ez-note'} role="status">{ez(making.finished === 1 ? '1 picture now moves this way.' : '{count} pictures now move this way.', { count: making.finished })}{making.problem && ` ${t('Some could not be made:')} ${t(making.problem)}`}</p>}
    <button className="ez-row" onClick={onMore}>{ez('Themes for a wedding, a birthday…')}<ChevronRight size={16} strokeWidth={1.6}/></button>
    <Said said={said} onUndo={() => { undo?.(); setSaid(null); }}/>
  </div>;
}
