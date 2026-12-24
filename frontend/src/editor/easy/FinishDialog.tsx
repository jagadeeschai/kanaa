/** The simple editor's Finish: where the video will be shown, one button to make it, then what to do with the file. */
import { useEffect, useState } from 'react';
import { Check, Folder, LoaderCircle, MessageCircle, Play, Share, X, Youtube } from 'lucide-react';
import { TallOffer } from '../../components/TallVersion';
import { ReleaseOffer } from '../../components/ReleasePack';
import { cancelRenderJob, exportProjectTimeline, exportShort, getJobStatus, savePhotoCopy } from '../../api/client';
import { openInWhatsApp, shareVideo, useSendWays } from '../../api/send';
import { YouTubeDialog } from '../../publish/YouTubeDialog';
import { coverBrand } from '../../timeline/brand';
import { shortsLyrics } from '../../timeline/lyric-layouts';
import { duration, exportFormat, type Timeline } from '../../timeline/model';
import { fileSize, sizeText, showings, statusRange, type Place } from '../../timeline/simple-finish';
import { isSongVideo } from '../../timeline/songSafe';
import { missingSources } from '../../timeline/sources';
import { t } from '../../i18n';
import { useEditor } from '../state/EditorContext';
import { useEscape } from '../useEscape';
import { clock } from './EasyShell';
import { ez } from './easy-words';

type Job = { id: string; progress: number; status?: string | null; error?: string | null; output?: number | null };
const OVER = ['done', 'failed', 'cancelled'];

export function FinishDialog({ timeline, projectId, projectName, onClose, onOpen }: { timeline: Timeline; projectId: number; projectName: string; onClose: () => void; onOpen: (id: number) => void }) {
  const { now } = useEditor();
  const [place, setPlace] = useState<Place>('big');
  const [job, setJob] = useState<Job | null>(null);
  const [starting, setStarting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [saving, setSaving] = useState<'file' | 'whatsapp' | 'share' | null>(null);
  const [opened, setOpened] = useState(false);
  const ways = useSendWays();
  const [publishing, setPublishing] = useState(false);
  useEscape(!publishing, onClose);

  const places = showings(timeline), chosen = places.find((item) => item.id === place) ?? places[0];
  const seconds = duration(timeline), { range, chorus } = statusRange(timeline, now);
  const uncited = isSongVideo(timeline) ? 0 : missingSources(timeline).length;  // A song's year is not a claim.

  const make = async () => {
    setStarting(true); setProblem(null); setSaved(null); setOpened(false);
    try {
      const { job_id } = chosen.id === 'status' ? await exportShort(projectId, shortsLyrics(timeline), range[0], range[1], true)
        : await exportProjectTimeline(projectId, { ...coverBrand(timeline), format: exportFormat(timeline.format, chosen.quality) }, true);
      setJob({ id: job_id, progress: 0 });
    } catch (error) { setProblem(t((error as Error).message)); } finally { setStarting(false); }
  };
  useEffect(() => {
    if (!job || OVER.includes(job.status ?? '')) return;
    const timer = setTimeout(async () => {
      try { const status = await getJobStatus(job.id); setJob({ id: job.id, progress: status.progress, status: status.status, error: status.error, output: status.output_photo_id }); setProblem(null); }
      catch (error) { setProblem(t((error as Error).message)); setJob({ ...job }); }  // Asked again: one missed answer doesn't end the making.
    }, 700);
    return () => clearTimeout(timer);
  }, [job]);
  const give = async (way: 'file' | 'whatsapp' | 'share', from?: Element) => {
    const video = job?.output;
    if (!video) return;
    setSaving(way); setProblem(null); setSaved(null); setOpened(false);
    try {
      if (way === 'file') setSaved((await savePhotoCopy(video)).name);
      else if (way === 'whatsapp') { await openInWhatsApp(video); setOpened(true); }
      else await shareVideo(video, from);
    } catch (error) { setProblem(t((error as Error).message)); } finally { setSaving(null); }
  };
  const busy = (way: typeof saving, icon: React.ReactNode) => (saving === way ? <LoaderCircle className="spin" size={18}/> : icon);

  if (publishing && job?.output) return <YouTubeDialog mediaId={job.output} projectName={projectName} timeline={timeline} seconds={seconds} onClose={onClose}/>;
  const running = job && !OVER.includes(job.status ?? ''), done = job?.status === 'done';
  const title = done ? 'Your video is ready' : running ? 'Making your video' : 'Where will you show it?';
  return <div className="ed-modal ez-finish-back" role="dialog" aria-modal="true" aria-label={ez(title)}><div className="ed-card ez-finish">
    <button className="ez-icon small ez-finish-close" aria-label={ez('Close')} onClick={onClose}><X size={18} strokeWidth={1.6}/></button>
    <h2>{done && <Check size={22} strokeWidth={2}/>}{ez(title)}</h2>
    {!job && <>
      {uncited > 0 && <p role="alert" className="ez-problem">{uncited} {t('numbers or quotes need a source')}. {t('Add Source footnotes before sharing this documentary.')}</p>}
      <div className="ez-places" role="radiogroup" aria-label={ez(title)}>{places.map((item) => <button key={item.id} role="radio" aria-checked={chosen.id === item.id} className={chosen.id === item.id ? 'on' : ''} onClick={() => setPlace(item.id)}>
        <i className={item.id === 'status' ? 'tall' : ''} style={item.id === 'status' ? undefined : { aspectRatio: `${timeline.format.width} / ${timeline.format.height}` }}/>
        <span><b>{ez(item.label)}</b><small>{ez(item.about)}</small></span>
        <em>{item.id === 'status' ? clock(range[1] - range[0]) : clock(seconds)}<br/>{ez('about {size}', { size: sizeText(fileSize(item.id === 'status' ? range[1] - range[0] : seconds, item.quality)) })}</em></button>)}</div>
      {chosen.id === 'status' && <p className="ez-note">{ez(chorus ? 'The chorus, {from} to {to}. It keeps to the people in each picture, but less of the picture fits: watch it before you send it.' : 'From where you are in the video, {from} to {to}. It keeps to the people in each picture, but less of the picture fits: watch it before you send it.', { from: clock(range[0]), to: clock(range[1]) })}</p>}
      <TallOffer projectId={projectId} timeline={timeline} onClose={onClose}/><ReleaseOffer projectId={projectId} name={projectName} timeline={timeline} onClose={onClose}/>
      <button className="ez-go wide" disabled={starting} onClick={() => { void make(); }}>{starting && <LoaderCircle className="spin" size={16}/>}{ez('Make my video')}</button></>}
    {running && <><progress max={100} value={job.progress} aria-label={ez(title)}/>
      <p className="ez-note" role="status">{job.status === 'queued' ? ez('Waiting for another video to finish…') : `${Math.round(job.progress)}% ·`} {ez('You can close this and keep working. It will be in Exports.')}</p>
      <button className="ez-plain" onClick={() => { void cancelRenderJob(job.id); }}>{ez('Stop')}</button></>}
    {done && <>
      {(ways.whatsapp || ways.share) && <div className="ez-send">
        {ways.whatsapp && <button className="ez-go wide" disabled={Boolean(saving)} onClick={() => { void give('whatsapp'); }}>{busy('whatsapp', <MessageCircle size={18} strokeWidth={1.8}/>)}{ez('Send on WhatsApp')}</button>}
        {ways.share && <button className={`${ways.whatsapp ? 'ez-soft' : 'ez-go'} wide`} disabled={Boolean(saving)} onClick={(event) => { void give('share', event.currentTarget); }}>{busy('share', <Share size={17} strokeWidth={1.8}/>)}{ez('AirDrop, Mail and more')}</button>}</div>}
      <div className="ez-after">
        <button onClick={() => { void give('file'); }} disabled={Boolean(saving)}>{busy('file', <Folder size={20} strokeWidth={1.6}/>)}<span>{ez('Show the file')}</span></button>
        <button onClick={() => setPublishing(true)}><Youtube size={20} strokeWidth={1.6}/><span>{ez('Put on YouTube')}</span></button>
        <button onClick={() => { if (job.output) onOpen(job.output); onClose(); }}><Play size={20} strokeWidth={1.6}/><span>{ez('Watch it')}</span></button></div>
      <p className="ez-note" role="status">{opened ? ez('WhatsApp is opening with your video. Choose who gets it there.') : saved ? ez('Saved in Downloads as {name}. Drag it into WhatsApp or Mail, or right-click it and choose Share.', { name: saved }) : ez('Show the file saves a copy in Downloads, ready to send.')}</p></>}
    {job && ['failed', 'cancelled'].includes(job.status ?? '') && <><p className={job.status === 'failed' ? 'ez-problem' : 'ez-note'} role="alert">{job.status === 'failed' ? t(job.error ?? 'The export did not finish.') : ez('Stopped. Nothing was made.')}</p>
      <button className="ez-soft wide" onClick={() => setJob(null)}>{ez('Try again')}</button></>}
    {problem && <p className="ez-problem" role="alert">{problem}</p>}
  </div></div>;
}
