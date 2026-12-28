/**
 * Film-style credits (timeline/film-credits.ts), in the Text tab: type the names once, give people a photo or a line
 * drawing if wanted, then put the whole set in the video or add one part. The names are remembered for the next video.
 */
import { useRef, useState } from 'react';
import { ImagePlus, LoaderCircle, Plus, Upload, X } from 'lucide-react';
import { getFocus, photoThumbUrl, uploadMedia } from '../api/client';
import { t } from '../i18n';
import { duration, type Timeline } from '../timeline/model';
import { addPeople, addPoster, creditTimes, CREDIT_TEMPLATES, filmCredits, hasCredits, openingPicture, peopleShown, placeCredits, readCredits, removeCredits, type CreditDetails, type CreditKind, type CreditRole } from '../timeline/film-credits';
import { planSequence, sequenceOf, SEQUENCE_STYLES, type NoSequence, type SequenceStyle } from '../timeline/title-sequence';
import type { Photo } from '../types/photo';
import { newId } from './editor-constants';
import { cameos, wholePicture } from './credit-pictures';
import { InfoHead } from './layout';
import { orderSequence, stopSequence, useSequence } from './title-sequence';
import { useEditor } from './state/EditorContext';
import './credits.css';

const KEY = 'kanaa.credits';
type Saved = { roles: CreditRole[]; rights: string; drawing: boolean };
// Tamil first, then English: one label in both languages, set evenly round its bar (film_lines in timeline_service.py).
const BOTH = ['பாடல் | Lyrics', 'இசை | Music', 'தயாரிப்பு | Production', 'குரல் | Singers', 'இயக்கம் | Directed by', 'படத்தொகுப்பு | Edited by', 'நடிப்பு | Starring', 'நன்றி | Thanks to'];
const START: CreditRole[] = BOTH.slice(0, 3).map((label) => ({ label, name: '' }));
const ROLES = [...BOTH, 'Lyrics', 'Music', 'Singers', 'Produced by', 'Directed by', 'Edited by', 'Starring', 'Thanks to', 'பாடல் வரிகள்', 'இசை', 'பாடியவர்கள்', 'தயாரிப்பு', 'இயக்கம்', 'படத்தொகுப்பு', 'நடிப்பு', 'நன்றி'];
const CARD_SECONDS = 6;
const WHY: Record<NoSequence, string> = { title: 'Give the title first.', time: 'A title sequence needs at least 5 seconds before the first words.', layers: 'This video has too many layers for a title sequence.' };

function remembered(): Saved | null {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? 'null');
    return saved && Array.isArray(saved.roles) ? { roles: saved.roles, rights: String(saved.rights ?? ''), drawing: Boolean(saved.drawing) } : null;
  } catch { return null; }
}
/** What is being typed for each project, kept while other tabs are open. */
const drafts = new Map<number, CreditDetails>();

/** The names this video's credits start from: its own, else those typed for the last one. */
export function firstDetails(projectId: number, timeline: Parameters<typeof readCredits>[0], projectName: string): CreditDetails {
  const saved = remembered(), found = drafts.get(projectId) ?? readCredits(timeline);
  if (!found) return { title: projectName, roles: saved?.roles.length ? saved.roles : START, rights: saved?.rights ?? '' };
  // The video's own names, with the pictures these people were given before.
  return { ...found, title: found.title || projectName, roles: found.roles.map((role) => ({ ...role, picture: role.picture ?? saved?.roles.find((other) => other.name === role.name)?.picture ?? null })) };
}

/** What each template looks like, drawn small: bars for names, a disc for a person. */
function Sample({ kind }: { kind: CreditKind }) {
  const name = (x: number, y: number, w: number, tone = 'name') => <rect className={tone} x={x - w / 2} y={y} width={w} height={tone === 'role' ? 1.6 : tone === 'film' ? 4.2 : 3} rx={0.8}/>;
  return <svg className={`ed-credit-art ${kind}`} viewBox="0 0 96 54" aria-hidden="true">
    <rect className="sky" width="96" height="54"/><circle className="moon" cx="74" cy="12" r="6"/><path className="hill" d="M0 40 Q24 30 48 39 T96 35 V54 H0Z"/>
    {!['opening', 'corner'].includes(kind) && <rect className="dark" width="96" height="54"/>}
    {kind === 'opening' && <>{name(27, 13, 34, 'film')}{[0, 1].map((n) => <g key={n}>{name(27, 23 + n * 9, 10, 'role')}{name(27, 26 + n * 9, [28, 20][n])}</g>)}</>}
    {kind === 'corner' && <><rect className="film" x="6" y="37" width="0.9" height="12"/><rect className="film" x="9" y="37" width="24" height="3.4" rx="0.8"/><rect className="name" x="9" y="42" width="20" height="2.4" rx="0.8"/><rect className="name" x="9" y="46.4" width="14" height="2.4" rx="0.8"/></>}
    {(kind === 'ending' || kind === 'rolling') && <g className="names">{name(48, 9, 36, 'film')}{[0, 1, 2].map((n) => <g key={n}>{name(48, 19 + n * 10, 10, 'role')}{name(48, 22 + n * 10, [30, 20, 26][n])}</g>)}</g>}
    {kind === 'people' && [20, 48, 76].map((x) => <g key={x}><circle className="face" cx={x} cy="21" r="9"/><circle className="head" cx={x} cy="19" r="3"/><path className="head" d={`M${x - 5} 27 a5 5 0 0 1 10 0Z`}/>{name(x, 35, 9, 'role')}{name(x, 38.5, 20)}</g>)}
    {kind === 'poster' && <><rect className="face" x="8" y="13" width="36" height="28" rx="1"/><path className="head" d="M8 37 l10-10 8 7 7-8 11 11 v4 H8Z"/>{name(69, 13, 30, 'film')}{[0, 1].map((n) => <g key={n}>{name(69, 23 + n * 9, 10, 'role')}{name(69, 26 + n * 9, [28, 20][n])}</g>)}</>}
  </svg>;
}
/** The title sequence drawn small: one name close, the next one far, and the light ahead. */
const SequenceSample = () => <svg className="ed-credit-art sequence" viewBox="0 0 96 54" aria-hidden="true">
  <defs><radialGradient id="sequence-light" cx="60%" cy="42%" r="60%"><stop offset="0" stopColor="#e9b768"/><stop offset=".35" stopColor="#6b4c25"/><stop offset="1" stopColor="#0d0a08"/></radialGradient></defs>
  <rect width="96" height="54" fill="url(#sequence-light)"/>
  <g className="near"><path className="role" d="M12 20 L32 21.4 V23.4 L12 22.6Z"/><path className="film" d="M8 26 L44 28 V34.6 L8 36Z"/></g>
  <g className="far"><path className="film" d="M62 23 H78 V26 H62Z" opacity=".6"/></g>
  {[[16, 10], [70, 12], [84, 34], [52, 44], [28, 46], [90, 18], [44, 14]].map(([x, y]) => <circle key={x} className="name" cx={x} cy={y} r=".7"/>)}
</svg>;

export function CreditsPanel({ pictures, projectName }: { pictures: Photo[]; projectName: string }) {
  const { timeline, change, now, seek, projectId, addMedia, mediaById } = useEditor();
  const [details, setDetails] = useState<CreditDetails>(() => firstDetails(projectId, timeline, projectName));
  const [drawing, setDrawing] = useState(() => remembered()?.drawing ?? false);
  const [rolling, setRolling] = useState(false);
  const [style, setStyle] = useState<SequenceStyle | null>(() => sequenceOf(timeline)?.title_sequence?.style ?? null);  // None: the names stand still at the opening.
  const making = useSequence();
  const [picking, setPicking] = useState<number | 'poster' | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null), [failed, setFailed] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const known = (id: number) => mediaById?.get(id) ?? pictures.find((item) => item.id === id);

  const keep = (next: CreditDetails, asDrawing = drawing) => {
    setDetails(next); setDrawing(asDrawing); drafts.set(projectId, next);
    try { localStorage.setItem(KEY, JSON.stringify({ roles: next.roles, rights: next.rights, drawing: asDrawing })); } catch { /* It just isn't remembered. */ }
  };
  const setRole = (index: number, changes: Partial<CreditRole>) => keep({ ...details, roles: details.roles.map((role, at) => (at === index ? { ...role, ...changes } : role)) });
  const named = details.roles.filter((role) => role.name.trim());
  const faces = details.roles.some((role) => role.picture);

  const work = async (doing: () => Promise<string | null>) => {
    setBusy(true); setNote(null);
    try { setNote(await doing()); } catch (problem) { setNote(t((problem as Error).message)); } finally { setBusy(false); }
  };
  /** People left without their picture are never left out quietly. */
  const missed = (next: Timeline, id: string) => (peopleShown(next, id) < named.filter((role) => role.picture).length ? ` ${t('Not every picture fits: three at most, fewer when the video has many layers or a short ending.')}` : '');
  /** Where the person is in the opening picture, so the words stand beside them; in the middle when it can't be told. */
  const focus = async () => {
    const clip = openingPicture(timeline);
    try { return clip ? await getFocus(clip.media_id, clip.in + 1, true) : null; } catch { return null; }
  };
  const whole = () => work(async () => {
    const made = filmCredits(timeline, details, { rolling, focus: await focus(), pictures: await cameos(named, drawing, addMedia) });
    const { opening, corner, ending } = made.shown;
    if (!opening && !corner && !ending) return t('This video has no moment without words long enough for credits. Make the end a little longer, then try again.');
    change(made.timeline);
    seek(ending ? ending[0] + 3 : (opening ?? corner!)[0] + 1.5);
    const missing = [!opening && t('the opening'), !corner && t('the corner'), !ending && t('the ending')].filter(Boolean);
    if (style) sequence(made.timeline, style);
    return (missing.length ? `${t('Credits are in. No room without covering words:')} ${missing.join(', ')}.` : t('Credits are in the whole video.')) + (ending ? missed(made.timeline, 'credit-end-people') : '');
  });
  /** Makes the title sequence for the video as it is now. The still opening stays until it is ready. */
  const sequence = (from: Timeline, look: SequenceStyle) => { const plan = planSequence(from, details, look); setFailed(typeof plan === 'string' ? WHY[plan] : null); if (typeof plan !== 'string') orderSequence(from, plan); };
  const add = (kind: CreditKind, picture?: Photo) => work(async () => {
    if (kind === 'people' || kind === 'poster') {
      // At the playhead, inside the video.
      const total = duration(timeline), start = Math.max(0, Math.min(now, total - CARD_SECONDS)), span: [number, number] = [start, Math.min(total, start + CARD_SECONDS)], id = `credit-${kind}-${newId().slice(0, 8)}`;
      const next = kind === 'people' ? addPeople(timeline, details, await cameos(named, drawing, addMedia), span, id) : addPoster(timeline, details, await wholePicture(picture!, drawing, addMedia), span, id);
      change(next);
      seek(start + 2.5);
      return t('Added at the playhead. Drag it on the timeline to move it.') + (kind === 'people' ? missed(next, id) : '');
    }
    const next = placeCredits(timeline, kind, details, kind === 'ending' || kind === 'rolling' ? await cameos(named, drawing, addMedia) : undefined, kind === 'opening' ? await focus() : null);
    if (!next) return t(kind === 'opening' ? 'There is no room before the first words.' : kind === 'corner' ? 'There is no break in the singing long enough.' : 'There is no room after the last words. Make the end a little longer, then try again.');
    change(next);
    const times = creditTimes(removeCredits(next));
    seek(((kind === 'opening' ? times.opening : kind === 'corner' ? times.corner : times.ending)?.[0] ?? now) + (kind === 'rolling' ? 5 : 2.5));
    return (kind === 'ending' || kind === 'rolling' ? missed(next, 'credit-end-people').trim() : '') || null;
  });
  const choose = (item: Photo) => {
    const place = picking;
    setPicking(null);
    if (place === 'poster') void add('poster', item);
    else if (place !== null) setRole(place, { picture: item.id });
  };
  const upload = (chosen: File | undefined) => { if (chosen) void work(async () => { const item = await uploadMedia(chosen); addMedia(item); choose(item); return null; }); };
  const picker = picking !== null && <div className="ed-credit-picker" role="group" aria-label={t('Choose a picture')}>
    <button className="ed-button wide" onClick={() => file.current?.click()}><Upload size={13}/>{t('From this Mac…')}</button>
    <div className="ed-media-grid ed-backgrounds">{pictures.slice(0, 60).map((item) => <button key={item.id} className="ed-tile-add" title={item.filename} aria-label={`${t('Use')} ${item.filename}`} onClick={() => choose(item)}><img src={photoThumbUrl(item.id)} alt="" loading="lazy"/></button>)}</div>
  </div>;

  return <section className="ed-add ed-credits" aria-label={t('Credits')}>
    <InfoHead info={<>{t('Type the names once. They are remembered for your next video.')} {t('Click any credit in the video to change its words: the role, then the name, and a blank line before the next.')}</>}>{t('Credits')}</InfoHead>
    <label className="ed-field-row">{t('Title')}<input data-keep-language value={details.title} maxLength={80} onChange={(event) => keep({ ...details, title: event.target.value })}/></label>
    <datalist id="credit-roles">{ROLES.map((role) => <option key={role} value={role}/>)}</datalist>
    <ol className="ed-credit-rows">{details.roles.map((role, index) => { const shown = role.picture ? known(role.picture) : undefined; return <li key={index}>
      <button className="ed-credit-face" aria-label={`${t(shown ? 'Change the picture' : 'Add a picture')}: ${role.name || role.label}`} title={t(shown ? 'Change the picture' : 'Add a picture')} aria-expanded={picking === index} onClick={() => setPicking(picking === index ? null : index)}>
        {role.picture ? <img src={photoThumbUrl(role.picture)} alt=""/> : <ImagePlus size={14}/>}</button>
      <span className="ed-credit-words" data-keep-language>
        <input className="role" list="credit-roles" aria-label={`${t('Role')} ${index + 1}`} placeholder={t('Role')} value={role.label} maxLength={40} onChange={(event) => setRole(index, { label: event.target.value })}/>
        <input aria-label={`${t('Name')} ${index + 1}`} placeholder={t('Name')} value={role.name} maxLength={80} onChange={(event) => setRole(index, { name: event.target.value })}/>
        <button className="ed-icon small" aria-label={`${t('Remove')} ${role.name || role.label}`} title={t('Remove')} onClick={() => { setPicking(null); keep({ ...details, roles: details.roles.filter((_, at) => at !== index) }); }}><X size={12}/></button></span>
      {picking === index && <>{role.picture && <button className="ed-button wide" onClick={() => { setRole(index, { picture: null }); setPicking(null); }}>{t('No picture')}</button>}{picker}</>}
    </li>; })}</ol>
    <button className="ed-button wide" disabled={details.roles.length >= 24} onClick={() => keep({ ...details, roles: [...details.roles, { label: '', name: '' }] })}><Plus size={13}/>{t('Add a name')}</button>
    <label className="ed-field-row">{t('Rights line')}<input data-keep-language value={details.rights} maxLength={80} placeholder="℗ 2026 …" onChange={(event) => keep({ ...details, rights: event.target.value })}/></label>
    <div className="ed-credit-choice"><span>{t('Pictures as')}</span><div className="ed-chips ed-even" role="group" aria-label={t('Pictures as')}>
      {([['Photos', false], ['Drawings', true]] as const).map(([label, value]) => <button key={label} className={drawing === value ? 'on' : ''} aria-pressed={drawing === value} onClick={() => keep(details, value)}>{t(label)}</button>)}</div></div>
    <div className="ed-credit-choice"><span>{t('Opening')}</span><div className="ed-chips ed-even" role="group" aria-label={t('Opening')}>
      {([['Names', false], ['Title sequence', true]] as const).map(([label, value]) => <button key={label} className={Boolean(style) === value ? 'on' : ''} aria-pressed={Boolean(style) === value} onClick={() => setStyle(value ? style ?? 'gold' : null)}>{t(label)}</button>)}</div>
      {style && <div className="ed-chips ed-even three" role="group" aria-label={t('Light')}>{SEQUENCE_STYLES.map((item) => <button key={item.id} className={style === item.id ? 'on' : ''} aria-pressed={style === item.id} onClick={() => setStyle(item.id)}>{t(item.label)}</button>)}</div>}</div>
    <div className="ed-credit-choice"><span>{t('Ending')}</span><div className="ed-chips ed-even" role="group" aria-label={t('Ending')}>
      {([['Still', false], ['Rolling', true]] as const).map(([label, value]) => <button key={label} className={rolling === value ? 'on' : ''} aria-pressed={rolling === value} onClick={() => setRolling(value)}>{t(label)}</button>)}</div></div>
    <button className="ed-primary wide" disabled={busy || !named.length} onClick={() => { void whole(); }}>{busy && <LoaderCircle className="spin" size={14}/>}{t(hasCredits(timeline) ? 'Replace credits' : 'Add credits')}</button>
    {note && <p className="ed-tip" role="status">{note}</p>}
    {failed && <p className="ed-tip" role="status">{t(failed)}</p>}
    {making && ('part' in making ? <div className="ed-credit-making" role="status"><span>{t('Making the title sequence…')} {Math.round(making.part)}%</span><button className="ed-icon small" aria-label={t('Stop')} title={t('Stop')} onClick={stopSequence}><X size={12}/></button><div className="ed-progress"><i style={{ width: `${making.part}%` }}/></div></div>
      : <p className="ed-tip" role="status">{'problem' in making ? t(making.problem) : `${t('The title sequence is in.')}${making.left ? ` ${t('There was no time for every name.')}` : ''}`}</p>)}
    <h3 className="ed-sub">{t('Or add one part')}</h3>
    <div className="ed-templates"><button className="ed-template" title={t('The camera flies past each name in 3D, through dust and light, to the title and on into the first scene.')} disabled={busy || !details.title.trim()} onClick={() => sequence(timeline, style ?? 'gold')}><SequenceSample/><span>{t('Title sequence')}</span></button>{CREDIT_TEMPLATES.map((item) => <button key={item.id} className="ed-template" title={t(item.needs === 'people' && !faces ? 'For People, first give someone a picture above.' : item.tip)} disabled={busy || !named.length || (item.needs === 'people' && !faces)} aria-expanded={item.needs === 'picture' ? picking === 'poster' : undefined}
      onClick={() => (item.needs === 'picture' ? setPicking(picking === 'poster' ? null : 'poster') : void add(item.id))}><Sample kind={item.id}/><span>{t(item.label)}</span></button>)}</div>
    {picking === 'poster' && picker}
    <input ref={file} type="file" accept="image/*" hidden aria-label={t('Picture file')} onChange={(event) => { upload(event.target.files?.[0]); event.target.value = ''; }}/>
  </section>;
}
