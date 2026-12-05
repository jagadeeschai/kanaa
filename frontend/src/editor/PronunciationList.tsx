import { useEffect, useState } from 'react';
import { t } from '../i18n';

type Said = { changed: Record<string, string> };

/** How the voice will say the script's technical words (pronunciation.py): ACCOUNTADMIN as "account admin", SQL as
 * "sequel". Each can be changed; the change holds for every narration from now on. Free: no speech is made. */
export default function PronunciationList({ script, onChange }: { script: string; onChange: () => void }) {
  const [changed, setChanged] = useState<Record<string, string>>({}), [editing, setEditing] = useState<string | null>(null), [say, setSay] = useState('');
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (!script.trim()) { setChanged({}); return; }
    const timer = window.setTimeout(() => {
      fetch('/api/voice/spoken', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ script }) })
        .then((response) => (response.ok ? response.json() as Promise<Said> : { changed: {} })).then((result) => setChanged(result.changed)).catch(() => setChanged({}));
    }, 500);
    return () => window.clearTimeout(timer);
  }, [script, version]);
  const save = async (term: string, value: string | null) => {
    await fetch('/api/voice/pronunciations', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ term, say: value }) });
    setEditing(null); setVersion((n) => n + 1); onChange();
  };
  const words = Object.entries(changed);
  if (!words.length) return null;
  return <details className="ed-pronounce" data-keep-panel>
    <summary>{t('How technical words are said')} · {words.length}</summary>
    <ul>{words.map(([written, said]) => <li key={written}>
      <b>{written}</b> → {editing === written
        ? <><input aria-label={`${t('Say')} ${written}`} value={say} maxLength={120} onChange={(event) => setSay(event.target.value)}/>
          <button className="ed-button" disabled={!say.trim()} onClick={() => void save(written, say)}>{t('Save')}</button>
          <button className="ed-button" onClick={() => void save(written, null)}>{t('Reset')}</button></>
        : <button className="ed-link" onClick={() => { setEditing(written); setSay(said); }} aria-label={`${t('Change how this is said')}: ${written} → ${said}`}>{said}</button>}
    </li>)}</ul>
  </details>;
}
