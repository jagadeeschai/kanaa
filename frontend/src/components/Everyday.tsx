import { useState } from 'react';
import { ShoppingBag, Mail, Columns2, Utensils, Disc3, Quote, Trophy } from 'lucide-react';
import { getPhoto, getSongBeats, requestJson, uploadMedia, uploadVideoAudio, type Project } from '../api/client';
import { buildEveryday, looks, templates, type Brief } from '../timeline/everyday';
import type { Photo } from '../types/photo';
import { LANGUAGE } from '../i18n';
import Dialog from './Dialog';
import KanaaSelect from './KanaaSelect';
import './everyday.css';

const symbols = [ShoppingBag, Mail, Columns2, Utensils, Disc3, Quote, Trophy];
const tamilFields = [
  ['கடை','பொருள்','விலை','சலுகை முடிவு','தொடர்பு'],
  ['நிகழ்ச்சி','பெயர்கள்','நாள் மற்றும் நேரம்','இடம்','வருகை உறுதி'],
  ['பணி','மாற்றம்','தொடர்பு'],
  ['உணவகம்','உணவு 1','விலை 1','உணவு 2','விலை 2','உணவு 3','விலை 3','கடைசி நேரம் மற்றும் தொடர்பு'],
  ['பாடல்','கலைஞர்','பாடல் வரி','வெளியீட்டு நாள்','கேட்க'],
  ['நிறுவனம்','கருத்து','வாடிக்கையாளர்','முடிவு','தொடர்பு'],
  ['அணிகள்','மதிப்பெண்','வெற்றி வித்தியாசம்','ஆட்ட நாயகன்','மன்றம்'],
];
const storage = 'kanaa.everyday.v1.';
function previous(index: number): Brief | null {
  try { return JSON.parse(localStorage.getItem(storage + index) || 'null'); } catch { return null; }
}
function fresh(index: number): Brief {
  return {index, fields:templates[index].fields.map(() => ''), media:[], look:'Warm paper', tamil:LANGUAGE==='ta', cue:5, split:.5, x:.72, y:.46};
}

export default function Everyday({ media, created }: {media: Photo[]; created: (p: Project) => void}) {
  const [draft,setDraft] = useState<Brief | null>(null);
  return <section className="everyday"><h2>Everyday templates</h2><div className="everyday-grid">
    {templates.map((spec,index) => {
      const Icon = symbols[index];
      return <button key={spec.name} onClick={() => setDraft(fresh(index))}><Icon size={21}/><strong>{spec.name}</strong><span lang="ta">{spec.tamil}</span></button>;
    })}
  </div>{draft && <Builder initial={draft} media={media} close={() => setDraft(null)} created={p => {setDraft(null); created(p);}}/>}</section>;
}

function Builder({initial, media, close, created}: {initial: Brief; media: Photo[]; close: () => void; created: (p: Project) => void}) {
  const [b,set] = useState(initial);
  const [photos,setPhotos] = useState(media);
  const [busy,setBusy] = useState(false);
  const [message,report] = useState('');
  const spec = templates[b.index];
  const saved = previous(b.index);
  const update = (patch: Partial<Brief>) => set(current => ({...current,...patch}));
  async function run(task: () => Promise<void>) {
    if (busy) return;
    setBusy(true); report('');
    try { await task(); } catch (e) {report((e as Error).message);} finally {setBusy(false);}
  }
  function select(i: number, id: number) {
    if (i < 0) update({logo:id || undefined});
    else {const ids = [...b.media]; ids[i]=id; update({media:ids});}
  }
  function picker(label: string, i: number) {
    const id = i < 0 ? b.logo : b.media[i];
    return <div key={label} className="everyday-source"><label>{label}
      <KanaaSelect searchable aria-label={label} value={String(id || '')} onChange={e => select(i,Number(e.target.value))}>
        <option value="">{i<0?'No logo':'Choose media'}</option>
        {id && !photos.some(p=>p.id===id) && <option value={id}>Saved media #{id}</option>}
        {photos.filter(p=>p.media_type==='image'||(i>=0 && p.media_type==='video')).map(p=><option key={p.id} value={p.id}>{p.filename}</option>)}
      </KanaaSelect></label>
      <label>Import<input type="file" accept={i<0?'image/*':'image/*,video/*'} onChange={e=>{
        const file=e.target.files?.[0];
        if(file) void run(async()=>{const photo=await uploadMedia(file);setPhotos(old=>[photo,...old.filter(p=>p.id!==photo.id)]);select(i,photo.id);});
      }}/></label></div>;
  }
  async function create() {
    const ids = [...new Set([...b.media,b.logo].filter((id): id is number=>!!id))];
    const assets = await Promise.all(ids.map(getPhoto));
    const recipe = buildEveryday(b,id=>{
      const asset=assets.find(p=>p.id===id);
      if(!asset || (asset.media_type!=='video' && asset.media_type!=='image')) throw Error('Choose an available photo or video.');
      return {media_id:id, media_type:asset.media_type,duration:asset.duration};
    });
    const project=await requestJson<Project>('/api/projects',{method:'POST',body:JSON.stringify({kind:'edit',name:(b.tamil?spec.tamil:spec.name)+' · '+b.fields[0],media_ids:ids,template_timeline:recipe})});
    try {localStorage.setItem(storage+b.index,JSON.stringify(b));} catch { /* The project was saved. */ }
    created(project);
  }
  return <Dialog wide title={b.tamil ? spec.tamil : spec.name} onClose={()=>{if(!busy)close();}}>
    <fieldset disabled={busy} className="everyday-form">
      {saved && <button className="secondary" onClick={()=>set(saved)}>Make another like this</button>}
      <div className="everyday-looks">{Object.entries(looks).map(([look,[background,color]])=>
        <button key={look} aria-pressed={b.look===look} style={{background,color}} onClick={()=>update({look:look as Brief['look']})}>{look}</button>)}</div>
      <label>Language<KanaaSelect value={b.tamil?'ta':'en'} onChange={e=>update({tamil:e.target.value==='ta'})}><option value="en">English</option><option value="ta">தமிழ்</option></KanaaSelect></label>
      <div className="everyday-fields">{spec.fields.map((label,i)=><label key={label}>{b.tamil ? tamilFields[b.index][i] : label}<input lang={b.tamil?'ta':'en'} required value={b.fields[i]} maxLength={label==='Quote'?90:48}
        onChange={e=>update({fields:b.fields.map((v,j)=>j===i?e.target.value:v)})}/></label>)}</div>
      {spec.slots.map(picker)}{picker('Logo (optional)',-1)}
      {b.index===2 && (['split','x','y'] as const).map((key,i)=><label key={key}>{['Divider position','Circle horizontal','Circle vertical'][i]} {Math.round(b[key]*100)}%
        <input type="range" min=".15" max=".85" step=".01" value={b[key]} onChange={e=>update({[key]:Number(e.target.value)})}/></label>)}
      {b.index===5 && <label>Cut to result at {b.cue}s<input type="range" min="2" max="8" step=".1" value={b.cue} onChange={e=>update({cue:Number(e.target.value)})}/></label>}
      <label>{b.index===4?'Song':'Audio (optional)'}<input type="file" accept="audio/*" onChange={e=>{
        const file=e.target.files?.[0];
        if(file) void run(async()=>{
          const asset=await uploadVideoAudio(file);
          const beats=b.index===4 ? await getSongBeats(asset.asset_id).then(r=>r.beats).catch(()=>[]) : [];
          update({audio:{asset_id:asset.asset_id,duration:asset.duration,name:file.name,beats:beats.filter(t=>t>=5&&t<=7)}});
        });
      }}/></label>
      {b.audio && <button onClick={()=>update({audio:undefined})}>Remove {b.audio.name}</button>}
      {b.index===4 && b.audio && <small>{b.audio.beats.length ? 'Lyric cue at '+b.audio.beats[0].toFixed(2)+'s' : 'No beat found near the cue. Lyrics appear at 5s.'}</small>}
      {b.audio && b.audio.duration < (b.index===4?20:15) && <small>The audio ends at {b.audio.duration.toFixed(1)}s.</small>}
      <small>Vertical · {b.index===4?20:15}s · Opens as a new editable project. {b.audio?'Source clips are muted.':''}</small>
      {message && <p role="alert">{message}</p>}
      <button className="primary" disabled={busy || (b.index===4&&!b.audio)} onClick={()=>void run(create)}>{busy?'Preparing…':'Create and review'}</button>
    </fieldset>
  </Dialog>;
}
