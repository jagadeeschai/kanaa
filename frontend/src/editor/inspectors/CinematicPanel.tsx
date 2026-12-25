/**
 * The Cinematic tab: every cinematic look for one clip in one place, without covering the preview. Each look is a card
 * in the order they stack (colour match, sky, night, rays, air, lens, slow motion, motion blur), with an on/off switch,
 * its presets and Fine-tune. Changes are a draft: a still preview at the playhead shows them in a second or two (hold
 * \ or the picture to see the original), and Apply looks makes them, all at once, through the stack (timeline/stack.ts).
 */
import { InfoRow, useShort } from '../layout';
import { useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Eye, LoaderCircle, Sparkles } from 'lucide-react';
import { photoThumbUrl, requestJson, waitForJob } from '../../api/client';
import { useSongBeats } from '../hooks/useSongBeats';
import { hitsFor } from '../../timeline/beatsync';
import { t } from '../../i18n';
import { ATMOSPHERE_PRESETS } from '../../timeline/atmosphere';
import { LENS_PRESETS } from '../../timeline/lens';
import { LIGHTS, LIGHT_HUES, LIVING_WEATHER, type LightId } from '../../timeline/living';
import { AMOUNTS, type HowMuch } from '../../timeline/simple-pictures';
import { canStop, howMuch, isPlain, lightRound, NO_MAGIC, standsFor, STANDS, stopAt, withFreeze, withGoing, goingOf, withLightRound, withWho, type Stands } from '../../timeline/video-magic';
import { usePeopleInPart, WhoPicker } from '../WhoPicker';
import { clipLength, mainLayer, type Clip } from '../../timeline/model';
import { BLUR_PRESETS } from '../../timeline/motionblur';
import { NIGHT_MOODS } from '../../timeline/night';
import { RAYS_PRESETS } from '../../timeline/rays';
import { SKY_CHOICES } from '../../timeline/sky';
import { SLOW_FACTORS } from '../../timeline/slowmo';
import { FILM_STOCKS, stockOf, withStock } from '../../timeline/filmstock';
import { HALATION_PRESETS, SHAKE_PRESETS, WEAVE_PRESETS, BREATHING_PRESETS } from '../../timeline/film';
import { cannotLook, LOOK_ORDER, looksOf, originalPart, withLook, withoutLook, type Look, type LookKind, type Tune } from '../../timeline/stack';
import { openDirector } from '../DirectorDialog';
import { openMatch } from '../MatchDialog';
import { restyle, restyleEach } from '../looks';
import { RingAgain } from '../video-magic';
import { looksForEvery } from '../../timeline/lookall';
import { EditorContext } from '../state/EditorContext';
import { TuneSection, type TuneLook } from '../TuneSection';

type Option = { id: string | number; label: string; about: string };
const CARDS: Record<LookKind, { title: string; about: string; tune?: TuneLook }> = {
  match: { title: 'Colour match', about: 'Take on the colour of another shot.', tune: 'match' },
  new_sky: { title: 'New sky', about: 'A new sky, the land relit to match.', tune: 'sky' },
  night: { title: 'Day for night', about: 'A believable night from a daytime shot.', tune: 'night' },
  rays: { title: 'God rays', about: 'Beams of light from the sun.', tune: 'rays' },
  atmosphere: { title: 'Atmosphere', about: 'Mist, haze or fog by distance.', tune: 'atmosphere' },
  lens: { title: 'Cinematic lens', about: 'Real depth of field.', tune: 'lens' },
  magic: { title: 'Weather, light and dust', about: 'Rain, snow or petals that fall behind and in front of people, light around them, people who turn to dust or teleport, or time that stands still round somebody who goes on moving.' },
  halation: { title: 'Film halation', about: 'The warm glow film gives bright highlights.', tune: 'halation' },
  shake: { title: 'Handheld shake', about: 'A believable human camera wobble.', tune: 'shake' },
  weave: { title: 'Gate weave', about: 'A slow, small film-gate drift.', tune: 'weave' },
  breathing: { title: 'Lens breathing', about: 'A slight zoom that breathes slowly.', tune: 'breathing' },
  slowmo: { title: 'Smooth slow motion', about: 'New frames made between the clip’s own.' },
  blur: { title: 'Motion blur', about: 'The smear of a film camera on what moves.', tune: 'blur' },
};
const MOVING: LookKind[] = ['magic', 'slowmo', 'blur', 'shake', 'weave', 'breathing'];

/** A look of `kind` with its first preset, to switch it on. */
function startLook(kind: LookKind, hero: Clip | undefined): Look | null {
  switch (kind) {
    case 'match': return hero ? { kind, reference: { media: hero.media_id, start: hero.in, end: hero.out } } : null;
    case 'new_sky': return { kind, sky: 'sunset' };
    case 'night': return { kind, mood: 'moonlit' };
    case 'rays': return { kind, preset: 'soft' };
    case 'atmosphere': return { kind, preset: 'mist', strength: 'medium' };
    case 'lens': return { kind, preset: 'portrait', strength: 'medium' };
    case 'magic': return { kind, ...NO_MAGIC, weather: 'snow' };
    case 'halation': return { kind, preset: 'classic' };
    case 'shake': return { kind, preset: 'docu' };
    case 'weave': return { kind, preset: 'classic' };
    case 'breathing': return { kind, preset: 'classic' };
    case 'slowmo': return { kind, factor: 2 };
    case 'blur': return { kind, preset: 'natural' };
  }
}

/** The preset choices a look's card shows, and how a choice changes the look. */
function choices(look: Look): { label: string; options: Option[]; value: string | number; set: (value: string | number) => Look }[] {
  const strengths = (ids: string[]) => ids.map((id) => ({ id, label: id[0].toUpperCase() + id.slice(1), about: '' }));
  switch (look.kind) {
    case 'new_sky': return [{ label: 'Sky', options: SKY_CHOICES, value: look.sky, set: (value) => ({ ...look, sky: value as typeof look.sky }) }];
    case 'night': return [{ label: 'Mood', options: NIGHT_MOODS, value: look.mood, set: (value) => ({ ...look, mood: value as typeof look.mood }) }];
    case 'rays': return [{ label: 'Light', options: RAYS_PRESETS, value: look.preset, set: (value) => ({ ...look, preset: value as typeof look.preset }) }];
    case 'atmosphere': return [{ label: 'Air', options: ATMOSPHERE_PRESETS, value: look.preset, set: (value) => ({ ...look, preset: value as typeof look.preset }) },
      { label: 'How thick', options: strengths(['light', 'medium', 'heavy']), value: look.strength, set: (value) => ({ ...look, strength: value as typeof look.strength }) }];
    case 'lens': return [{ label: 'Lens', options: LENS_PRESETS, value: look.preset, set: (value) => ({ ...look, preset: value as typeof look.preset }) },
      { label: 'Blur', options: strengths(['soft', 'medium', 'strong']), value: look.strength, set: (value) => ({ ...look, strength: value as typeof look.strength }) }];
    case 'magic': {
      const { light, hue } = lightRound(look), plain = <T extends { id: string; label: string }>(list: readonly T[]) => list.map(({ id, label }) => ({ id, label, about: '' }));
      return [{ label: 'Weather', options: plain(LIVING_WEATHER), value: look.weather, set: (value) => ({ ...look, weather: value as typeof look.weather }) },
        ...(look.weather !== 'none' ? [{ label: 'How much', options: MUCH, value: howMuch(look), set: (value: string | number) => ({ ...look, amount: AMOUNTS[value as HowMuch] }) }] : []),
        { label: 'Light around them', options: [{ id: 'none', label: 'No light', about: '' }, ...plain(LIGHTS.filter((each) => each.id !== 'none'))], value: light, set: (value) => ({ ...look, ...withLightRound(look, value as LightId, hue) }) },
        ...(light !== 'none' ? [{ label: 'Its colour', options: plain(LIGHT_HUES), value: hue, set: (value: string | number) => ({ ...look, ...withLightRound(look, light, value as typeof hue) }) }] : []),
        { label: 'People', options: DUSTS, value: look.to_dust, set: (value) => { const to_dust = value as typeof look.to_dust, { people, how } = goingOf({ ...look, to_dust }); return { kind: 'magic', ...withGoing(look, people, how) }; } }];
    }
    case 'halation': return [{ label: 'Glow', options: [...HALATION_PRESETS], value: look.preset, set: (value) => ({ ...look, preset: value as typeof look.preset }) }];
    case 'shake': return [{ label: 'Camera', options: [...SHAKE_PRESETS], value: look.preset, set: (value) => ({ ...look, preset: value as typeof look.preset }) }];
    case 'weave': return [{ label: 'Weave', options: [...WEAVE_PRESETS], value: look.preset, set: (value) => ({ ...look, preset: value as typeof look.preset }) }];
    case 'breathing': return [{ label: 'Breathing', options: [...BREATHING_PRESETS], value: look.preset, set: (value) => ({ ...look, preset: value as typeof look.preset }) }];
    case 'slowmo': return [{ label: 'Speed', options: SLOW_FACTORS, value: look.factor, set: (value) => ({ ...look, factor: value as typeof look.factor }) }];
    case 'blur': return [{ label: 'Shutter', options: BLUR_PRESETS, value: look.preset, set: (value) => ({ ...look, preset: value as typeof look.preset }) }];
    default: return [];
  }
}

/** The preset key the Fine-tune sliders start from. */
function tunePreset(look: Look): string {
  switch (look.kind) {
    case 'lens': case 'atmosphere': return `${look.preset}/${look.strength}`;
    case 'new_sky': return look.sky;
    case 'night': return look.mood;
    case 'rays': case 'blur': case 'halation': case 'shake': case 'weave': case 'breathing': return look.preset;
    case 'match': return 'default';
    default: return '';
  }
}

const MUCH: Option[] = [{ id: 'little', label: 'A little', about: '' }, { id: 'some', label: 'Some', about: '' }, { id: 'lots', label: 'A lot', about: '' }];
const DUSTS: Option[] = [{ id: 'none', label: 'Stay', about: '' }, { id: 'away', label: 'Blow away', about: 'They turn to dust near the end of the clip, and the empty scene stays' }, { id: 'away-gold', label: 'Blow away in gold', about: '' },
  { id: 'form', label: 'Appear', about: 'They gather out of the dust at the start' }, { id: 'form-gold', label: 'Appear out of gold', about: '' },
  { id: 'away-ring', label: 'Teleport away', about: 'A ring of sparks passes over them near the end, and they are gone. The next scene shows through it' }, { id: 'form-ring', label: 'Teleport in', about: 'A ring of sparks opens at the start and leaves them here. The scene before shows through it' }];

const same = (a: Look[], b: Look[]) => JSON.stringify(a) === JSON.stringify(b);

export function CinematicPanel({ clip }: { clip: Clip }) {
  const store = useContext(EditorContext)!;
  const live = useRef(store);
  live.current = store;
  const applied = useMemo(() => looksOf(clip), [clip]);
  const [draft, setDraft] = useState<Look[]>(applied);
  useEffect(() => { setDraft(applied); }, [applied]);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ before: string; after: string; not_shown: string[] } | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [original, setOriginal] = useState(false);
  const part = originalPart(clip);
  const blocked = cannotLook(clip, 'atmosphere');
  const others = mainLayer(store.timeline!).items.filter((item) => item.id !== clip.id && item.freeze == null && !item.freeze3d);
  const local = Math.min(Math.max(0, store.now - clip.start), clipLength(clip));
  // The playhead within the original part (slow motion stretches the clip).
  const at = clip.slowmo ? local / clip.slowmo.factor : local;

  // The still preview follows the draft and the playhead, a moment after they settle.
  useEffect(() => {
    if (blocked) return;
    let live = true;
    const timer = setTimeout(() => {
      setPreviewing(true);
      void (async () => {
        try {
          const started = await requestJson<{ job_id: string }>('/api/look-preview', { method: 'POST', body: JSON.stringify({ media: part.media, start: part.start, end: part.end, at, looks: draft }) });
          const found = await waitForJob<{ before: string; after: string; not_shown: string[] }>(started.job_id);
          if (live) setPreview(found);
        } catch (problem) { if (live) setError((problem as Error).message); } finally { if (live) setPreviewing(false); }
      })();
    }, 600);
    return () => { live = false; clearTimeout(timer); };
  }, [JSON.stringify(draft), part.media, part.start, part.end, Math.round(at * 4)]);  // eslint-disable-line react-hooks/exhaustive-deps

  // Hold \ to see the original.
  useEffect(() => {
    const down = (event: KeyboardEvent) => { if (event.key === '\\' && !(event.target as HTMLElement)?.closest?.('input, textarea')) { event.preventDefault(); setOriginal(true); } };
    const up = (event: KeyboardEvent) => { if (event.key === '\\') setOriginal(false); };
    // Capture, so it runs before (and in place of) the editor's own hold-to-compare.
    const away = () => setOriginal(false);  // Leaving the window ends it too (the key-up never comes).
    window.addEventListener('keydown', down, true); window.addEventListener('keyup', up); window.addEventListener('blur', away);
    return () => { window.removeEventListener('keydown', down, true); window.removeEventListener('keyup', up); window.removeEventListener('blur', away); };
  }, []);

  const toggle = (kind: LookKind, on: boolean) => {
    if (!on) { setDraft(withoutLook(draft, kind)); return; }
    const look = startLook(kind, others[0]);
    if (look) setDraft(withLook(draft, look));
  };
  // Shake on the beat: the song's beats inside this clip (none: there is no song to follow yet).
  const { song, beats } = useSongBeats(store.timeline!);
  const change = (look: Look) => {
    if (look.kind === 'shake' && look.preset === 'beat') {
      const hits = hitsFor(clip, beats ?? []);
      if (!hits.length) { setError(t(song ? 'No beats of the song fall in this clip.' : 'Add a song first: On the beat follows its beats.')); return; }
      setError(null);
      setDraft(withLook(draft, { ...look, hits }));
      return;
    }
    if (look.kind === 'magic' && isPlain(look)) { setDraft(withoutLook(draft, 'magic')); return; }
    setDraft(withLook(draft, look.kind === 'shake' ? { ...look, hits: undefined } : look));
  };
  const apply = async () => {
    setError(null); setBusy(0);
    try { await restyle(() => live.current, clip.id, draft, setBusy); } catch (problem) { setError((problem as Error).message); } finally { setBusy(null); }
  };
  // Every clip on the main track: these looks, made one clip after another (an Undo takes them all back).
  const applyEvery = async () => {
    const plan = looksForEvery(live.current.timeline!, draft, beats ?? [], part.media);
    if (!plan.length) { setError(t('Every clip already has these looks.')); return; }
    setError(null); setBusy(0);
    try { await restyleEach(() => live.current, plan, setBusy); } catch (problem) { setError((problem as Error).message); } finally { setBusy(null); }
  };
  const dirty = !same(draft, applied);
  const kinds = useShort(LOOK_ORDER.filter((kind) => kind !== 'match' || others.length || draft.some((each) => each.kind === kind)), (kind) => draft.some((each) => each.kind === kind));
  if (blocked) return <p className="ed-tip">{t(blocked)}</p>;
  return <div className="ed-cinematic">
    <div className="ed-cinematic-preview" title={t('Hold to see the original (or hold \\)')}
      onPointerDown={() => setOriginal(true)} onPointerUp={() => setOriginal(false)} onPointerLeave={() => setOriginal(false)}>
      {preview ? <img src={original ? preview.before : preview.after} alt={t(original ? 'The original' : 'Preview of the looks')}/> : <div className="ed-cinematic-empty">{t('Preview at the playhead')}</div>}
      <span className="ed-cinematic-badge">{previewing ? <><LoaderCircle className="spin" size={11}/> {t('Updating…')}</> : original ? t('Original') : <><Eye size={11}/> {t('Hold to compare')}</>}</span>
    </div>
    {preview && preview.not_shown.length > 0 && <p className="ed-tip"><small>{t('Movement looks (handheld shake, slow motion, motion blur) show in the clip once applied, not in this still.')}</small></p>}
    <button className="ed-button wide" onClick={() => openDirector(clip.id)}><Sparkles size={13}/> {t('✨ Make it cinematic (AI)')}</button>
    {/* Film stocks: the camera and film looks in one click; None takes them off. Each stays editable in its card. */}
    <div className="ed-chips" role="group" aria-label={t('Film stock')}>
      <button className={stockOf(draft) === '' ? 'on' : ''} aria-pressed={stockOf(draft) === ''} disabled={busy !== null} title={t('No camera or film looks')} onClick={() => setDraft(withStock(draft, null))}>{t('None')}</button>
      {FILM_STOCKS.map((stock) => { const on = stockOf(draft) === stock.id; return <button key={stock.id} className={on ? 'on' : ''} aria-pressed={on} disabled={busy !== null} title={t(stock.about)}
        onClick={() => setDraft(withStock(draft, stock.id))}>{t(stock.label)}</button>; })}
    </div>
    {kinds.shown.map((kind) => {
      const look = draft.find((each) => each.kind === kind);
      const card = CARDS[kind];
      return <section key={kind} className={`ed-cinematic-card ${look ? 'on' : ''}`}>
        <InfoRow info={t(card.about)}><label className="ed-check"><input type="checkbox" checked={Boolean(look)} disabled={busy !== null} onChange={(event) => toggle(kind, event.target.checked)}/>
          <span>{t(card.title)}</span></label></InfoRow>
        {look && <>
          {look.kind === 'match' && <div className="ed-youtube-pictures ed-clone-takes" role="group" aria-label={t('Match to')}>
            {others.map((item) => { const on = look.reference.media === item.media_id && look.reference.start === item.in; return <button key={item.id} className={on ? 'on' : ''} aria-pressed={on} disabled={busy !== null}
              onClick={() => change({ ...look, reference: { media: item.media_id, start: item.in, end: item.out } })}><img src={photoThumbUrl(item.media_id)} alt=""/></button>; })}
          </div>}
          {choices(look).map((row) => <div key={row.label} className="ed-chips" role="group" aria-label={t(row.label)}>
            {row.options.map((option) => <button key={option.id} className={row.value === option.id ? 'on' : ''} aria-pressed={row.value === option.id} title={option.about ? t(option.about) : undefined}
              disabled={busy !== null} onClick={() => change(row.set(option.id))}>{t(option.label)}</button>)}</div>)}
          {look.kind === 'magic' && canStop(clip) && <MagicTime clip={clip} look={look} disabled={busy !== null} onChange={change}/>}
          {look.kind === 'magic' && <MagicFor clip={clip} look={look} disabled={busy !== null} onChange={change}/>}
          {look.kind === 'magic' && !dirty && <RingAgain clip={clip}/>}
          {card.tune && <TuneSection look={card.tune} preset={tunePreset(look)} tune={('tune' in look && look.tune) || {}} disabled={busy !== null}
            onChange={(tune: Tune) => change({ ...look, ...(Object.keys(tune).length ? { tune } : { tune: undefined }) } as Look)}/>}
          {MOVING.includes(kind) && <p className="ed-tip"><small>{t('Shows in the clip once applied.')}</small></p>}
        </>}
      </section>;
    })}
    {kinds.more}
    {busy !== null && <p className="ed-tip" role="status"><LoaderCircle className="spin" size={13}/> {t('Making the looks…')} {busy ? `${Math.round(busy)}%` : ''}</p>}
    {error && <p className="ed-error" role="alert">{error}</p>}
    <div className="ed-pair">
      <button className="ed-button primary" disabled={!dirty || busy !== null} onClick={() => { void apply(); }}>{t('Apply looks')}</button>
      <button className="ed-button" disabled={!dirty || busy !== null} onClick={() => setDraft(applied)}>{t('Undo changes')}</button>
    </div>
    {others.length > 0 && <button className="ed-button wide" disabled={busy !== null} onClick={() => openMatch(clip.id, true)}>{t('Match the other clips to this one…')}</button>}
    {others.length > 0 && <button className="ed-button wide" disabled={busy !== null} title={t('Every clip on the main track gets these looks (each keeps its own colour match). One Undo takes it back.')}
      onClick={() => { void applyEvery(); }}>{t('Use these looks on every clip')}</button>}
  </div>;
}

/** Time stands still round them, from the moment under the playhead. */
function MagicTime({ clip, look, disabled, onChange }: { clip: Clip; look: Look & { kind: 'magic' }; disabled: boolean; onChange: (look: Look) => void }) {
  const { now } = useContext(EditorContext)!, stands = standsFor(look), line = stopAt(clip, now), over = now >= clip.start && now <= clip.start + clipLength(clip);
  const set = (at: number, id: Stands | null) => onChange({ kind: 'magic', ...withFreeze(look, at, id) });
  return <>
    <div className="ed-chips" role="group" aria-label={t('Time')}>
      <button className={stands ? '' : 'on'} aria-pressed={!stands} disabled={disabled} onClick={() => set(0, null)}>{t('Time runs on')}</button>
      {STANDS.map(({ id, label }) => <button key={id} className={stands === id ? 'on' : ''} aria-pressed={stands === id} disabled={disabled} title={t('They go on moving while everybody and everything else stands still')} onClick={() => set(look.freeze?.[0] ?? line, id)}>{t(`Stands still: ${label.toLowerCase()}`)}</button>)}
    </div>
    {stands && over && Math.abs(line - look.freeze![0]) > 0.15 && <button className="ed-button wide ed-stop-time" disabled={disabled} onClick={() => set(line, stands)}>{t('Stop time at the playhead')}</button>}
  </>;
}

/** Whom the light, the dust and the time are for, when there is a choice. */
function MagicFor({ clip, look, disabled, onChange }: { clip: Clip; look: Look & { kind: 'magic' }; disabled: boolean; onChange: (look: Look) => void }) {
  const people = usePeopleInPart(clip);
  return !people || people.length > 1 ? <WhoPicker clip={clip} people={people} who={look.who ?? null} disabled={disabled} onPick={(who) => onChange({ kind: 'magic', ...withWho(look, who) })}/> : null;
}
