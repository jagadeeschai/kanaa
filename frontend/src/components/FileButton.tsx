/** Choosing a file, everywhere in Kanaa: a button, or (with `about`) a wide place that also takes a dropped file. The browser's own file control never shows. */
import { useState, type ReactNode } from 'react';
import { Upload } from 'lucide-react';
import './file-button.css';

export default function FileButton({ label, about, name, accept, icon, disabled, chosen, onFile, onFiles }: {
  label: string; about?: ReactNode; /** What a screen reader calls it, when that is not the label. */ name?: string; accept?: string;
  icon?: ReactNode; disabled?: boolean; /** A file is already chosen. */ chosen?: boolean; onFile?: (file: File) => void; /** In place of onFile, where several can be chosen or dropped together. */ onFiles?: (files: File[]) => void;
}) {
  const [over, setOver] = useState(false);
  const wide = about !== undefined;
  const take = (list: FileList | null) => { const files = [...list ?? []]; if (!files.length) return; if (onFiles) onFiles(files); else onFile?.(files[0]); };
  return <label className={`file-button ${wide ? 'wide' : ''} ${over ? 'over' : ''} ${chosen ? 'chosen' : ''} ${disabled ? 'off' : ''}`}
    onDragOver={(event) => { if (!wide || disabled) return; event.preventDefault(); event.stopPropagation(); setOver(true); }} onDragLeave={() => setOver(false)}
    onDrop={(event) => { if (!wide || disabled) return; event.preventDefault(); event.stopPropagation(); setOver(false); take(event.dataTransfer.files); }}>
    <input type="file" aria-label={name ?? label} accept={accept} disabled={disabled} multiple={Boolean(onFiles)} onChange={(event) => { take(event.target.files); event.target.value = ''; }}/>
    <i aria-hidden="true">{icon ?? <Upload size={wide ? 18 : 15}/>}</i><span><b>{label}</b>{wide && <small>{about}</small>}</span>
  </label>;
}
