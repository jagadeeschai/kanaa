import { useState } from 'react';
import { ShoppingBag, Mail, Columns2, Utensils, Disc3, MessageSquareQuote, Trophy, Smartphone, ArrowLeft, Music } from 'lucide-react';
import { getPhoto, getSongBeats, requestJson, uploadMedia, uploadVideoAudio, type Project } from '../api/client';
import { BriefError, buildEveryday, looks, seconds, template, templates, type Brief, type TemplateId } from '../timeline/everyday';
import type { Photo } from '../types/photo';
import { LANGUAGE, t } from '../i18n';
import Dialog from './Dialog';
import FileButton from './FileButton';
import KanaaSelect from './KanaaSelect';
import './everyday.css';

const symbols: Record<TemplateId, typeof ShoppingBag> = {
  shop: ShoppingBag, invitation: Mail, 'before-after': Columns2, menu: Utensils, song: Disc3, review: MessageSquareQuote, match: Trophy,
};
// Saved per template id, so "Make another like this" survives the list being reordered.
const storage = 'kanaa.everyday.v2.';
function previous(id: TemplateId): Brief | null {
  try {
    const saved = JSON.parse(localStorage.getItem(storage + id) || 'null') as Brief | null;
    return saved && saved.template === id ? saved : null;
  } catch { return null; }
}
function fresh(id: TemplateId): Brief {
  return { template: id, fields: template(id).fields.map(() => ''), media: [], look: 'Warm paper', tamil: LANGUAGE === 'ta', cue: 5, split: 0.5, x: 0.72, y: 0.46 };
}

/** One Studio tile, "Quick videos", that opens the seven everyday templates. */
export default function Everyday({ media, created }: { media: Photo[]; created: (p: Project) => void }) {
  const [choosing, setChoosing] = useState(false);
  const [draft, setDraft] = useState<Brief | null>(null);
  return <>
    <button className="action-tile" onClick={() => setChoosing(true)}><span className="tile-icon everyday"><Smartphone size={20}/></span><span><strong>{t('Quick videos')}</strong><small>{t('Offers, invitations, menus and more')}</small></span></button>
    {choosing && !draft && <Dialog wide title={t('Quick videos')} onClose={() => setChoosing(false)}>
      <p className="everyday-intro">{t('A 15-second vertical video from a few words and pictures. It opens as a normal project you can change.')}</p>
      <div className="everyday-grid">{templates.map(spec => {
        const Icon = symbols[spec.id];
        return <button key={spec.id} onClick={() => setDraft(fresh(spec.id))}><Icon size={21}/><strong>{t(spec.name)}</strong>{LANGUAGE !== 'ta' && <span lang="ta">{spec.tamil}</span>}</button>;
      })}</div>
    </Dialog>}
    {draft && <Builder initial={draft} media={media} back={() => setDraft(null)} close={() => { setDraft(null); setChoosing(false); }}
      created={p => { setDraft(null); setChoosing(false); created(p); }}/>}
  </>;
}

function Builder({ initial, media, back, close, created }: { initial: Brief; media: Photo[]; back: () => void; close: () => void; created: (p: Project) => void }) {
  const [b, set] = useState(initial);
  const [photos, setPhotos] = useState(media);
  const [busy, setBusy] = useState(false);
  const [message, report] = useState('');
  const spec = template(b.template);
  const saved = previous(b.template);
  const length = seconds(b.template);
  const update = (patch: Partial<Brief>) => set(current => ({ ...current, ...patch }));
  async function run(task: () => Promise<void>) {
    if (busy) return;
    setBusy(true); report('');
    try { await task(); } catch (e) { report(e instanceof BriefError ? t(e.label, e.values) : (e as Error).message); } finally { setBusy(false); }
  }
  function select(i: number, id: number) {
    if (i < 0) update({ logo: id || undefined });
    else { const ids = [...b.media]; ids[i] = id; update({ media: ids }); }
  }
  function picker(label: string, i: number) {
    const id = i < 0 ? b.logo : b.media[i];
    return <div key={label} className="everyday-source"><label><span>{t(label)}</span>
      <KanaaSelect searchable aria-label={t(label)} value={String(id || '')} onChange={e => select(i, Number(e.target.value))}>
        <option value="">{t(i < 0 ? 'No logo' : 'Choose media')}</option>
        {id && !photos.some(p => p.id === id) && <option value={id}>{t('Saved media #{id}', { id })}</option>}
        {photos.filter(p => p.media_type === 'image' || (i >= 0 && p.media_type === 'video')).map(p => <option key={p.id} value={p.id}>{p.filename}</option>)}
      </KanaaSelect></label>
      <FileButton label={t('Import')} accept={i < 0 ? 'image/*' : 'image/*,video/*'} onFile={file => { void run(async () => { const photo = await uploadMedia(file); setPhotos(old => [photo, ...old.filter(p => p.id !== photo.id)]); select(i, photo.id); }); }}/></div>;
  }
  async function create() {
    const ids = [...new Set([...b.media, b.logo].filter((id): id is number => !!id))];
    const assets = await Promise.all(ids.map(getPhoto));
    const recipe = buildEveryday(b, id => {
      const asset = assets.find(p => p.id === id);
      if (!asset || (asset.media_type !== 'video' && asset.media_type !== 'image')) throw new BriefError('Choose an available photo or video.');
      return { media_id: id, media_type: asset.media_type, duration: asset.duration, width: asset.width, height: asset.height };
    });
    const project = await requestJson<Project>('/api/projects', { method: 'POST', body: JSON.stringify({ kind: 'edit', name: (b.tamil ? spec.tamil : spec.name) + ' · ' + b.fields[0], media_ids: ids, template_timeline: recipe }) });
    try { localStorage.setItem(storage + b.template, JSON.stringify(b)); } catch { /* The project was saved. */ }
    created(project);
  }
  const sliders = [['split', 'Divider position'], ['x', 'Circle across'], ['y', 'Circle down']] as const;
  return <Dialog wide title={t(spec.name)} onClose={() => { if (!busy) close(); }}>
    <fieldset disabled={busy} className="everyday-form">
      <div className="everyday-top">
        <button className="secondary small" onClick={back}><ArrowLeft size={15}/><span>{t('All quick videos')}</span></button>
        {saved && <button className="secondary small" onClick={() => set(saved)}>{t('Make another like this')}</button>}
      </div>
      <div className="everyday-looks">{Object.entries(looks).map(([look, [background, color]]) =>
        <button key={look} aria-pressed={b.look === look} style={{ background, color }} onClick={() => update({ look: look as Brief['look'] })}>{t(look)}</button>)}</div>
      <label><span>{t('Words in the video')}</span><KanaaSelect value={b.tamil ? 'ta' : 'en'} onChange={e => update({ tamil: e.target.value === 'ta' })}><option value="en">English</option><option value="ta">தமிழ்</option></KanaaSelect></label>
      <div className="everyday-fields">{spec.fields.map((label, i) => <label key={label}><span>{t(label)}</span><input lang={b.tamil ? 'ta' : 'en'} required value={b.fields[i]} maxLength={label === 'Quote' ? 90 : 48}
        onChange={e => update({ fields: b.fields.map((v, j) => j === i ? e.target.value : v) })}/></label>)}</div>
      {spec.slots.map(picker)}{picker('Logo (optional)', -1)}
      {b.template === 'before-after' && sliders.map(([key, label]) => <label key={key}><span>{t(label)}</span> <output>{Math.round(b[key] * 100)}%</output>
        <input type="range" min=".15" max=".85" step=".01" value={b[key]} onChange={e => update({ [key]: Number(e.target.value) })}/></label>)}
      {b.template === 'review' && <label><span>{t('Show the result at {seconds} s', { seconds: b.cue })}</span><input type="range" min="2" max="8" step=".1" value={b.cue} onChange={e => update({ cue: Number(e.target.value) })}/></label>}
      <FileButton label={b.audio?.name ?? t(b.template === 'song' ? 'Song' : 'Music (optional)')} about={t(b.audio ? 'Choose another' : 'Choose a file, or drop it here.')} chosen={Boolean(b.audio)} icon={<Music size={18}/>} accept="audio/*" onFile={file => {
        void run(async () => {
          const asset = await uploadVideoAudio(file);
          const beats = b.template === 'song' ? await getSongBeats(asset.asset_id).then(r => r.beats).catch(() => []) : [];
          update({ audio: { asset_id: asset.asset_id, duration: asset.duration, name: file.name, beats: beats.filter(t => t >= 5 && t <= 7) } });
        });
      }}/>
      {b.audio && <button className="secondary small" onClick={() => update({ audio: undefined })}>{t('Remove {name}', { name: b.audio.name })}</button>}
      {b.template === 'song' && b.audio && <small>{b.audio.beats.length ? t('The lyric line comes in on the beat at {seconds} s.', { seconds: b.audio.beats[0].toFixed(2) }) : t('No beat found near 5 s, so the lyric line comes in at 5 s.')}</small>}
      {b.audio && b.audio.duration < length && <small>{t('The music ends at {seconds} s.', { seconds: b.audio.duration.toFixed(1) })}</small>}
      <small>{t('Vertical · {seconds} s · Opens as a new project you can change.', { seconds: length })}{b.audio ? ' ' + t('The pictures’ own sound is muted.') : ''}</small>
      {message && <p role="alert">{message}</p>}
      <button className="primary" disabled={busy || (b.template === 'song' && !b.audio)} onClick={() => void run(create)}>{busy ? t('Preparing…') : t('Create and review')}</button>
    </fieldset>
  </Dialog>;
}
