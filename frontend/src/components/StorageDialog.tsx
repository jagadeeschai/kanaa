import { useEffect, useState } from 'react';
import { LoaderCircle } from 'lucide-react';
import { clearStorage, getStorage, setStorageLimit, size, type Storage } from '../api/batch';
import Dialog from './Dialog';
import KanaaSelect from './KanaaSelect';
import './batch.css';

/** What Kanaa keeps on this Mac, and clearing the parts that cost nothing to lose. */
export default function StorageDialog({ onClose, onExports }: { onClose: () => void; onExports: () => void }) {
  const [state, setState] = useState<Storage | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [freed, setFreed] = useState<number | null>(null);
  const run = (work: () => Promise<Storage>) => { setBusy(true); setProblem(''); setFreed(null); work().then(setState).catch((error: Error) => setProblem(error.message)).finally(() => setBusy(false)); };
  useEffect(() => run(getStorage), []);
  const clear = (kind: 'redrawn' | 'unused') => run(async () => { const next = await clearStorage([kind]); setFreed(next.freed); return next; });
  return <Dialog title="Storage" className="storage-dialog" onClose={onClose}>
    {!state ? <p className="muted">{problem || 'Checking…'}</p> : <>
      <p className="storage-free"><b>{size(state.free)}</b> <span>free on this Mac</span></p>
      <h3>Safe to clear</h3>
      <div className="storage-row"><div><strong>Title pictures and previews</strong><small>Kanaa draws them again when it needs them. The first preview may take a little longer.</small></div><b>{size(state.redrawn)}</b><button className="secondary small" aria-label="Clear title pictures and previews" disabled={busy || !state.redrawn} onClick={() => clear('redrawn')}>Clear</button></div>
      <div className="storage-row"><div><strong>Leftovers of deleted media</strong><small>Editing copies of clips and songs no longer in Kanaa.</small></div><b>{size(state.unused)}</b><button className="secondary small" aria-label="Clear leftovers of deleted media" disabled={busy || !state.unused} onClick={() => clear('unused')}>Clear</button></div>
      <label className="storage-row"><div><strong>Keep title pictures under</strong><small>The oldest go by themselves.</small></div><KanaaSelect aria-label="Keep title pictures under" disabled={busy} value={String(state.limit_gb)} onChange={(event) => { const gigabytes = Number(event.target.value); run(() => setStorageLimit(gigabytes)); }}>{state.limits_gb.map((limit) => <option key={limit} value={String(limit)}>{`${limit} GB`}</option>)}</KanaaSelect></label>
      <h3>Kept</h3>
      <div className="storage-row"><div><strong>Cut-outs and editing copies</strong><small>Slow to make again, and your projects use them.</small></div><b>{size(state.prepared)}</b></div>
      <div className="storage-row"><div><strong>Your media</strong></div><b>{size(state.media)}</b></div>
      <div className="storage-row"><div><strong>Songs and voices</strong></div><b>{size(state.sounds)}</b></div>
      <div className="storage-row"><div><strong>Exported videos</strong></div><b>{size(state.exports)}</b><button className="secondary small" onClick={onExports}>Open</button></div>
      {freed !== null && <p className="storage-freed" role="status"><b>{size(freed)}</b> <span>cleared</span></p>}
      {problem && <p className="phone-warning" role="alert">{problem}</p>}
      {busy && <LoaderCircle className="spin" size={16} aria-label="Working"/>}
    </>}
  </Dialog>;
}
