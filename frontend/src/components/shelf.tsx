import { ChevronLeft, ChevronRight, Search } from 'lucide-react';
import type { ReactNode } from 'react';
import KanaaSelect from './KanaaSelect';
import './shelf.css';

export const PAGE = 24;
export const shortDate = (value: string) => new Date(value.replace(' ', 'T') + 'Z').toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
/** Two exports of one project on one day are told apart by the time. */
export const dateAndTime = (value: string) => new Date(value.replace(' ', 'T') + 'Z').toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
export const megabytes = (bytes?: number | null) => (!bytes ? '' : bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`);
export const clock = (seconds?: number | null) => `${Math.floor((seconds || 0) / 60)}:${String(Math.round(seconds || 0) % 60).padStart(2, '0')}`;

export function Tabs<T extends string>({ label, tabs, value, onChange }: { label: string; tabs: { id: T; label: string; count?: number; busy?: boolean }[]; value: T; onChange: (id: T) => void }) {
  const move = (event: React.KeyboardEvent, index: number) => {
    const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const next = (index + step + tabs.length) % tabs.length;
    onChange(tabs[next].id);
    (event.currentTarget.parentElement?.children[next] as HTMLElement | undefined)?.focus();
  };
  return <div className="shelf-tabs" role="tablist" aria-label={label}>{tabs.map((tab, index) => <button key={tab.id} role="tab" aria-selected={value === tab.id} tabIndex={value === tab.id ? 0 : -1} className={value === tab.id ? 'on' : ''} onClick={() => onChange(tab.id)} onKeyDown={(event) => move(event, index)}><span>{tab.label}</span>{tab.count !== undefined && <b className={tab.busy ? 'busy' : ''}>{tab.count}</b>}</button>)}</div>;
}

/** Which page, and the way to the others. Nothing at all when everything fits on one. */
export function Pager({ page, total, size = PAGE, onPage }: { page: number; total: number; size?: number; onPage: (page: number) => void }) {
  const pages = Math.ceil(total / size);
  if (pages < 2) return null;
  return <nav className="shelf-pager" aria-label="Pages">
    <button aria-label="Previous page" disabled={page <= 0} onClick={() => onPage(page - 1)}><ChevronLeft size={16}/></button>
    <span>{`${page * size + 1}–${Math.min(total, (page + 1) * size)} / ${total}`}</span>
    <button aria-label="Next page" disabled={page >= pages - 1} onClick={() => onPage(page + 1)}><ChevronRight size={16}/></button>
  </nav>;
}

export function SeriesSelect({ series, value, onChange }: { series: { name: string; count: number }[]; value: string; onChange: (name: string) => void }) {
  if (!series.length) return null;
  return <KanaaSelect aria-label="Series" className="shelf-series" searchable={series.length > 8} value={value} onChange={(event) => onChange(event.target.value)}>{[<option key="" value="">All series</option>, ...series.map((item) => <option key={item.name} value={item.name}>{`${item.name} (${item.count})`}</option>)]}</KanaaSelect>;
}

export const SearchBox = ({ label, value, onChange }: { label: string; value: string; onChange: (text: string) => void }) => <label className="studio-search"><Search size={17}/><input aria-label={label} placeholder={label} value={value} onChange={(event) => onChange(event.target.value)}/></label>;
export const Nothing = ({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) => <div className="empty-state">{icon}<h3>{title}</h3>{children && <div className="empty-note">{children}</div>}</div>;
