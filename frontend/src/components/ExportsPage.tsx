import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, ArrowDownToLine, CheckCircle2, FolderOpen, HardDrive, LoaderCircle, MoreHorizontal, Play, X } from 'lucide-react';
import { cancelRenderJob, photoThumbUrl, retryRenderJob } from '../api/client';
import { listActivity, listExports, type ActivityJob, type ExportItem, type ExportsPageData } from '../api/shelf';
import type { RenderJob } from '../types/photo';
import BatchProgress from './BatchProgress';
import { clock, dateAndTime, megabytes, Nothing, PAGE, Pager, SearchBox, SeriesSelect, shortDate, Tabs } from './shelf';

export type ExportsTab = 'ready' | 'progress' | 'downloaded' | 'activity';
const ACTIVITY_PAGE = 20;
const LOOK_AGAIN_MS = 4000;  // A download marks its video when it ends, which this page is not told.

/** Saves the finished file, as a download link would. */
export function download(id: number) {
  const link = document.createElement('a');
  link.href = `/api/photos/${id}/download`; link.download = '';
  document.body.append(link); link.click(); link.remove();
}

export function ExportTile({ item, onOpen, onMenu }: { item: ExportItem; onOpen: (item: ExportItem) => void; onMenu?: (event: React.MouseEvent, item: ExportItem) => void }) {
  return <article className={`media-tile export-tile ${item.on_this_mac ? '' : 'gone'}`} onContextMenu={(event) => onMenu?.(event, item)}>
    <button className="media-open" disabled={!item.on_this_mac} onClick={() => onOpen(item)} title={item.filename}><div><img src={photoThumbUrl(item.id)} alt="" loading="lazy" onError={(event) => { event.currentTarget.style.visibility = 'hidden'; }}/>{item.on_this_mac ? <Play size={23}/> : <HardDrive size={23}/>}</div><strong data-keep-language>{item.filename.replace(/\.mp4$/, '')}</strong><span>{[clock(item.duration), megabytes(item.file_size), dateAndTime(item.created_at)].filter(Boolean).join(' · ')}</span></button>
    {!item.on_this_mac ? <footer className="export-foot"><span className="shelf-badge" title="Moved to a drive, or removed from this Mac"><HardDrive size={12}/><span>Not on this Mac</span></span></footer> : item.downloaded_at && <footer className="export-foot"><span className="shelf-badge done"><CheckCircle2 size={12}/><span>Downloaded</span><span>{shortDate(item.downloaded_at)}</span></span></footer>}
    {onMenu && <button className="media-more" aria-label={`More actions for ${item.filename}`} title="More actions" onClick={(event) => onMenu(event, item)}><MoreHorizontal size={17}/></button>}
  </article>;
}

export default function ExportsPage({ tab, onTab, jobs, version, batchesStarted, onOpen, onOpenId, onMenu, onProblem, onChanged }: {
  tab: ExportsTab; onTab: (tab: ExportsTab) => void; jobs: RenderJob[]; version: number; batchesStarted: number; onOpen: (item: ExportItem) => void; onOpenId: (id: number) => void;
  onMenu: (event: React.MouseEvent, item: ExportItem) => void; onProblem: (text: string) => void; onChanged: () => void;
}) {
  const [data, setData] = useState<{ tab: ExportsTab; page: ExportsPageData } | null>(null);
  const [activity, setActivity] = useState<{ jobs: ActivityJob[]; total: number } | null>(null);
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState('');
  const [series, setSeries] = useState('');
  const list = tab === 'downloaded' ? 'downloaded' : 'ready';  // The other tabs still need its counts.
  const finished = jobs.filter((job) => job.done).map((job) => job.job_id).join();
  useEffect(() => { setPage(0); setSeries(''); }, [tab]);
  useEffect(() => { setPage(0); }, [search, series]);
  useEffect(() => {
    let old = false;
    const load = () => listExports(list, { q: search, series, limit: PAGE, offset: page * PAGE }).then((next) => {
      if (old) return;
      setData({ tab: list, page: next });
      if (!next.photos.length && page > 0) setPage(Math.max(0, Math.ceil(next.total / PAGE) - 1));  // The last page has emptied.
    }).catch((problem: Error) => { if (!old) onProblem(problem.message); });
    const wait = setTimeout(() => { void load(); }, search ? 180 : 0);
    const again = setInterval(() => { if (!document.hidden) void load(); }, LOOK_AGAIN_MS);
    return () => { old = true; clearTimeout(wait); clearInterval(again); };
  }, [list, search, series, page, version, finished, onProblem]);
  const loadActivity = useCallback(() => listActivity(ACTIVITY_PAGE, page * ACTIVITY_PAGE).then(setActivity).catch((problem: Error) => onProblem(problem.message)), [page, onProblem]);
  useEffect(() => { if (tab === 'activity') void loadActivity(); }, [tab, loadActivity, finished]);
  const running = jobs.filter((job) => !job.done);
  const act = (work: Promise<unknown>) => { void work.then(() => { if (tab === 'activity') void loadActivity(); }).catch((problem: Error) => onProblem(problem.message)); };
  const shown = data?.tab === tab ? data.page : null;
  return <section>
    <div className="section-heading"><div><h1>Exports</h1></div></div>
    <div className="shelf-bar">
      <Tabs label="Exports" value={tab} onChange={onTab} tabs={[{ id: 'ready', label: 'Ready', count: data?.page.counts.ready }, { id: 'progress', label: 'In progress', count: running.length, busy: running.length > 0 }, { id: 'downloaded', label: 'Downloaded', count: data?.page.counts.downloaded }, { id: 'activity', label: 'Activity' }]}/>
      {(tab === 'ready' || tab === 'downloaded') && <><SeriesSelect series={shown?.series ?? []} value={series} onChange={setSeries}/><SearchBox label="Search exports" value={search} onChange={setSearch}/></>}
    </div>
    {(tab === 'ready' || tab === 'downloaded') && (!shown ? <div className="media-loading"><LoaderCircle className="spin" size={20}/></div> : shown.photos.length ? <><div className="media-grid">{shown.photos.map((item) => <ExportTile key={item.id} item={item} onOpen={onOpen} onMenu={onMenu}/>)}</div><Pager page={page} total={shown.total} onPage={setPage}/></>
      : search || series ? <Nothing icon={<FolderOpen size={28}/>} title="No matching videos"/>
      : tab === 'ready' ? <Nothing icon={<ArrowDownToLine size={28}/>} title="Nothing waiting to download">Finished videos appear here until you download them.</Nothing>
      : <Nothing icon={<CheckCircle2 size={28}/>} title="Nothing downloaded yet">A video moves here once you download it or copy it to a drive.</Nothing>)}
    {tab === 'progress' && <><BatchProgress started={batchesStarted} onProblem={onProblem} onChanged={onChanged}/>
      {running.length ? <div className="job-list">{running.map((job) => <div className="job-row" key={job.job_id}><span className="job-symbol"><LoaderCircle className="spin" size={20}/></span><div><strong data-keep-language>{job.label}</strong><span>{job.phase || job.status} · {job.progress}%</span><progress max={100} value={job.progress}/></div><button className="secondary small" onClick={() => act(cancelRenderJob(job.job_id))}>Cancel</button></div>)}</div>
        : <Nothing icon={<CheckCircle2 size={28}/>} title="Nothing in progress">You can keep editing while a video renders here.</Nothing>}</>}
    {tab === 'activity' && activity && (activity.jobs.length ? <><div className="job-list">{activity.jobs.map((job) => <div className="job-row" key={job.job_id}><span className={`job-symbol ${job.status}`}>{job.status === 'done' ? <CheckCircle2 size={20}/> : job.status === 'failed' ? <AlertTriangle size={20}/> : <X size={20}/>}</span><div><strong data-keep-language>{job.label}</strong><span>{job.finished_at && `${dateAndTime(job.finished_at)} · `}<em>{job.status === 'done' ? 'Completed' : job.status === 'cancelled' ? 'Cancelled' : job.error || 'Did not finish'}</em></span></div>
        {job.can_retry ? <button className="secondary small" onClick={() => act(retryRenderJob(job.job_id))}>Try again</button> : job.status === 'done' && job.output_photo_id && <button className="secondary small" onClick={() => onOpenId(job.output_photo_id!)}>Open</button>}</div>)}</div><Pager page={page} total={activity.total} size={ACTIVITY_PAGE} onPage={setPage}/></>
      : <Nothing icon={<CheckCircle2 size={28}/>} title="No activity yet"/>)}
  </section>;
}
