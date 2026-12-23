import { useEffect, useState } from 'react';
import { FolderOpen, LoaderCircle, MoreHorizontal, Play } from 'lucide-react';
import { listPhotos, photoThumbUrl, type MediaFolderIndex, type MediaFolderSummary } from '../api/client';
import type { Photo, PhotoListResponse } from '../types/photo';
import ImportArea from './ImportArea';
import KanaaSelect from './KanaaSelect';
import MediaFolderSidebar, { UNFILED } from './MediaFolderSidebar';
import { Nothing, PAGE, Pager, SearchBox, Tabs } from './shelf';

type Kept = 'yours' | 'made';
type Counted = PhotoListResponse & { counts: Record<Kept, number> };

/** The library: the person's own files apart from what Kanaa made for their projects, a page at a time. */
export default function MediaPage({ index, folder, onFolder, version, selected, onSelected, onImported, onOpen, onMenu, onFile, onNewFolder, onManageFolder, onProblem }: {
  index: MediaFolderIndex; folder: string | null; onFolder: (folder: string | null) => void; version: number; selected: Set<number>; onSelected: (ids: Set<number>) => void;
  onImported: (items: Photo[]) => void; onOpen: (item: Photo) => void; onMenu: (event: React.MouseEvent, item: Photo) => void; onFile: () => void;
  onNewFolder: () => void; onManageFolder: (folder: MediaFolderSummary) => void; onProblem: (text: string) => void;
}) {
  const [kept, setKept] = useState<Kept>('yours');
  const [type, setType] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [data, setData] = useState<Counted | null>(null);
  useEffect(() => { setPage(0); }, [kept, type, search, folder]);
  useEffect(() => { onSelected(new Set()); }, [kept, type, search, folder, page, onSelected]);
  useEffect(() => {
    let old = false;
    const wait = setTimeout(() => {
      listPhotos({ collection: 'imports', made: String(kept === 'made'), media_type: type || undefined, q: search || undefined, folder: folder ?? undefined, limit: PAGE, offset: page * PAGE }).then((next) => {
        if (old) return;
        setData(next as Counted);
        if (!next.photos.length && page > 0) setPage(Math.max(0, Math.ceil(next.total / PAGE) - 1));
      }).catch((problem: Error) => { if (!old) onProblem(problem.message); });
    }, search ? 180 : 0);
    return () => { old = true; clearTimeout(wait); };
  }, [kept, type, search, folder, page, version, onProblem]);
  const toggle = (id: number) => { const next = new Set(selected); if (next.has(id)) next.delete(id); else next.add(id); onSelected(next); };
  const other: Kept = kept === 'yours' ? 'made' : 'yours';
  const names: Record<Kept, string> = { yours: 'Your files', made: 'Made by Kanaa' };
  return <section>
    <div className="section-heading"><div><h1>Media</h1></div></div>
    <div className="media-library-layout"><MediaFolderSidebar index={index} active={folder} onSelect={onFolder} onNew={onNewFolder} onManage={onManageFolder}/><div className="media-library-main">
      <div className="shelf-bar"><Tabs label="Media" value={kept} onChange={setKept} tabs={(['yours', 'made'] as const).map((id) => ({ id, label: names[id], count: data?.counts[id] }))}/>
        <KanaaSelect aria-label="Kind of media" className="shelf-kind" value={type} onChange={(event) => setType(event.target.value)}><option value="">Photos and videos</option><option value="image">Photos</option><option value="video">Videos</option></KanaaSelect>
        <SearchBox label="Search media" value={search} onChange={setSearch}/><ImportArea slim onImported={(items) => { setKept('yours'); onImported(items); }}/></div>
      {selected.size > 0 && <div className="media-bulk-bar"><strong>{selected.size} selected</strong><button className="secondary small" onClick={() => onSelected(new Set())}>Clear</button><button className="primary small" onClick={onFile}>Move to folder</button></div>}
      {!data ? <div className="media-loading"><LoaderCircle className="spin" size={20}/>Loading media…</div> : data.photos.length ? <><div className="media-grid">{data.photos.map((item) => <article key={item.id} className={`media-tile ${selected.has(item.id) ? 'selected' : ''}`} onContextMenu={(event) => onMenu(event, item)}><label className="media-select" title="Select media"><input type="checkbox" aria-label={`Select ${item.filename}`} checked={selected.has(item.id)} onChange={() => toggle(item.id)}/><span/></label><button className="media-open" onClick={() => onOpen(item)} title={item.filename}><div><img src={photoThumbUrl(item.id)} alt="" loading="lazy"/>{item.media_type === 'video' && <Play size={23}/>}</div><strong data-keep-language>{item.filename}</strong><span>{item.folder && folder === null ? `${item.folder} · ` : ''}{item.media_type === 'video' ? `${Math.round(item.duration || 0)} sec · Video` : `${item.width} × ${item.height} · Image`}</span></button><button className="media-more" aria-label={`More actions for ${item.filename}`} title="More actions" onClick={(event) => onMenu(event, item)}><MoreHorizontal size={17}/></button></article>)}</div><Pager page={page} total={data.total} onPage={setPage}/></>
        : <Nothing icon={<FolderOpen size={28}/>} title={search || type ? 'No matching media' : folder === UNFILED ? 'Nothing unfiled here' : folder ? 'Nothing of this kind in this folder' : 'A fresh canvas'}>{data.counts[other] > 0 ? <button className="secondary small" onClick={() => setKept(other)}><span>{names[other]}</span> <span>{data.counts[other]}</span></button> : !search && !type && !folder ? 'Import your clips and images to get started.' : null}</Nothing>}
    </div></div>
  </section>;
}
