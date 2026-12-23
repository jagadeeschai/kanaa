import { useMemo, useState } from 'react';
import { ArrowDownToLine, CheckCircle2, Clapperboard, LayoutGrid, List, LoaderCircle, MoreHorizontal, Pencil } from 'lucide-react';
import { type Project } from '../api/client';
import { projectState } from '../api/shelf';
import { Poster } from './cinema';
import { itemsIn, ShelfTitle, Shelves, TOP, type Place } from './Shelves';
import { Nothing, SearchBox, shortDate, Tabs } from './shelf';

type Menu = (event: React.MouseEvent, project: Project) => void;
type Tab = 'all' | 'progress' | 'exported';

export function StateBadge({ project }: { project: Project }) {
  const state = projectState(project);
  return state === 'exported' ? <span className="shelf-badge done"><CheckCircle2 size={12}/><span>Exported</span></span> : state === 'changed' ? <span className="shelf-badge changed" title="Export again to include your latest changes"><Pencil size={11}/><span>Edited since export</span></span> : null;
}

export function ProjectCard({ project, onOpen, onMenu }: { project: Project; onOpen: (project: Project) => void; onMenu: Menu }) {
  return <article className="film" onContextMenu={(event) => onMenu(event, project)}>
    <Poster name={project.name} picture={project.media_id} label={`Open ${project.name}`} onOpen={() => onOpen(project)}/>
    <div><span className="film-name" data-keep-language>{project.name}</span><div className="film-foot"><span>Edited {shortDate(project.updated_at)}</span><StateBadge project={project}/><button className="film-more" aria-label={`More actions for ${project.name}`} title="More" onClick={(event) => onMenu(event, project)}><MoreHorizontal size={17}/></button></div></div>
  </article>;
}

export default function ProjectsPage({ projects, loading, place = TOP, onPlace = () => {}, onOpen, onMenu, onExportSeveral, onNew }: { projects: Project[]; loading: boolean; place?: Place; onPlace?: (place: Place) => void; onOpen: (project: Project) => void; onMenu: Menu; onExportSeveral: () => void; onNew: () => void }) {
  const [tab, setTab] = useState<Tab>('all');
  const [search, setSearch] = useState('');
  const [view, setViewState] = useState<'grid' | 'list'>(() => (localStorage.getItem('kanaa.projectView') === 'list' ? 'list' : 'grid'));
  const setView = (next: 'grid' | 'list') => { setViewState(next); localStorage.setItem('kanaa.projectView', next); };
  const groups = useMemo(() => { const here = itemsIn(projects, place); return { all: here, progress: here.filter((project) => projectState(project) === 'progress'), exported: here.filter((project) => projectState(project) !== 'progress') }; }, [projects, place]);
  const needle = search.trim().toLowerCase();
  const found = groups[tab].filter((project) => project.name.toLowerCase().includes(needle));
  return <section>
    <div className="section-heading"><ShelfTitle title="Projects" place={place} onPlace={onPlace}/><div className="project-tools">{projects.some((project) => project.kind === 'edit') && <button className="secondary small" onClick={onExportSeveral}><ArrowDownToLine size={15}/>Export several</button>}<div className="view-toggle" role="group" aria-label="Project view"><button className={view === 'grid' ? 'active' : ''} aria-pressed={view === 'grid'} aria-label="Grid view" title="Grid view" onClick={() => setView('grid')}><LayoutGrid size={16}/></button><button className={view === 'list' ? 'active' : ''} aria-pressed={view === 'list'} aria-label="List view" title="List view" onClick={() => setView('list')}><List size={16}/></button></div></div></div>
    <div className="shelf-bar"><Tabs label="Projects" value={tab} onChange={setTab} tabs={[{ id: 'all', label: place.collection ? 'All videos' : 'All projects', count: groups.all.length }, { id: 'progress', label: 'In progress', count: groups.progress.length }, { id: 'exported', label: 'Exported', count: groups.exported.length }]}/><SearchBox label="Search projects" value={search} onChange={setSearch}/></div>
    {loading ? <div className="empty-state"><LoaderCircle className="spin"/><p>Opening your studio…</p></div>
      : found.length ? <Shelves key={tab} items={found} place={place} onPlace={onPlace} searching={Boolean(needle)} list={view === 'list'} picture={(project) => project.media_id} card={(project) => <ProjectCard key={project.id} project={project} onOpen={onOpen} onMenu={onMenu}/>}/>
      : needle ? <Nothing icon={<Clapperboard size={26}/>} title="No matching projects">Try a different project name.</Nothing>
      : tab === 'exported' ? <Nothing icon={<CheckCircle2 size={26}/>} title="Nothing exported yet">A project moves here after its first export.</Nothing>
      : tab === 'progress' && groups.all.length ? <Nothing icon={<CheckCircle2 size={26}/>} title="Everything is exported"/>
      : <Nothing icon={<Clapperboard size={26}/>} title="Your first story starts here"><button className="secondary" onClick={onNew}>New video</button></Nothing>}
  </section>;
}
