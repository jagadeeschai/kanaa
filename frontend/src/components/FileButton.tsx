/** Choosing a file, everywhere in Kanaa: a button, or (with `about`) a wide place that also takes a dropped file. The browser's own file control never shows. */
import { useState, type ReactNode } from 'react';
import { Upload } from 'lucide-react';
import './file-button.css';

export default function FileButton({ label, about, name, accept, icon, disabled, chosen, onFile }: {
  label: string; about?: ReactNode; /** What a screen reader calls it, when that is not the label. */ name?: string; accept?: string;
  icon?: ReactNode; disabled?: boolean; /** A file is already chosen. */ chosen?: boolean; onFile: (file: File) => void;
}) {
  const [over, setOver] = useState(false);
  const wide = about !== undefined;
  return <label className={`file-button ${wide ? 'wide' : ''} ${over ? 'over' : ''} ${chosen ? 'chosen' : ''} ${disabled ? 'off' : ''}`}
    onDragOver={(event) => { if (!wide || disabled) return; event.preventDefault(); event.stopPropagation(); setOver(true); }} onDragLeave={() => setOver(false)}
    onDrop={(event) => { if (!wide || disabled) return; event.preventDefault(); event.stopPropagation(); setOver(false); const file = event.dataTransfer.files[0]; if (file) onFile(file); }}>
    <input type="file" aria-label={name ?? label} accept={accept} disabled={disabled} onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ''; if (file) onFile(file); }}/>
    <i aria-hidden="true">{icon ?? <Upload size={wide ? 18 : 15}/>}</i><span><b>{label}</b>{wide && <small>{about}</small>}</span>
  </label>;
}
