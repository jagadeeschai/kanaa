import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Circle, LoaderCircle } from 'lucide-react';
import { getBatch, stopBatch, tryBatchAgain, type Batch, type BatchItem } from '../api/batch';
import './batch.css';

const WORDS: Record<BatchItem['status'], string> = { waiting: 'Waiting', exporting: 'Exporting', copying: 'Copying and checking', done: 'Done', skipped: 'Already in the folder', failed: 'Did not finish', stopped: 'Stopped' };

/** The latest group of exports in the Exports page: how far it is, what did not finish, and carrying on. */
export default function BatchProgress({ started, onProblem, onChanged }: { started: number; onProblem: (text: string) => void; onChanged: () => void }) {
  const [batch, setBatch] = useState<Batch | null>(null);
  const [asked, setAsked] = useState(false);
  const load = useCallback(() => getBatch().then((found) => setBatch(found.batch)).catch(() => { /* The page's own requests show server errors. */ }), []);
  const running = batch?.status === 'running';
  useEffect(() => { void load(); }, [load, started]);
  useEffect(() => { if (!running) { setAsked(false); return; } const timer = setInterval(() => { void load(); }, 1500); return () => clearInterval(timer); }, [running, load]);
  const finished = batch?.items.filter((item) => item.status === 'done' || item.status === 'skipped').length ?? 0;
  // A copied video may have left this Mac: the page's own list of exports is then out of date.
  useEffect(() => { if (finished) onChanged(); }, [finished, onChanged]);
  if (!batch) return null;
  const left = batch.items.filter((item) => item.status === 'failed' || item.status === 'stopped').length;
  const part = batch.items.reduce((sum, item) => sum + (item.status === 'exporting' ? item.progress / 100 * 0.9 : item.status === 'copying' ? 0.95 : 0), finished);
  const act = (work: () => Promise<unknown>) => { work().then(load).catch((problem: Error) => onProblem(problem.message)); };
  return <section className="batch-progress" aria-label="Several exports">
    <header><div><h2>Several exports</h2><span>{`${finished} / ${batch.items.length}`}{left > 0 && !running && <> · <span>{left}</span> <span>did not finish</span></>}</span></div>
      {running ? <button className="secondary small" disabled={asked} onClick={() => { setAsked(true); act(stopBatch); }}>{asked ? 'Stopping…' : 'Stop'}</button> : left > 0 && <button className="primary small" onClick={() => act(() => tryBatchAgain(batch.id))}>Carry on</button>}</header>
    <progress max={batch.items.length} value={part}/>
    <details open={running || left > 0}><summary>Show each video</summary><ul>{batch.items.map((item) => <li key={item.id} className={item.status}>
      {item.status === 'done' || item.status === 'skipped' ? <CheckCircle2 size={16}/> : item.status === 'failed' ? <AlertTriangle size={16}/> : item.status === 'exporting' || item.status === 'copying' ? <LoaderCircle className="spin" size={16}/> : <Circle size={16}/>}
      <strong data-keep-language title={item.file ?? item.name}>{item.name}</strong><span><span>{item.status === 'skipped' ? WORDS.skipped : item.note ?? WORDS[item.status]}</span>{item.status === 'exporting' && ` ${item.progress}%`}</span></li>)}</ul></details>
  </section>;
}
