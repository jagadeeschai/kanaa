import { useEffect, useMemo, useState } from 'react';
import { FolderOpen, HardDrive, LoaderCircle, Search } from 'lucide-react';
import { chooseBatchFolder, getBatchChoices, size, startBatch, type BatchChoice, type BatchFolder } from '../api/batch';
import Dialog from './Dialog';
import './batch.css';

const OTHERS = 'Other videos';

/** Tick projects (a whole series at once), choose where they go, and Kanaa exports them one after another. */
export default function ExportManyDialog({ onClose, onStarted }: { onClose: () => void; onStarted: () => void }) {
  const [projects, setProjects] = useState<BatchChoice[] | null>(null);
  const [folder, setFolder] = useState<BatchFolder | null>(null);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [clearLocal, setClearLocal] = useState(false);
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const load = (place?: string | null) => getBatchChoices(place).then((found) => { setProjects(found.projects); setFolder(found.folder); });
  useEffect(() => { load().catch((error: Error) => setProblem(error.message)); }, []);

  const groups = useMemo(() => {
    const found = new Map<string, BatchChoice[]>();
    for (const project of projects ?? []) {
      if (!project.name.toLowerCase().includes(search.trim().toLowerCase())) continue;
      const name = project.series ?? OTHERS;
      found.set(name, [...(found.get(name) ?? []), project]);
    }
    return [...found].sort(([a], [b]) => Number(a === OTHERS) - Number(b === OTHERS)).map(([name, items]) => ({ name, items: name === OTHERS ? items : [...items].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true })) }));
  }, [projects, search]);
  // A video already in the folder can be ticked, and is then passed over; a series' own box leaves it alone.
  const wanted = (items: BatchChoice[]) => items.filter((item) => !item.saved);
  const toggle = (items: BatchChoice[], on: boolean) => setPicked((current) => { const next = new Set(current); for (const item of items) { if (on) next.add(item.id); else next.delete(item.id); } return next; });
  const run = (work: () => Promise<unknown>) => { setBusy(true); setProblem(''); work().catch((error: Error) => setProblem(error.message)).finally(() => setBusy(false)); };
  const choose = () => run(async () => { const { folder: next } = await chooseBatchFolder(); if (next) await load(next.path); });
  const ready = folder !== null && !folder.problem;
  const start = () => run(async () => { await startBatch((projects ?? []).filter((project) => picked.has(project.id)).map((project) => project.id).reverse(), ready ? folder.path : null, ready && clearLocal); onStarted(); onClose(); });

  return <Dialog title="Export several videos" wide className="export-many" onClose={onClose}>
    {!projects ? <p className="muted">{problem || 'Checking…'}</p> : <>
      <label className="studio-search"><Search size={16}/><input aria-label="Search projects" placeholder="Search projects" value={search} onChange={(event) => setSearch(event.target.value)}/></label>
      <div className="batch-choices">{groups.map(({ name, items }) => {
        const left = wanted(items), chosen = left.filter((item) => picked.has(item.id)).length;
        return <details key={name} open={Boolean(search) || groups.length < 4}>
          <summary><input type="checkbox" aria-label={`Choose all of ${name}`} disabled={!left.length} checked={left.length > 0 && chosen === left.length} ref={(box) => { if (box) box.indeterminate = chosen > 0 && chosen < left.length; }} onClick={(event) => event.stopPropagation()} onChange={(event) => toggle(left, event.target.checked)}/><b data-keep-language={name === OTHERS ? undefined : true}>{name}</b><small>{chosen ? `${chosen} / ${items.length}` : left.length ? items.length : <span>All in the folder</span>}</small></summary>
          {items.map((item) => <label key={item.id}><input type="checkbox" checked={picked.has(item.id)} onChange={(event) => toggle([item], event.target.checked)}/><span data-keep-language>{item.name}</span>{item.saved && <em>In the folder</em>}</label>)}
        </details>;
      })}{!groups.length && <p className="muted">No matching projects</p>}</div>
      <div className="batch-place"><HardDrive size={18}/><div>{folder ? <><strong data-keep-language title={folder.path}>{folder.path.replace(/^\/(Volumes\/)?/, '').split('/').join(' › ')}</strong><small>{folder.problem ?? `${size(folder.free ?? 0)} free`}</small></> : <><strong>Only in Kanaa</strong><small>Choose a folder to keep copies on a drive as well.</small></>}</div>
        {folder && <button className="secondary small" disabled={busy} onClick={() => run(() => load(null))}>Only in Kanaa</button>}<button className="secondary small" disabled={busy} onClick={choose}><FolderOpen size={15}/>Choose folder…</button></div>
      <label className="batch-clear"><input type="checkbox" disabled={!ready} checked={ready && clearLocal} onChange={(event) => setClearLocal(event.target.checked)}/><span><b>Then delete the export from this Mac</b><small>Only after the copy in the folder is read back and matches. Your projects stay.</small></span></label>
      {problem && <p className="phone-warning" role="alert">{problem}</p>}
      <footer><span className="muted">{picked.size ? `${picked.size} chosen` : 'Nothing chosen yet'}</span><button className="primary" disabled={busy || !picked.size || Boolean(folder?.problem)} onClick={start}>{busy && <LoaderCircle className="spin" size={15}/>}Export</button></footer>
    </>}
  </Dialog>;
}
