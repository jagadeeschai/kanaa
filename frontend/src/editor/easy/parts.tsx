/** The pieces the simple panels for words and pictures are made of. */
import { useEffect, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { ez } from './easy-words';

const SAID_MS = 4500;

export function Seg<T extends string>({ label, options, value, onPick }: { label: string; options: [T, string][]; value: T | null; onPick: (value: T) => void }) {
  return <div className="ez-seg" role="group" aria-label={ez(label)}>{options.map(([id, name]) => <button key={id} className={value === id ? 'on' : ''} aria-pressed={value === id} onClick={() => onPick(id)}>{ez(name)}</button>)}</div>;
}

export function Switch({ label, note, on, onChange }: { label: string; note?: string; on: boolean; onChange: (on: boolean) => void }) {
  return <label className="ez-switch"><span>{ez(label)}{note && <small>{ez(note)}</small>}</span><input type="checkbox" role="switch" checked={on} onChange={(event) => onChange(event.target.checked)}/><i aria-hidden="true"/></label>;
}

export const Part = ({ title, now, children }: { title: string; now?: string | null; children: ReactNode }) => <section className="ez-part"><h3>{ez(title)}{now && <span>{ez(now)}</span>}</h3>{children}</section>;

/** What the last choice did, for a few seconds. */
export function useSaid() {
  const [said, setSaid] = useState<string | null>(null);
  useEffect(() => { if (!said) return; const timer = window.setTimeout(() => setSaid(null), SAID_MS); return () => window.clearTimeout(timer); }, [said]);
  return [said, setSaid] as const;
}

/** It shows over the picture, with Undo; `onUndo` is left out when nothing changed. */
export function Said({ said, onUndo }: { said: string | null; onUndo?: () => void }) {
  const stage = document.querySelector('.ed-stage');
  return said && stage ? createPortal(<div className="ez-said" role="status">{said}{onUndo && <button onClick={onUndo}>{ez('Undo')}</button>}</div>, stage) : null;
}
