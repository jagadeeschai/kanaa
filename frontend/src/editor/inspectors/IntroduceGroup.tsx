import { useState } from 'react';
import { UserRound } from 'lucide-react';
import { instancesPictureUrl } from '../../api/client';
import { t } from '../../i18n';
import { INTRODUCE_LENGTHS, INTRODUCE_STYLES, cannotIntroduce, introducePerson, type IntroduceStyle } from '../../timeline/introduce';
import { clipLength, type Clip } from '../../timeline/model';
import { newId } from '../editor-constants';
import { Group } from '../layout';
import { useEditor } from '../state/EditorContext';
import { Chips, useFoundInClip } from './parts';

/** Introduce a person (timeline/introduce.ts): freeze at the playhead, everyone else drains, their name slides in. */
export function IntroduceGroup({ clip }: { clip: Clip }) {
  const { timeline, change, now, seek, select, pause } = useEditor();
  const { found, key, tracks, steady, backwards } = useFoundInClip(clip, 'people');
  const [person, setPerson] = useState<number | null>(null);
  const [name, setName] = useState('');
  const [role, setRole] = useState('');
  const [seconds, setSeconds] = useState<number>(3);
  const [style, setStyle] = useState<IntroduceStyle>('grey');
  const inside = now >= clip.start && now < clip.start + clipLength(clip);
  const problem = !inside ? 'Move the playhead onto this clip, to the moment to hold.' : cannotIntroduce(timeline, now, () => 'video');
  const chosen = tracks?.find((track) => track.id === person) ?? null;
  const ready = !problem && chosen && name.trim();
  const introduce = () => {
    if (!ready) return;
    pause();
    const ids = Array.from({ length: 8 }, newId);
    const next = introducePerson(timeline, now, { person: chosen.id, centre: chosen.centre, name, role, seconds, style }, ids);
    if (next === timeline) return;
    change(next);
    seek(next.layers[0].items.find((item) => item.id === ids[0])?.start ?? now);
    select(ids[7]);
  };
  return <Group title="Introduce a person" tab="cinematic" startOpen keywords="introduce person name freeze character intro grey black and white spotlight who" tip="The moment holds, everyone else fades to grey, and their name slides in beside them." help="introduce-person">
    {found.key === key && found.problem ? <p className="ed-tip">{found.problem}</p>
      : !tracks ? <p className="ed-tip">{t('Finding each person…')} {found.progress ? `${found.progress}%` : ''}</p>
      : !tracks.length ? <p className="ed-tip">{t('No people were found in this clip.')}</p>
      : <>
        <img className="ed-who-picture" src={`${instancesPictureUrl(clip.media_id, 'people', steady, backwards)}&v=${tracks.map((track) => track.id).join('-')}`} alt="The clip with each person numbered"/>
        <div className="ed-chips" role="group" aria-label="Who to introduce">
          {tracks.map((track) => <button key={track.id} className={person === track.id ? 'on' : ''} aria-pressed={person === track.id} onClick={() => setPerson(track.id)}><i className="ed-who-dot" style={{ background: track.colour }}/>{track.label}</button>)}
        </div>
      </>}
    <label><span>{t('Name')}</span><input className="ed-text" lang="ta" value={name} maxLength={60} placeholder="Priya" onChange={(event) => setName(event.target.value)}/></label>
    <label><span>{t('What they do (optional)')}</span><input className="ed-text" lang="ta" value={role} maxLength={60} placeholder="The bride's sister" onChange={(event) => setRole(event.target.value)}/></label>
    <Chips label="Hold for" options={INTRODUCE_LENGTHS.map((length) => ({ id: String(length), label: `${length} s` }))} value={String(seconds)} onPick={(id) => setSeconds(Number(id))}/>
    <Chips label="Everyone else" options={INTRODUCE_STYLES.map((option) => ({ id: option.id, label: option.label }))} value={style} onPick={setStyle}/>
    {problem && <p className="ed-tip">{t(problem)}</p>}
    <button className="ed-button wide" disabled={!ready} onClick={introduce}><UserRound size={14}/>{t('Introduce at the playhead')}</button>
  </Group>;
}
