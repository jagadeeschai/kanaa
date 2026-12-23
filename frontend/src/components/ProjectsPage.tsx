import { useEffect, useMemo, useState } from 'react';
import { ArrowDownToLine, CheckCircle2, Clapperboard, LayoutGrid, List, LoaderCircle, MoreHorizontal, Pencil } from 'lucide-react';
import { type Project } from '../api/client';
import { projectState, seriesOf } from '../api/shelf';
import { Poster } from './cinema';
import { Nothing, PAGE, Pager, SearchBox, SeriesSelect, shortDate, Tabs } from './shelf';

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

export default function ProjectsPage({ projects, loading, onOpen, onMenu, onExportSeveral, onNew }: { projects: Project[]; loading: boolean; onOpen: (project: Project) => void; onMenu: Menu; onExportSeveral: () => void; onNew: () => void }) {
  const [tab, setTab] = useState<Tab>('all');
  const [search, setSearch] = useState('');
  const [series, setSeries] = useState('');
  const [page, setPage] = useState(0);
  const [view, setViewState] = useState<'grid' | 'list'>(() => (localStorage.getItem('kanaa.projectView') === 'list' ? 'list' : 'grid'));
  const setView = (next: 'grid' | 'list') => { setViewState(next); localStorage.setItem('kanaa.projectView', next); };
  useEffect(() => { setPage(0); }, [tab, search, series]);
  useEffect(() => { setSeries(''); }, [tab]);
  const groups = useMemo(() => ({ all: projects, progress: projects.filter((project) => projectState(project) === 'progress'), exported: projects.filter((project) => projectState(project) !== 'progress') }), [projects]);
  const names = useMemo(() => { const counts = new Map<string, number>(); for (const project of groups[tab]) { const name = seriesOf(project.name); if (name) counts.set(name, (counts.get(name) ?? 0) + 1); } return [...counts].filter(([, count]) => count > 1).sort(([a], [b]) => a.localeCompare(b)).map(([name, count]) => ({ name, count })); }, [groups, tab]);
  const found = groups[tab].filter((project) => project.name.toLowerCase().includes(search.trim().toLowerCase()) && (!series || seriesOf(project.name) === series));
  const at = Math.min(page, Math.max(0, Math.ceil(found.length / PAGE) - 1));  // Deleting can empty the last page.
  return <section>
    <div className="section-heading"><div><h1>Projects</h1></div><div className="project-tools">{projects.some((project) => project.kind === 'edit') && <button className="secondary small" onClick={onExportSeveral}><ArrowDownToLine size={15}/>Export several</button>}<div className="view-toggle" role="group" aria-label="Project view"><button className={view === 'grid' ? 'active' : ''} aria-pressed={view === 'grid'} aria-label="Grid view" title="Grid view" onClick={() => setView('grid')}><LayoutGrid size={16}/></button><button className={view === 'list' ? 'active' : ''} aria-pressed={view === 'list'} aria-label="List view" title="List view" onClick={() => setView('list')}><List size={16}/></button></div></div></div>
    <div className="shelf-bar"><Tabs label="Projects" value={tab} onChange={setTab} tabs={[{ id: 'all', label: 'All projects', count: groups.all.length }, { id: 'progress', label: 'In progress', count: groups.progress.length }, { id: 'exported', label: 'Exported', count: groups.exported.length }]}/><SeriesSelect series={names} value={series} onChange={setSeries}/><SearchBox label="Search projects" value={search} onChange={setSearch}/></div>
    {loading ? <div className="empty-state"><LoaderCircle className="spin"/><p>Opening your studio…</p></div> : found.length ? <><div className={`film-grid ${view === 'list' ? 'list' : ''}`}>{found.slice(at * PAGE, (at + 1) * PAGE).map((project) => <ProjectCard key={project.id} project={project} onOpen={onOpen} onMenu={onMenu}/>)}</div><Pager page={at} total={found.length} onPage={setPage}/></>
      : search || series ? <Nothing icon={<Clapperboard size={26}/>} title="No matching projects">Try a different project name.</Nothing>
      : tab === 'exported' ? <Nothing icon={<CheckCircle2 size={26}/>} title="Nothing exported yet">A project moves here after its first export.</Nothing>
      : tab === 'progress' && projects.length ? <Nothing icon={<CheckCircle2 size={26}/>} title="Everything is exported"/>
      : <Nothing icon={<Clapperboard size={26}/>} title="Your first story starts here"><button className="secondary" onClick={onNew}>New video</button></Nothing>}
  </section>;
}
