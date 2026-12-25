import Everyday from './components/Everyday';
import { useCallback, useEffect, useState } from 'react';
import { ArrowDownToLine, ArrowRight, Bot, CheckCircle2, Clapperboard, Film, FolderOpen, HardDrive, Image as ImageIcon, LayoutDashboard, LoaderCircle, Monitor, Moon, Music2, Play, Plus, Sparkles, Settings2, Smartphone, Sun, X } from 'lucide-react';
import { deleteProject, duplicateProject, getPhoto, getRenderJobs, listMediaFolders, listPhotos, listProjects, renameProject, type MediaFolderIndex, type MediaFolderSummary, type Project } from './api/client';
import type { Photo, RenderJob } from './types/photo';
import Editor from './editor/Editor';
import { ContextMenu, type MenuState } from './editor/ContextMenu';
import { LANGUAGE, setLanguage } from './i18n';
import { useAppTheme } from './editor/layout';
import LyricalVideoCreator from './components/LyricalVideoCreator';
import NewProjectDialog from './components/NewProjectDialog';
import Dialog from './components/Dialog';
import { AISettingsHost, openAISettings } from './components/AISettings';
import { openInWhatsApp, shareVideo, useSendWays } from './api/send';
import ExportsPage, { download, ExportTile, type ExportsTab } from './components/ExportsPage';
import MediaPage from './components/MediaPage';
import { BoxedSet, Hero, Theatre } from './components/cinema';
import { TOP } from './components/Shelves';
import ProjectsPage, { ProjectCard, StateBadge } from './components/ProjectsPage';
import { listExports, markDownloaded, isCollection, projectState, shelve, type ExportItem } from './api/shelf';
import ExportManyDialog from './components/ExportManyDialog';
import StorageDialog from './components/StorageDialog';
import { openTallVersion, TallVersionHost } from './components/TallVersion';
import { openReleasePack, ReleasePackHost } from './components/ReleasePack';
import { openSongVideo, SongVideoHost } from './components/SongVideo';
import { MovieHost, openMovieMaker } from './components/MovieMaker';
import { SeveralSongsHost } from './components/SeveralSongs';
import PhoneAccessFields from './components/PhoneAccessFields';
import AgentStudioPanel from './components/AgentStudioPanel';
import { BulkFolderDialog, CreateFolderDialog, DeleteMediaDialog, FolderDialog, ManageFolderDialog } from './components/MediaDialogs';

type Section = 'studio' | 'projects' | 'media' | 'exports' | 'agents';
const HOME_PROJECTS = 10;
const toTop = () => { for (const page of [document.scrollingElement, document.querySelector('.studio-shell')]) if (page) page.scrollTop = 0; };
export default function App() {
  const [section, setSection] = useState<Section>('studio');
  const [projects, setProjects] = useState<Project[]>([]);
  const [media, setMedia] = useState<Photo[]>([]);
  const [ready, setReady] = useState<{ items: ExportItem[]; total: number }>({ items: [], total: 0 });
  const [version, setVersion] = useState(0);  // Counts changes to media and exports, so their pages load again.
  const [exportsTab, setExportsTab] = useState<ExportsTab>('ready');
  const [jobs, setJobs] = useState<RenderJob[]>([]);
  const [newKind, setNewKind] = useState<'edit' | 'lyric' | null>(null);
  const [active, setActive] = useState<{ project: Project; photo: Photo } | null>(null);
  const [preview, setPreview] = useState<Photo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [editing, setEditing] = useState<{ project: Project; action: 'rename' | 'delete' } | null>(null);
  const [name, setName] = useState('');
  const [saving, setSaving] = useState(false);
  const [phoneOpen, setPhoneOpen] = useState(false);
  const [exportManyOpen, setExportManyOpen] = useState(false);
  const [storageOpen, setStorageOpen] = useState(false);
  const [batchesStarted, setBatchesStarted] = useState(0);
  const { choice: themeChoice, next: nextTheme, set: setTheme, theme } = useAppTheme();
  const [menu, setMenu] = useState<MenuState | null>(null);
  const [folder, setFolder] = useState<string | null>(null);
  const [place, setPlace] = useState(TOP);
  const [folderIndex, setFolderIndex] = useState<MediaFolderIndex>({ total: 0, unfiled: 0, folders: [] });
  const [creatingFolder, setCreatingFolder] = useState(false);
  const [managingFolder, setManagingFolder] = useState<MediaFolderSummary | null>(null);
  const [selectedMedia, setSelectedMedia] = useState<Set<number>>(new Set());
  const [bulkFiling, setBulkFiling] = useState(false);
  const [filing, setFiling] = useState<Photo | null>(null);
  const [deleting, setDeleting] = useState<Photo | null>(null);
  const closeMenu = useCallback(() => setMenu(null), []);
  const refresh = useCallback(async () => {
    try { const [nextProjects, assets, exports, nextFolders] = await Promise.all([listProjects(), listPhotos({ collection: 'imports', limit: 100 }), listExports('ready', { limit: HOME_PROJECTS }), listMediaFolders()]); setProjects(nextProjects); setMedia(assets.photos); setReady({ items: exports.photos, total: exports.total }); setFolderIndex(nextFolders); setVersion((count) => count + 1); }
    catch (problem) { setError((problem as Error).message); } finally { setLoading(false); }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    let cancelled = false;
    const poll = async () => { try { const next = await getRenderJobs(); if (!cancelled) setJobs(next); } catch { /* Main requests show server errors. */ } };
    void poll(); const timer = setInterval(poll, 2000); return () => { cancelled = true; clearInterval(timer); };
  }, []);
  const completed = jobs.filter((job) => job.status === 'done').length;
  useEffect(() => { if (completed) void refresh(); }, [completed, refresh]);
  useEffect(() => { if (!message) return; const timer = setTimeout(() => setMessage(''), 4000); return () => clearTimeout(timer); }, [message]);
  const open = async (project: Project) => { try { setActive({ project, photo: await getPhoto(project.media_id) }); setNewKind(null); } catch (problem) { setError((problem as Error).message); } };
  const imported = (items: Photo[]) => { setMessage(`${items.length} file${items.length === 1 ? '' : 's'} imported`); void refresh(); };
  const openOutput = async (id: number) => { try { setPreview(await getPhoto(id)); void refresh(); } catch (problem) { setError((problem as Error).message); } };
  const changeSection = (next: Section) => { setSection(next); setFolder(null); setPlace(TOP); toTop(); };
  const showExports = (tab: ExportsTab) => { setExportsTab(tab); changeSection('exports'); };
  const mark = (item: ExportItem, downloaded: boolean) => { void markDownloaded(item.id, downloaded).then(() => refresh()).catch((problem: Error) => setError(problem.message)); };
  const ways = useSendWays();
  const sendItems = (id: number) => [
    ...(ways.whatsapp ? [{ label: 'Send on WhatsApp', onSelect: () => { void openInWhatsApp(id).then(() => setMessage('WhatsApp is opening with your video. Choose who gets it there.')).catch((problem: Error) => setError(problem.message)); } }] : []),
    ...(ways.share ? [{ label: 'AirDrop, Mail and more…', onSelect: () => { void shareVideo(id).catch((problem: Error) => setError(problem.message)); } }] : []),
  ];
  const saveProjectAction = async () => { if (!editing || saving) return; setSaving(true); try { if (editing.action === 'rename') await renameProject(editing.project.id, name); else await deleteProject(editing.project.id); setEditing(null); await refresh(); } catch (problem) { setError((problem as Error).message); } finally { setSaving(false); } };
  const projectMenu = (event: React.MouseEvent, project: Project) => {
    event.preventDefault();
    // A keyboard press on the ⋯ button has no pointer position.
    const rect = event.currentTarget.getBoundingClientRect();
    const fromButton = event.type === 'click';
    setMenu({ x: fromButton ? rect.left : event.clientX, y: fromButton ? rect.bottom + 4 : event.clientY, items: [
      { label: 'Open', onSelect: () => { void open(project); } },
      { label: 'Rename', onSelect: () => { setEditing({ project, action: 'rename' }); setName(project.name); } },
      ...(project.can_be_tall ? [{ label: 'Make a tall version…', onSelect: () => openTallVersion({ id: project.id, picture: project.media_id }) }, { label: 'Make a release pack…', onSelect: () => openReleasePack({ id: project.id, name: project.name }) }] : []),
      ...(project.has_lyrics ? [{ label: 'Use this style for another song…', onSelect: () => openSongVideo(project) }] : []),
      { label: 'Duplicate', onSelect: () => { void duplicateProject(project.id).then(() => refresh()).catch((problem) => setError(problem.message)); } },
      'divider', { label: 'Delete', danger: true, onSelect: () => setEditing({ project, action: 'delete' }) },
    ] });
  };
  const mediaMenu = (event: React.MouseEvent, item: Photo | ExportItem) => {
    event.preventDefault();
    const rect = event.currentTarget.getBoundingClientRect();
    const fromButton = event.type === 'click';
    const exported = 'on_this_mac' in item ? item : null;
    setMenu({ x: fromButton ? rect.left : event.clientX, y: fromButton ? rect.bottom + 4 : event.clientY, items: [
      ...(exported && !exported.on_this_mac ? [] : [{ label: 'Open', onSelect: () => setPreview(item) }]),
      ...(exported ? exported.on_this_mac ? [...sendItems(exported.id), { label: exported.downloaded_at ? 'Download again' : 'Download', onSelect: () => download(exported.id) }, exported.downloaded_at ? { label: 'Mark as not downloaded', onSelect: () => mark(exported, false) } : { label: 'Mark as downloaded', onSelect: () => mark(exported, true) }] : [] : [{ label: 'Move to folder…', onSelect: () => setFiling(item) }]),
      ...(exported && !exported.on_this_mac ? [] : ['divider' as const]), { label: exported && !exported.on_this_mac ? 'Remove from this list…' : 'Delete from Kanaa…', danger: true, onSelect: () => setDeleting(item) }] });
  };
  const folders = folderIndex.folders;
  const activeJobs = jobs.filter((job) => !job.done);
  const latest = projects[0];
  const latestFilm = latest && ready.items.find((item) => item.filename === `${latest.name}.mp4`);
  const carryOn = shelve(projects.filter((project) => project !== latest && projectState(project) !== 'exported')).slice(0, HOME_PROJECTS);
  return <><div ref={(node) => { if (node) node.inert = Boolean(active); }} className={`studio-shell ${section === 'studio' && latest ? 'at-home' : ''}`} data-ed-theme={theme} aria-hidden={active ? true : undefined}>
    <aside className="studio-sidebar"><a href="/" className="studio-brand" aria-label="Kanaa home"><span className="brand-mark"><Play size={21} fill="currentColor"/></span><span className="brand-family"><small lang="ta">கனா</small>Kanaa<span className="brand-dot">.</span></span></a><nav>{([{ id: 'studio', label: 'Studio', Icon: LayoutDashboard }, { id: 'projects', label: 'Projects', Icon: FolderOpen }, { id: 'media', label: 'Media', Icon: ImageIcon }, { id: 'exports', label: 'Exports', Icon: ArrowDownToLine }, { id: 'agents', label: 'Agent Studio', Icon: Bot }] as const).map(({ id, label, Icon }) => <button key={id} className={section === id ? 'active' : ''} onClick={() => (id === 'exports' ? showExports('ready') : changeSection(id))}><Icon size={19}/><span>{label}</span>{id === 'exports' && activeJobs.length > 0 && <b>{activeJobs.length}</b>}</button>)}</nav><button className="sidebar-bottom" title="See what Kanaa keeps on this Mac, and clear space" onClick={() => setStorageOpen(true)}><HardDrive size={19}/><div><strong>Saved on this Mac</strong></div></button></aside>
    <main className="studio-main"><header className="studio-topbar"><strong className="topbar-title">{section === 'agents' ? 'Agent Studio' : ''}</strong><div>{activeJobs.length > 0 && <button className="job-pill" title="See exports" onClick={() => showExports('progress')}><LoaderCircle className="spin" size={14}/><b>{activeJobs[0].label}</b><em>{activeJobs[0].progress > 0 ? `${activeJobs[0].progress}%` : 'Queued'}</em>{activeJobs.length > 1 && <em>+{activeJobs.length - 1}</em>}<i style={{ width: `${activeJobs[0].progress}%` }}/></button>}<button className="icon-button studio-language" aria-label={LANGUAGE === 'ta' ? 'Switch to English' : 'தமிழுக்கு மாற்று'} title={LANGUAGE === 'ta' ? 'English' : 'தமிழ்'} onClick={() => setLanguage(LANGUAGE === 'ta' ? 'en' : 'ta')} lang={LANGUAGE === 'ta' ? 'en' : 'ta'}>{LANGUAGE === 'ta' ? 'EN' : 'த'}</button><button className="icon-button studio-theme" aria-label={`Appearance: ${themeChoice}. Change`} title={`Theme: ${themeChoice === 'system' ? 'same as this Mac' : themeChoice}`} onClick={nextTheme}>{themeChoice === 'system' ? <Monitor size={19}/> : themeChoice === 'light' ? <Sun size={19}/> : <Moon size={19}/>}</button><button className="icon-button" aria-label="Phone access" title="Use Kanaa from your phone" onClick={() => setPhoneOpen(true)}><Smartphone size={19}/></button><button className="icon-button" aria-label="AI settings" title="AI image generation settings" onClick={() => openAISettings()}><Settings2 size={19}/></button><button className="primary small" onClick={() => setNewKind('edit')}><Plus size={17}/>New video</button></div></header>
      {section === 'agents' ? <AgentStudioPanel/> : <div className="studio-content">
        {error && <div className="studio-error" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError('')}><X size={16}/></button></div>}
        {section === 'studio' && !loading && !projects.length && <><div className="welcome"><span className="eyebrow">A LITTLE IDEA. A GREAT VIDEO.</span><h1>Your story, in motion.</h1><p>Turn your clips, images, and favorite words into something worth sharing.</p></div><div className="creation-grid">
          <button className="creation-card video-card" onClick={() => setNewKind('edit')}><div className="card-overline"><span><Film size={18}/> VIDEO EDITOR</span><ArrowRight size={21}/></div><div className="clip-art" aria-hidden="true"><div className="clip-frame frame-back"/><div className="clip-frame frame-front"><div className="sun"/><div className="mountain one"/><div className="mountain two"/><span><Play size={20} fill="currentColor"/></span></div><div className="mini-timeline"><i/><i/><i/><b/></div></div><h2>Make the cut.</h2><p>Trim, transform, and give your clips a new perspective.</p><div className="card-bottom"><span>Start a video</span><span className="round-arrow"><ArrowRight size={18}/></span></div></button>
          <button className="creation-card lyric-card" onClick={() => setNewKind('lyric')}><div className="card-overline"><span><Music2 size={18}/> LYRIC VIDEO</span><Sparkles size={21}/></div><div className="lyric-art" aria-hidden="true"><div className="lyric-orbit"/><div className="lyric-words">Let the words<br/><em>move you.</em></div><div className="waveform">{Array.from({ length: 35 }, (_, i) => <i key={i} style={{ height: 5 + ((i * 13 + i * i) % 29) }}/>)}</div></div><h2>Give your song a scene.</h2><p>Sync lyrics, add your imagery, and bring every line to life.</p><div className="card-bottom"><span>Create a lyric video</span><span className="round-arrow"><ArrowRight size={18}/></span></div></button>
        </div><div className="action-tiles"><button className="action-tile" onClick={() => openMovieMaker()}><span className="tile-icon video"><Clapperboard size={20}/></span><span><strong>Clips to movie</strong><small>A day's clips, cut to a song</small></span></button><button className="action-tile" onClick={() => openSongVideo()}><span className="tile-icon lyric"><Sparkles size={20}/></span><span><strong>Song to video</strong><small>Kanaa makes the lyric video</small></span></button><Everyday media={media} created={project => { void refresh(); void open(project); }}/></div><div className="workflow-note"><CheckCircle2 size={17}/><span>Autosaved projects</span><span className="note-dot">·</span><span>Originals stay untouched</span><span className="note-dot">·</span><span>No account needed</span></div></>}
        {section === 'studio' && !loading && latest && <Hero key={latest.id} project={latest} onOpen={() => { void open(latest); }} watch={latestFilm && (() => setPreview(latestFilm))} note={<StateBadge project={latest}/>}/>}
        {section === 'studio' && loading && <div className="empty-state"><LoaderCircle className="spin"/><p>Opening your studio…</p></div>}
        {section === 'studio' && carryOn.length > 0 && <section className="shelf-home"><div className="section-heading"><div><h2>Carry on with</h2></div><button className="text-button" onClick={() => changeSection('projects')}>View all <ArrowRight size={16}/></button></div><div className="reel">{carryOn.map((project) => isCollection(project) ? <BoxedSet key={project.name} collection={project} picture={(item) => item.media_id} onOpen={() => { changeSection('projects'); setPlace({ collection: project.name, series: '' }); }}/> : <ProjectCard key={project.id} project={project} onOpen={(item) => { void open(item); }} onMenu={projectMenu}/>)}</div></section>}
        {section === 'studio' && !loading && projects.length > 0 && <div className="action-tiles">
          <button className="action-tile" onClick={() => openMovieMaker()}><span className="tile-icon video"><Clapperboard size={20}/></span><span><strong>Clips to movie</strong><small>A day's clips, cut to a song</small></span></button><button className="action-tile" onClick={() => openSongVideo()}><span className="tile-icon lyric"><Sparkles size={20}/></span><span><strong>Song to video</strong><small>Kanaa makes the lyric video</small></span></button>
          <button className="action-tile" onClick={() => setNewKind('edit')}><span className="tile-icon video"><Film size={20}/></span><span><strong>New video</strong><small>Trim and edit clips</small></span></button>
          <button className="action-tile" onClick={() => setNewKind('lyric')}><span className="tile-icon lyric"><Music2 size={20}/></span><span><strong>New lyric video</strong><small>Sync lyrics to a song</small></span></button>
          <Everyday media={media} created={project => { void refresh(); void open(project); }}/>
        </div>}
        {section === 'studio' && ready.items.length > 0 && <section className="shelf-home"><div className="section-heading"><div><h2>Ready to download</h2></div><button className="text-button" onClick={() => showExports('ready')}>View all <ArrowRight size={16}/></button></div><div className="reel">{ready.items.map((item) => <ExportTile key={item.id} item={item} onOpen={setPreview} onMenu={mediaMenu}/>)}</div></section>}
        {section === 'projects' && <ProjectsPage place={place} onPlace={(next) => { setPlace(next); toTop(); }} projects={projects} loading={loading} onOpen={(project) => { void open(project); }} onMenu={projectMenu} onExportSeveral={() => setExportManyOpen(true)} onNew={() => setNewKind('edit')}/>}
        {section === 'media' && <MediaPage index={folderIndex} folder={folder} onFolder={setFolder} version={version} selected={selectedMedia} onSelected={setSelectedMedia} onImported={imported} onOpen={setPreview} onMenu={mediaMenu} onFile={() => setBulkFiling(true)} onNewFolder={() => setCreatingFolder(true)} onManageFolder={setManagingFolder} onProblem={setError}/>}
        {section === 'exports' && <ExportsPage tab={exportsTab} onTab={setExportsTab} jobs={jobs} version={version} batchesStarted={batchesStarted} onOpen={setPreview} onOpenId={(id) => { void openOutput(id); }} onMenu={mediaMenu} onProblem={setError} onChanged={refresh}/>}
      </div>}
    </main>
    {exportManyOpen && <ExportManyDialog onClose={() => setExportManyOpen(false)} onStarted={() => { setBatchesStarted((count) => count + 1); showExports('progress'); }}/>}
    {storageOpen && <StorageDialog onClose={() => setStorageOpen(false)} onExports={() => { setStorageOpen(false); showExports('ready'); }}/>}
    {phoneOpen && <Dialog title="Phone access" onClose={() => setPhoneOpen(false)}><PhoneAccessFields/></Dialog>}
    {newKind && <NewProjectDialog kind={newKind} media={media} onClose={() => setNewKind(null)} onImported={imported} onCreated={(project) => { void refresh(); void open(project); }}/>} 
    {preview && <Theatre item={preview} onClose={() => setPreview(null)}/>}
    {editing && <Dialog title={editing.action === 'rename' ? 'Rename project' : 'Delete project?'} onClose={() => setEditing(null)}>{editing.action === 'rename' ? <label className="field-label">Project name<input aria-label="New project name" value={name} maxLength={120} onChange={(event) => setName(event.target.value)}/></label> : <p className="dialog-description">Delete “{editing.project.name}”? Its editing recipe will be removed. Imported media and finished exports will stay.</p>}<footer><button className="secondary" onClick={() => setEditing(null)}>Cancel</button><button className={editing.action === 'delete' ? 'danger' : 'primary'} disabled={saving || (editing.action === 'rename' && !name.trim())} onClick={() => { void saveProjectAction(); }}>{saving ? 'Saving…' : editing.action === 'rename' ? 'Save name' : 'Delete project'}</button></footer></Dialog>}
    {menu && <ContextMenu menu={menu} onClose={closeMenu}/>}
    {filing && <FolderDialog item={filing} folders={folders} onClose={() => setFiling(null)} onSaved={(saved) => { void refresh(); setMessage(saved ? `Moved to ${saved}` : 'Moved to Unfiled'); }}/>}
    {creatingFolder && <CreateFolderDialog onClose={() => setCreatingFolder(false)} onCreated={(created) => { void listMediaFolders().then(setFolderIndex); setFolder(created); setMessage(`Created ${created}`); }}/>}
    {managingFolder && <ManageFolderDialog folder={managingFolder} onClose={() => setManagingFolder(null)} onChanged={(next) => { if (folder === managingFolder.name) setFolder(next); void listMediaFolders().then(setFolderIndex); setMessage(next ? `Renamed folder to ${next}` : `Removed ${managingFolder.name}`); }}/>}
    {bulkFiling && <BulkFolderDialog ids={[...selectedMedia]} folders={folders} onClose={() => setBulkFiling(false)} onSaved={(saved) => { setSelectedMedia(new Set()); void refresh(); setMessage(saved ? `Moved items to ${saved}` : 'Moved items to Unfiled'); }}/>}
    {deleting && <DeleteMediaDialog item={deleting} onClose={() => setDeleting(null)} onDeleted={() => { setMessage('Deleted from Kanaa'); void refresh(); }}/>}
    {message && <div role="status" className="studio-toast"><CheckCircle2 size={17}/>{message}</div>}
  </div>{active && (active.project.kind === 'edit' ? <Editor key={active.project.id} projectId={active.project.id} projectName={active.project.name} photo={active.photo} onClose={() => { setActive(null); void refresh(); }} onOpenOutput={(id) => { void openOutput(id); }} theme={theme} themeChoice={themeChoice} nextTheme={nextTheme} setTheme={setTheme}/> : <LyricalVideoCreator key={active.project.id} projectId={active.project.id} projectName={active.project.name} photo={active.photo} onClose={() => { setActive(null); void refresh(); }} onOpenOutput={(id) => { void openOutput(id); }} onContinueInEditor={(project) => { void refresh(); void open(project); }}/>)}<TallVersionHost onOpen={(project) => { void refresh(); void open(project); }}/><AISettingsHost/><SongVideoHost onOpen={(project) => { void refresh(); void open(project); }}/><MovieHost onOpen={(project) => { void refresh(); void open(project); }} onAdded={() => { void refresh(); }}/><SeveralSongsHost onOpen={(project) => { void refresh(); void open(project); }}/><ReleasePackHost onOpen={(project) => { void refresh(); void open(project); }}/></>;
}
