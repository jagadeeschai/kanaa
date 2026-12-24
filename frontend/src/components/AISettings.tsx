/**
 * AI settings: the services Kanaa may use, each its own page with what is connected at a glance. Pictures and Ask AI
 * share one address and key (ai_settings_service.py), video has its own (ai_video.py), and the voice is Google's
 * (voice_service.py). A saved key is never shown again and never leaves the backend. The host lives in App; anything
 * opens it with openAISettings(page) and hears of a change through useAISettingsSaved.
 */
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { AlertCircle, Check, CheckCircle2, ChevronDown, Clapperboard, Eye, EyeOff, ImagePlus, KeyRound, LoaderCircle, Mic, ShieldCheck } from 'lucide-react';
import { checkAISettings, getAISettings, getVideoAISettings, saveAISettings, saveVideoAISettings, type AISettings as PictureSettings, type VideoAISettings } from '../api/client';
import { voiceRequest } from '../api/voice';
import { t } from '../i18n';
import Dialog from './Dialog';
import FileButton from './FileButton';
import './ai-settings.css';

export type AIPage = 'pictures' | 'video' | 'voice';
type State = { tone: 'on' | 'off' | 'bad'; text: string };
type Said = { tone: 'good' | 'bad' | 'busy'; text: string };
type Source = 'environment' | 'local' | null;

const OPEN = 'kanaa:ai-settings', SAVED = 'kanaa:ai-settings-saved';
export function openAISettings(page: AIPage = 'pictures') { window.dispatchEvent(new CustomEvent(OPEN, { detail: page })); }
/** Calls back with the picture and Ask AI settings each time they are saved. */
export function useAISettingsSaved(onSaved: (settings: PictureSettings) => void) {
  const latest = useRef(onSaved); latest.current = onSaved;
  useEffect(() => { const heard = (event: Event) => latest.current((event as CustomEvent<PictureSettings>).detail); window.addEventListener(SAVED, heard); return () => window.removeEventListener(SAVED, heard); }, []);
}

const OPENAI = 'https://api.openai.com/v1', OLLAMA = 'http://localhost:11434/v1';
const VIDEO = {
  atlas: { base_url: 'https://api.atlascloud.ai/api/v1', model: 'alibaba/wan-2.6/image-to-video-flash', text_model: 'alibaba/wan-2.6/text-to-video' },
  openai: { base_url: OPENAI, model: 'sora-2', text_model: 'sora-2' },
};
const PAGES: { id: AIPage; name: string; about: string; icon: ReactNode }[] = [
  { id: 'pictures', name: 'Pictures and Ask AI', about: 'Makes and changes pictures, and answers what you ask in words.', icon: <ImagePlus size={18}/> },
  { id: 'video', name: 'Video', about: 'Brings a picture to life, or makes a few seconds of video from a description.', icon: <Clapperboard size={18}/> },
  { id: 'voice', name: 'Voice', about: 'Reads your script aloud with Google’s voices.', icon: <Mic size={18}/> },
];
/** Models that answer in words, by name: not the ones for pictures, sound or searching. */
const ANSWERS = /^(?!.*(image|dall|flux|embed|audio|speech|tts|whisper|transcribe|realtime|moderation|sora))/i;
const hostOf = (address: string) => { try { return new URL(address).hostname; } catch { return ''; } };
const isLocal = (address: string) => ['localhost', '127.0.0.1', '[::1]'].includes(hostOf(address));
const wordsOf = (problem: unknown) => t((problem as Error).message);

function Choices<T extends string>({ label, options, value, onChange }: { label: string; options: readonly (readonly [T, string, string?])[]; value: T; onChange: (next: T) => void }) {
  const name = useId();
  return <fieldset className="ai-choices"><legend>{t(label)}</legend><div>{options.map(([id, title, about]) => <label key={id} className={value === id ? 'on' : ''}>
    <input type="radio" name={name} checked={value === id} onChange={() => onChange(id)}/><b>{t(title)}</b>{about && <small>{t(about)}</small>}</label>)}</div></fieldset>;
}

function Field({ label, about, children }: { label: string; about?: string; children: ReactNode }) {
  return <div className="ai-field"><div><b>{t(label)}</b>{about && <small>{t(about)}</small>}</div>{children}</div>;
}

/** A key that is saved shows only that it is; one that isn't, a place to paste it. */
function KeyField({ name, source, fresh, value, busy, link, onChange, onRemove }: {
  name: string; source: Source; /** The service was changed: the saved key belongs to another one. */ fresh: boolean; value: string; busy: boolean; link?: string; onChange: (next: string) => void; onRemove: () => void;
}) {
  const [replacing, setReplacing] = useState(false), [removing, setRemoving] = useState(false), [shown, setShown] = useState(false);
  useEffect(() => { setReplacing(false); setRemoving(false); }, [source]);
  if (source === 'environment') return <div className="ai-key saved"><KeyRound size={16}/><span><b>{t('Set outside Kanaa')}</b><small>{t('This key comes from your Mac’s own settings, so it can’t be changed here.')}</small></span></div>;
  if (source && !fresh && !replacing) return <div className="ai-key saved"><KeyRound size={16}/><span><b>{t(removing ? 'Remove this key from Kanaa?' : 'Key saved')}</b><small>{t(removing ? 'You would need to paste it again to use this service.' : 'Stored only on this Mac.')}</small></span>
    {removing ? <><button type="button" className="ai-quiet" onClick={() => setRemoving(false)}>{t('Keep')}</button><button type="button" className="ai-quiet danger" disabled={busy} onClick={onRemove}>{t('Remove')}</button></>
      : <><button type="button" className="ai-quiet" onClick={() => setReplacing(true)}>{t('Replace')}</button><button type="button" className="ai-quiet" onClick={() => setRemoving(true)}>{t('Remove')}</button></>}</div>;
  return <><div className="ai-key"><input aria-label={t(name)} type={shown ? 'text' : 'password'} autoComplete="new-password" spellCheck={false} autoFocus={replacing} value={value} placeholder={t('Paste your key')} onChange={(event) => onChange(event.target.value)}/>
    <button type="button" className="ai-eye" aria-label={t(shown ? 'Hide the key' : 'Show the key')} onClick={() => setShown(!shown)}>{shown ? <EyeOff size={16}/> : <Eye size={16}/>}</button></div>
    <small className="ai-under">{source && fresh ? t('Your saved key belongs to the other service, so this one needs its own.') : t('It stays on this Mac.')}{link && <> <a href={link} target="_blank" rel="noreferrer">{t('Get a key')}</a></>}
      {replacing && !fresh && <> <button type="button" onClick={() => { onChange(''); setReplacing(false); }}>{t('Keep the saved one')}</button></>}</small></>;
}

/** A model's name: typed, or picked from what the service says it has. */
function ModelField({ label, value, placeholder, models, first, onChange }: { label: string; value: string; placeholder?: string; models: string[]; /** Names to put first. */ first?: RegExp; onChange: (next: string) => void }) {
  const [open, setOpen] = useState(false), [typed, setTyped] = useState(false), [at, setAt] = useState(0);
  const root = useRef<HTMLDivElement>(null), id = useId();
  const query = typed ? value.trim().toLowerCase() : '';
  const found = models.filter((each) => each.toLowerCase().includes(query)).sort((a, b) => Number(first?.test(b) ?? 0) - Number(first?.test(a) ?? 0));
  const showing = open && found.length > 0;
  useEffect(() => { const away = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); }; window.addEventListener('pointerdown', away); return () => window.removeEventListener('pointerdown', away); }, []);
  useEffect(() => { if (showing) document.getElementById(id)?.scrollIntoView({ block: 'nearest' }); }, [showing, id]);
  useEffect(() => { if (showing) document.getElementById(`${id}-${at}`)?.scrollIntoView({ block: 'nearest' }); }, [at, showing, id]);
  const show = (all: boolean) => { setTyped(!all); setAt(Math.max(0, all ? found.indexOf(value) : 0)); setOpen(true); };
  const pick = (name: string) => { onChange(name); setOpen(false); setTyped(false); };
  const unknown = models.length > 0 && value.trim() !== '' && !models.includes(value.trim());
  return <div className="ai-model" ref={root} onBlur={(event) => { if (!root.current?.contains(event.relatedTarget as Node)) setOpen(false); }}>
    <div className="ai-key"><input aria-label={t(label)} role="combobox" aria-expanded={showing} aria-controls={id} aria-activedescendant={showing ? `${id}-${at}` : undefined} aria-autocomplete="list" spellCheck={false} value={value} placeholder={placeholder && t(placeholder)}
      onChange={(event) => { onChange(event.target.value); show(false); }}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && showing) { event.stopPropagation(); event.nativeEvent.stopImmediatePropagation(); setOpen(false); }
        else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); if (!showing) show(true); else setAt((at + (event.key === 'ArrowDown' ? 1 : -1) + found.length) % found.length); }
        else if (event.key === 'Enter' && showing && found[at]) { event.preventDefault(); pick(found[at]); }
      }}/>
      {models.length > 0 && <button type="button" className="ai-eye" tabIndex={-1} aria-label={t('Show the models')} onClick={() => (open ? setOpen(false) : show(true))}><ChevronDown size={16}/></button>}</div>
    {showing && <ul id={id} role="listbox" aria-label={t(label)} data-keep-language>{found.map((name, index) => <li key={name} id={`${id}-${index}`} role="option" aria-selected={name === value} className={index === at ? 'at' : ''} onPointerMove={() => setAt(index)} onPointerDown={(event) => { event.preventDefault(); pick(name); }}>{name}{name === value && <Check size={14}/>}</li>)}</ul>}
    {unknown && !showing && <small className="ai-under warn">{t('This service does not list that name. Check the spelling.')}</small>}
  </div>;
}

function Leaves({ children }: { children: ReactNode }) {
  return <details className="ai-leaves"><summary><ShieldCheck size={16}/>{t('What is sent, and what stays on this Mac')}<ChevronDown size={15}/></summary><p>{children}</p></details>;
}

/** The bar at the foot of a page: what just happened, and the one thing to do. */
function Foot({ said, children }: { said: Said | null; children?: ReactNode }) {
  if (!said && !children) return null;
  return <footer className="ai-foot"><p role={said?.tone === 'bad' ? 'alert' : 'status'} className={said?.tone}>{said && <>{said.tone === 'busy' ? <LoaderCircle className="spin" size={16}/> : said.tone === 'good' ? <CheckCircle2 size={16}/> : <AlertCircle size={16}/>}<span>{said.text}</span></>}</p>{children}</footer>;
}

type PageProps = { onState: (state: State) => void };
const SAVED_KEY: State = { tone: 'on', text: 'Key saved' }, NO_KEY: State = { tone: 'off', text: 'Not set up' }, HERE: State = { tone: 'on', text: 'On this Mac' }, CONNECTED: State = { tone: 'on', text: 'Connected' }, PROBLEM: State = { tone: 'bad', text: 'Needs attention' };

function PicturesPage({ onState }: PageProps) {
  const [saved, setSaved] = useState<PictureSettings | null>(null);
  const [service, setService] = useState<'openai' | 'other' | 'local'>('openai');
  const [form, setForm] = useState({ base_url: OPENAI, model: '', text_model: '', vision_model: '' });
  const [key, setKey] = useState(''), [models, setModels] = useState<string[]>([]), [said, setSaid] = useState<Said | null>(null);
  const busy = said?.tone === 'busy';
  const take = (now: PictureSettings) => {
    setSaved(now); setKey(''); setForm({ base_url: now.base_url, model: now.model, text_model: now.text_model ?? '', vision_model: now.vision_model ?? '' });
    setService(now.local ? 'local' : hostOf(now.base_url) === hostOf(OPENAI) ? 'openai' : 'other');
    onState(now.local ? HERE : now.configured ? SAVED_KEY : NO_KEY);
  };
  useEffect(() => { let on = true; getAISettings().then((now) => { if (on) take(now); }).catch((problem) => { if (on) { setSaid({ tone: 'bad', text: wordsOf(problem) }); onState(PROBLEM); } }); return () => { on = false; }; }, []);
  const change = (next: Partial<typeof form>) => { setForm((now) => ({ ...now, ...next })); setSaid(null); };
  const choose = (next: typeof service) => {
    setService(next); setModels([]);
    const kept = saved && (next === 'local' ? saved.local : next === 'openai' ? hostOf(saved.base_url) === hostOf(OPENAI) : !saved.local && hostOf(saved.base_url) !== hostOf(OPENAI)) ? saved.base_url : null;
    change({ base_url: kept ?? (next === 'openai' ? OPENAI : next === 'local' ? OLLAMA : '') });
  };
  const local = isLocal(form.base_url), fresh = Boolean(saved && hostOf(form.base_url) !== hostOf(saved.base_url));
  const dirty = Boolean(saved && (key.trim() || form.base_url !== saved.base_url || form.model !== saved.model || form.text_model !== (saved.text_model ?? '') || form.vision_model !== (saved.vision_model ?? '')));
  // A key saved for one service is never handed to another.
  const needsKey = !local && !key.trim() && saved?.key_source !== 'environment' && (fresh || !saved?.configured);
  const check = async (before: string) => {
    setSaid({ tone: 'busy', text: t('Checking the connection…') });
    try { const found = await checkAISettings(); setModels(found.models); onState(CONNECTED); setSaid({ tone: 'good', text: t(found.listed ? before || 'Connected. Pick a model from its list.' : 'Connected. This service does not list its models, so type their names.') }); }
    catch (problem) { onState(PROBLEM); setSaid({ tone: 'bad', text: wordsOf(problem) }); }
  };
  const save = async () => {
    setSaid({ tone: 'busy', text: t('Saving…') });
    try { const now = await saveAISettings({ api_key: key.trim() || undefined, ...form }); take(now); window.dispatchEvent(new CustomEvent(SAVED, { detail: now })); }
    catch (problem) { setSaid({ tone: 'bad', text: wordsOf(problem) }); return; }
    await check('Saved and connected.');
  };
  const remove = async () => {
    if (!saved) return;
    try { const now = await saveAISettings({ base_url: saved.base_url, model: saved.model, text_model: saved.text_model, vision_model: saved.vision_model, clear_key: true }); take(now); setModels([]); window.dispatchEvent(new CustomEvent(SAVED, { detail: now })); setSaid({ tone: 'good', text: t('Key removed.') }); }
    catch (problem) { setSaid({ tone: 'bad', text: wordsOf(problem) }); }
  };
  return <><div className="ai-body"><fieldset className="ai-all" disabled={!saved || busy}>
    <section><Choices label="Service" options={[['openai', 'OpenAI', 'GPT Image and GPT'], ['other', 'Another service', 'OpenAI-style API'], ['local', 'On this Mac', 'Ollama or LM Studio']]} value={service} onChange={choose}/>
      {service !== 'openai' && <Field label="Address"><div className="ai-key"><input aria-label={t('Address')} spellCheck={false} value={form.base_url} placeholder="https://…/v1" onChange={(event) => change({ base_url: event.target.value })}/></div></Field>}
      {service !== 'local' && <Field label="Key"><div><KeyField name="Picture and Ask AI key" source={saved?.key_source ?? null} fresh={fresh} value={key} busy={busy} link={service === 'openai' ? 'https://platform.openai.com/api-keys' : undefined} onChange={(next) => { setKey(next); setSaid(null); }} onRemove={() => { void remove(); }}/></div></Field>}
    </section>
    <section><h4>{t('Which model does what')}</h4>
      <Field label="Pictures" about="Lyric scenes, picture edits"><ModelField label="Picture model" value={form.model} placeholder="Needed" models={models} first={/image|flux|dall/i} onChange={(model) => change({ model })}/></Field>
      {local && !saved?.configured && <small className="ai-under ai-indent">{t('Pictures need a service with a key. A service on this Mac answers Ask AI.')}</small>}
      <Field label="Ask AI" about="Edits, captions, post words"><ModelField label="Ask AI model" value={form.text_model} placeholder="Off" models={models} first={ANSWERS} onChange={(text_model) => change({ text_model })}/></Field>
      <Field label="Make it cinematic" about="Chooses a clip’s style"><ModelField label="Make it cinematic model" value={form.vision_model} placeholder={form.text_model ? 'Same as Ask AI' : 'Off'} models={models} first={ANSWERS} onChange={(vision_model) => change({ vision_model })}/></Field>
    </section></fieldset>
    <Leaves>{t('Pictures: the scene descriptions, and a picture when you change one or use it as a guide. Ask AI: your request, file names, titles and captions, and the lyrics when AI plans a song’s scenes. Make it cinematic: three small pictures of the clip. A service on the internet charges your account for each; one on this Mac is free and nothing leaves it.')}</Leaves></div>
    <Foot said={said}>{dirty || !(saved?.configured || saved?.local) ? <button type="button" className="primary" disabled={!saved || busy || needsKey || !form.model.trim() || !form.base_url.trim()} onClick={() => { void save(); }}>{t('Save')}</button>
      : <button type="button" className="secondary" disabled={busy} onClick={() => { void check(''); }}>{t('Check connection')}</button>}</Foot></>;
}

function VideoPage({ onState }: PageProps) {
  const [saved, setSaved] = useState<VideoAISettings | null>(null);
  const [form, setForm] = useState({ provider: 'atlas' as 'atlas' | 'openai', ...VIDEO.atlas, resolution: '720p' as VideoAISettings['resolution'] });
  const [key, setKey] = useState(''), [said, setSaid] = useState<Said | null>(null);
  const busy = said?.tone === 'busy';
  const formOf = (now: VideoAISettings) => ({ provider: now.provider, base_url: now.base_url, model: now.model, text_model: now.text_model, resolution: now.resolution });
  const take = (now: VideoAISettings) => { setSaved(now); setKey(''); setForm(formOf(now)); onState(now.configured ? SAVED_KEY : NO_KEY); };
  useEffect(() => { let on = true; getVideoAISettings().then((now) => { if (on) take(now); }).catch((problem) => { if (on) { setSaid({ tone: 'bad', text: wordsOf(problem) }); onState(PROBLEM); } }); return () => { on = false; }; }, []);
  const change = (next: Partial<typeof form>) => { setForm((now) => ({ ...now, ...next })); setSaid(null); };
  const choose = (provider: 'atlas' | 'openai') => change(saved?.provider === provider ? { ...formOf(saved), resolution: form.resolution } : { provider, ...VIDEO[provider] });
  const fresh = Boolean(saved && hostOf(form.base_url) !== hostOf(saved.base_url));
  const needsKey = !key.trim() && saved?.key_source !== 'environment' && !isLocal(form.base_url) && (fresh || !saved?.configured);
  const dirty = Boolean(saved && (key.trim() || JSON.stringify(form) !== JSON.stringify(formOf(saved))));
  const save = async (clear = false) => {
    if (!saved) return;
    setSaid({ tone: 'busy', text: t('Saving…') });
    try { take(await saveVideoAISettings(clear ? { ...formOf(saved), clear_key: true } : { ...form, api_key: key.trim() || undefined })); setSaid({ tone: 'good', text: t(clear ? 'Key removed.' : 'Saved.') }); }
    catch (problem) { setSaid({ tone: 'bad', text: wordsOf(problem) }); }
  };
  const priced = form.model === VIDEO.atlas.model && form.text_model === VIDEO.atlas.text_model;
  return <><div className="ai-body"><fieldset className="ai-all" disabled={!saved || busy}>
    <section><Choices label="Service" options={[['atlas', 'Atlas Cloud', 'Wan, Kling, Seedance and more'], ['openai', 'OpenAI', 'Sora']]} value={form.provider} onChange={choose}/>
      <Field label="Key"><div><KeyField name="Video key" source={saved?.key_source ?? null} fresh={fresh} value={key} busy={busy} onChange={(next) => { setKey(next); setSaid(null); }} onRemove={() => { void save(true); }}/></div></Field></section>
    <section><Choices label="Quality" options={[['480p', '480p', 'Drafts, cheapest'], ['720p', '720p', 'Recommended'], ['1080p', '1080p', 'Sharpest, costs more']]} value={form.resolution} onChange={(resolution) => change({ resolution })}/>
      {priced && <p className="ai-price">{t('Five seconds costs about 10 cents from a picture, or 35 cents from a description.')}</p>}</section>
    <details className="ai-more"><summary>{t('Models and address')}<ChevronDown size={15}/></summary><div>
      <Field label="From a picture" about="Bring to life"><ModelField label="Picture to video model" value={form.model} models={[]} onChange={(model) => change({ model })}/></Field>
      <Field label="From a description" about="Create video"><ModelField label="Description to video model" value={form.text_model} models={[]} onChange={(text_model) => change({ text_model })}/></Field>
      <Field label="Address"><div className="ai-key"><input aria-label={t('Video address')} spellCheck={false} value={form.base_url} onChange={(event) => change({ base_url: event.target.value })}/></div></Field></div></details></fieldset>
    <Leaves>{t('The picture you choose and your words go to this service, and it charges your account for each video. The video comes back silent, so your song stays the soundtrack. Nothing else is sent.')}</Leaves></div>
    <Foot said={said}><button type="button" className="primary" disabled={busy || !dirty || needsKey || !form.model.trim() || !form.base_url.trim()} onClick={() => { void save(); }}>{t('Save')}</button></Foot></>;
}

function VoicePage({ onState }: PageProps) {
  const [ready, setReady] = useState<boolean | null>(null), [removing, setRemoving] = useState(false), [said, setSaid] = useState<Said | null>(null);
  const busy = said?.tone === 'busy';
  const take = (configured: boolean) => { setReady(configured); setRemoving(false); onState(configured ? SAVED_KEY : NO_KEY); };
  useEffect(() => { let on = true; voiceRequest<{ configured: boolean }>('settings').then((now) => { if (on) take(now.configured); }).catch((problem) => { if (on) { setSaid({ tone: 'bad', text: wordsOf(problem) }); onState(PROBLEM); } }); return () => { on = false; }; }, []);
  const add = async (file: File) => {
    setSaid({ tone: 'busy', text: t('Reading the key…') });
    try { const body = new FormData(); body.append('file', file); const response = await fetch('/api/voice/key', { method: 'POST', body }); const data = await response.json(); if (!response.ok) throw new Error(data.detail); take(data.configured); setSaid({ tone: 'good', text: t('Key saved.') }); }
    catch (problem) { setSaid({ tone: 'bad', text: wordsOf(problem) }); }
  };
  const remove = async () => { try { await voiceRequest('key', undefined, 'DELETE'); take(false); setSaid({ tone: 'good', text: t('Key removed.') }); } catch (problem) { setSaid({ tone: 'bad', text: wordsOf(problem) }); } };
  return <><div className="ai-body"><section><h4>{t('Google key')}</h4>
    {ready && <div className="ai-key saved"><KeyRound size={16}/><span><b>{t(removing ? 'Remove this key from Kanaa?' : 'Key saved')}</b><small>{t(removing ? 'You would need the file again to use Google’s voices.' : 'It stays on this Mac and is used only with Google.')}</small></span>
      {removing ? <><button type="button" className="ai-quiet" onClick={() => setRemoving(false)}>{t('Keep')}</button><button type="button" className="ai-quiet danger" onClick={() => { void remove(); }}>{t('Remove')}</button></> : <button type="button" className="ai-quiet" onClick={() => setRemoving(true)}>{t('Remove')}</button>}</div>}
    <FileButton label={t(ready ? 'Use another key file' : 'Choose the key file')} about={t('The .json file from Google Cloud. You can drop it here.')} name={t('Google key file')} accept=".json,application/json" disabled={busy || ready === null} onFile={(file) => { void add(file); }}/></section>
    {ready === false && <section><h4>{t('Where to find it')}</h4><ol><li>{t('In Google Cloud, turn on Text-to-Speech for your project.')}</li><li>{t('Under Service accounts, make one for Kanaa.')}</li><li>{t('Open its Keys, choose Add key, then JSON. The file downloads.')}</li></ol></section>}
    <Leaves>{t('Only the words to be spoken go to Google, and it charges your account for them. Kanaa shows the cost before it makes a voice, and keeps each sentence so it is paid for once.')}</Leaves></div>
    <Foot said={said}/></>;
}

export function AISettingsHost() {
  const [page, setPage] = useState<AIPage | null>(null);
  const [states, setStates] = useState<Partial<Record<AIPage, State>>>({});
  const rail = useRef<HTMLDivElement>(null);
  useEffect(() => { const open = (event: Event) => setPage((event as CustomEvent<AIPage>).detail); window.addEventListener(OPEN, open); return () => window.removeEventListener(OPEN, open); }, []);
  if (!page) return null;
  const pages = { pictures: PicturesPage, video: VideoPage, voice: VoicePage };
  const step = (by: number) => { const next = PAGES[(PAGES.findIndex((each) => each.id === page) + by + PAGES.length) % PAGES.length].id; setPage(next); rail.current?.querySelector<HTMLElement>(`#ai-tab-${next}`)?.focus(); };
  return <Dialog title="AI settings" className="ai-settings" onClose={() => { setPage(null); setStates({}); }}><div className="ai-frame">
    <div className="ai-rail" ref={rail}><div role="tablist" aria-label={t('AI services')} aria-orientation="vertical">{PAGES.map((each) => { const state = states[each.id]; return <button key={each.id} type="button" role="tab" id={`ai-tab-${each.id}`} aria-selected={page === each.id} aria-controls={`ai-page-${each.id}`} tabIndex={page === each.id ? 0 : -1} onClick={() => setPage(each.id)}
      onKeyDown={(event) => { if (event.key === 'ArrowDown' || event.key === 'ArrowRight') { event.preventDefault(); step(1); } if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') { event.preventDefault(); step(-1); } }}>
      {each.icon}<span><b>{t(each.name)}</b><small className={state?.tone}>{state ? t(state.text) : '…'}</small></span></button>; })}</div>
      <p>{t('All of this is optional. Editing, lyrics and living pictures work without it.')}</p></div>
    {/* Every page stays there, so what was typed on one is kept while looking at another. */}
    {PAGES.map((each) => { const Page = pages[each.id]; return <div key={each.id} id={`ai-page-${each.id}`} className="ai-page" role="tabpanel" aria-labelledby={`ai-tab-${each.id}`} hidden={page !== each.id}>
      <header><h3>{t(each.name)}</h3><p>{t(each.about)}</p></header><Page onState={(state) => setStates((now) => ({ ...now, [each.id]: state }))}/></div>; })}
  </div></Dialog>;
}
