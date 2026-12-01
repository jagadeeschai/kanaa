import { useEffect, useState } from 'react';
import { Bot, ExternalLink, LoaderCircle, RotateCw } from 'lucide-react';

type Status = { available: boolean; running: boolean; url: string; reason?: string };

/** Kanaa Studio (the agent app) inside Kanaa: started with Kanaa by the backend, shown here in full. */
export default function AgentStudioPanel() {
  const [status, setStatus] = useState<Status | null>(null);
  const [starting, setStarting] = useState(false);
  const check = () => fetch('/api/agent-studio').then((r) => r.json()).then(setStatus).catch(() => setStatus({ available: false, running: false, url: '', reason: 'Kanaa could not check for Kanaa Studio.' }));
  useEffect(() => { void check(); }, []);
  const start = () => { setStarting(true); fetch('/api/agent-studio/start', { method: 'POST' }).then((r) => r.json()).then(setStatus).finally(() => setStarting(false)); };
  if (status?.running) {
    // Shown inside Kanaa: its own navigation becomes a slim tab row, and it follows Kanaa's theme and language.
    const theme = document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
    const src = `${status.url}/?embed=1&theme=${theme}&lang=${document.documentElement.lang === 'ta' ? 'ta' : 'en'}`;
    return (
      <div className="agent-studio">
        <iframe key={src} className="agent-studio-frame" src={src} title="Kanaa Studio" />
        <a className="agent-studio-out" href={status.url} target="_blank" rel="noreferrer" title="Open in the browser"><ExternalLink size={14}/></a>
      </div>
    );
  }
  return (
    <div className="studio-content">
      <div className="empty-state agent-studio-empty">
        <span className="empty-icon">{status ? <Bot size={26}/> : <LoaderCircle className="spin" size={26}/>}</span>
        <h3>Agent Studio</h3>
        <p>{!status ? 'Looking for Kanaa Studio…' : status.reason ?? 'AI agents that plan, make and check lyric videos and lessons with Kanaa. It starts with Kanaa.'}</p>
        {status?.available && <button className="primary small" disabled={starting} onClick={start}>{starting ? <LoaderCircle className="spin" size={15}/> : <RotateCw size={15}/>}Start Agent Studio</button>}
      </div>
    </div>
  );
}
