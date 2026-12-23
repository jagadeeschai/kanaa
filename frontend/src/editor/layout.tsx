import { Children, createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { LANGUAGE, searchText, t } from '../i18n';
import { ChevronRight, Info, Search, X, type LucideIcon } from 'lucide-react';

export type ThemeChoice = 'system' | 'light' | 'dark';
const THEME_KEY = 'wa.editorTheme';
const LAYOUT_KEY = 'wa.editorLayout';
const STEP = 16;

const read = (key: string) => { try { return localStorage.getItem(key); } catch { return null; } };
const write = (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* A private window keeps it for this visit only. */ } };

const systemIsDark = () => window.matchMedia('(prefers-color-scheme: dark)').matches;

/** One theme for the whole app. Set on <html>, which the lyric editor's styles already follow. */
export function useAppTheme() {
  const [choice, setChoice] = useState<ThemeChoice>(() => { const saved = read(THEME_KEY); return saved === 'light' || saved === 'dark' ? saved : 'system'; });
  const [dark, setDark] = useState(systemIsDark);
  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const update = () => setDark(media.matches);
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  const next = () => { const value = choice === 'system' ? 'light' : choice === 'light' ? 'dark' : 'system'; setChoice(value); write(THEME_KEY, value); };
  const theme = choice === 'system' ? (dark ? 'dark' : 'light') : choice;
  useLayoutEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  const set = (value: ThemeChoice) => { setChoice(value); write(THEME_KEY, value); };
  return { choice, next, set, theme };
}

/** `simple` hides rarely used controls (keyframes, More sections, Pro-only groups) for an easier editor. */
export type Layout = { media: number; inspector: number; timeline: number; mediaOpen: boolean; inspectorOpen: boolean; simple: boolean; hideTop?: boolean; pacingStrip?: boolean; wideInspector?: boolean };
export const DEFAULT_LAYOUT: Layout = { media: 240, inspector: 280, timeline: 230, mediaOpen: true, inspectorOpen: true, simple: false, wideInspector: false };
export const LIMITS = { media: [180, 360], inspector: [240, 420], timeline: [128, 620] } as const;

export function useEditorLayout() {
  const [layout, setLayout] = useState<Layout>(() => {
    try { return { ...DEFAULT_LAYOUT, ...JSON.parse(read(LAYOUT_KEY) ?? '{}') }; } catch { return DEFAULT_LAYOUT; }
  });
  const update = useCallback((changes: Partial<Layout>) => setLayout((current) => { const next = { ...current, ...changes }; write(LAYOUT_KEY, JSON.stringify(next)); return next; }), []);
  const reset = useCallback(() => setLayout((current) => { const next = { ...DEFAULT_LAYOUT, simple: current.simple }; write(LAYOUT_KEY, JSON.stringify(next)); return next; }), []);
  return { layout, update, reset };
}

/** A drag handle between panels. `sign` is -1 when dragging toward the start makes the panel larger. */
export function Splitter({ label, axis, value, min, max, sign, onChange, onReset }: { label: string; axis: 'x' | 'y'; value: number; min: number; max: number; sign: 1 | -1; onChange: (value: number) => void; onReset: () => void }) {
  const drag = useRef<{ from: number; value: number } | null>(null);
  const limit = (next: number) => Math.round(Math.max(min, Math.min(max, next)));
  const at = (event: React.PointerEvent) => (axis === 'x' ? event.clientX : event.clientY);
  return <div className={`ed-split ${axis}`} role="separator" aria-orientation={axis === 'x' ? 'vertical' : 'horizontal'} aria-label={label} aria-valuenow={value} aria-valuemin={min} aria-valuemax={max} tabIndex={0} title="Drag to resize. Double-click to reset."
    onDoubleClick={onReset}
    onPointerDown={(event) => { if (event.button !== 0) return; event.preventDefault(); event.currentTarget.setPointerCapture(event.pointerId); drag.current = { from: at(event), value }; }}
    onPointerMove={(event) => { if (drag.current) onChange(limit(drag.current.value + (at(event) - drag.current.from) * sign)); }}
    onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}
    onKeyDown={(event) => {
      const grow = axis === 'x' ? (sign === 1 ? 'ArrowRight' : 'ArrowLeft') : (sign === 1 ? 'ArrowDown' : 'ArrowUp');
      const shrink = axis === 'x' ? (sign === 1 ? 'ArrowLeft' : 'ArrowRight') : (sign === 1 ? 'ArrowUp' : 'ArrowDown');
      if (event.key === grow) onChange(limit(value + STEP));
      else if (event.key === shrink) onChange(limit(value - STEP));
      else if (event.key === 'Home') onChange(min);
      else if (event.key === 'End') onChange(max);
      else return;
      event.preventDefault();
    }}/>;
}

/** Sections outside a panel remember whether they were open until the page reloads. */
const opened = new Map<string, boolean>();
/** In a panel one section is open at a time on each tab, so a panel is a short list, never a long page. null: all closed by hand. */
const chosen = new Map<string, string | null>();

/** Opens the guide at an article. Set by the editor; panels call it from their ⓘ buttons. */
/** True in Simple mode: Pro-only groups, More sections and keyframes are hidden. */
export const SimpleContext = createContext(false);
export const HelpContext = createContext<(article: string) => void>(() => {});

/** Which tab of a settings panel shows, and what's being searched for. Groups read it to decide whether they show. */
type PanelState = { tab: string; query: string; open: string | null; choose: (title: string | null) => void; join: (title: string, element: HTMLElement, startOpen: boolean) => () => void };
const PanelContext = createContext<PanelState | null>(null);
export type PanelTab = { id: string; label: string; /** A shorter name for under the icon, when the full one doesn't fit. */ short?: string; Icon: LucideIcon; changed?: boolean };
const lastTab = new Map<string, string>();
const OPEN_TAB = 'ed-open-panel-tab';
/** Shows `tab` in panel `panel` (now if it is open, or when it next opens). */
export function openPanelTab(panel: string, tab: string) {
  lastTab.set(panel, tab);
  window.dispatchEvent(new CustomEvent(OPEN_TAB, { detail: { panel, tab } }));
}

/** The right-hand settings panel folds to its icon rail. Provided by the editor around the workspace. */
export const RailContext = createContext<{ folded: boolean; setOpen: (open: boolean) => void; tools?: ReactNode }>({ folded: false, setOpen: () => {} });

/**
 * A gentle settings panel: its tabs become a slim icon rail on the panel's right edge, like the left media rail.
 * Clicking the open tab's icon folds the panel to the rail; clicking any icon on the folded rail unfolds it.
 * The search box and every group behave exactly as before.
 */
/** Set while the settings panel shows a whole layer: only groups a layer can style are shown. */
export const LayerModeContext = createContext(false);
const LAYER_TABS = new Set(['style', 'design', 'motion', 'frame', 'look', 'effects', 'sound']);
const LAYER_GROUPS = new Set(['Font', 'Position', 'Inside the letters', 'Add an effect', 'Text', 'Karaoke', 'Layout and look', 'Subtitle', 'Simple animation', 'Moves', 'Keyframes', 'Frame', 'Colour', 'Colour splash', 'Dreamy glow', 'Old film', 'Signal damage', 'Lens surface', 'Mirror and kaleidoscope', 'Duotone and split-tone', 'Tilt-shift', 'Beat pulse', 'Echo trail', 'Zoom blur', 'Animation', 'Moves', 'Speed and sound']);

/** The name under a rail icon. The button keeps its own full label for screen readers. */
export function RailName({ children }: { children: string }) { return <small className="ed-rail-name" aria-hidden="true">{(LANGUAGE === 'ta' && RAIL_TAMIL[children]) || t(children)}</small>; }
/** Tamil names too long for the rail, said shorter there. */
const RAIL_TAMIL: Record<string, string> = { Themes: 'கருப்பொருள்', 'Ask AI': 'AI உதவி' };

const NAMED_BUTTON = 43, ICON_BUTTON = 34, RAIL_MARGINS = 60;  // px: a button and the gap; the rail's padding and dividers.

/** An icon rail. When it is too short for every name, it shows the icons alone, which keep their hover tips;
 *  shorter still, smaller ones, so Export never slides off the panel. */
export function Rail({ side, label, children }: { side?: 'right'; label: string; children: ReactNode }) {
  const rail = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState<'' | 'short' | 'short tight'>('');
  useEffect(() => {
    const box = rail.current;
    if (!box || typeof ResizeObserver === 'undefined') return;
    // On a narrow window the page scrolls and a rail is as tall as it needs.
    const measure = () => {
      const count = box.querySelectorAll('.ed-rail-name').length, room = window.innerWidth > 900 ? box.clientHeight - RAIL_MARGINS : Infinity;
      setFit(room >= count * NAMED_BUTTON ? '' : room >= count * ICON_BUTTON ? 'short' : 'short tight');
    };
    const sizes = new ResizeObserver(measure), buttons = new MutationObserver(measure);
    sizes.observe(box);
    buttons.observe(box, { childList: true });  // Another kind of clip has other tabs.
    measure();
    return () => { sizes.disconnect(); buttons.disconnect(); };
  }, []);
  return <div ref={rail} className={`ed-rail-tabs ${side ?? ''} ${fit}`} role="group" aria-label={label}>{children}</div>;
}

/** Both icon rails' width; the panels beside them are widened by what the names added (they were 44 px). */
export const RAIL_WIDTH = 62;
export const RAIL_EXTRA = RAIL_WIDTH - 44;

export function Panel({ id, tabs: allTabs, header, children }: { id: string; tabs: PanelTab[]; header?: ReactNode; children: ReactNode }) {
  // A whole layer shows only the tabs a layer can style.
  const layerMode = useContext(LayerModeContext);
  const tabs = layerMode ? allTabs.filter((item) => LAYER_TABS.has(item.id)) : allTabs;
  const remembered = lastTab.get(id);
  const [tab, setTab] = useState(remembered && tabs.some((item) => item.id === remembered) ? remembered : tabs[0]?.id ?? '');
  const [query, setQuery] = useState('');
  const rail = useContext(RailContext);
  const folded = rail.folded;
  const shown = tabs.some((item) => item.id === tab) ? tab : tabs[0]?.id ?? '';
  const pick = (next: string) => { lastTab.set(id, next); setTab(next); setQuery(''); };
  useEffect(() => {
    const open = (event: Event) => { const { panel, tab: next } = (event as CustomEvent<{ panel: string; tab: string }>).detail; if (panel === id) { setTab(next); setQuery(''); } };
    window.addEventListener(OPEN_TAB, open);
    return () => window.removeEventListener(OPEN_TAB, open);
  }, [id]);
  const simple = useContext(SimpleContext);
  // Which section is open: the one chosen on this tab, or else the first that starts open.
  const sections = useRef(new Map<string, { element: HTMLElement; startOpen: boolean }>());
  const [open, setOpen] = useState<string | null>(null);
  const place = useRef('');
  place.current = `${id}/${shown}`;
  const settle = useCallback(() => {
    const picked = chosen.get(place.current);
    if (picked === null || (picked && sections.current.has(picked))) { setOpen(picked); return; }
    const first = [...sections.current].filter(([, section]) => section.startOpen)
      .sort(([, a], [, b]) => (a.element.compareDocumentPosition(b.element) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1))[0];
    setOpen(first?.[0] ?? null);
  }, []);
  const choose = useCallback((title: string | null) => { chosen.set(place.current, title); settle(); }, [settle]);
  const join = useCallback((title: string, element: HTMLElement, startOpen: boolean) => {
    sections.current.set(title, { element, startOpen }); settle();
    return () => { sections.current.delete(title); settle(); };
  }, [settle]);
  useLayoutEffect(settle, [settle, shown, id]);
  return <PanelContext.Provider value={{ tab: shown, query: query.trim().toLowerCase(), open, choose, join }}>
    <div className="ed-panel-rail-host">
      {!folded && <div className="ed-panel-main">
        {!simple && <div className="ed-find-row"><label className="ed-find"><Search size={13}/><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t('Find a setting…')} aria-label={t('Find a setting')}/>{query && <button className="ed-icon small" aria-label="Clear search" onClick={() => setQuery('')}><X size={12}/></button>}</label></div>}
        {header}
        <div className="ed-panel-body">{children}</div>
        {query && <p className="ed-tip ed-find-none">{t('Matching “{query}”.', { query })} <button className="ed-link" onClick={() => setQuery('')}>{t('Show all')}</button></p>}
      </div>}
      <Rail side="right" label="Settings sections">{tabs.map(({ id: key, label, short, Icon, changed }) => {
        const active = !folded && shown === key;
        return <button key={key} className={active ? 'on' : ''} aria-pressed={active} aria-label={t(label)} data-tip={t(label)}
          onClick={() => { if (active) rail.setOpen(false); else { if (folded) rail.setOpen(true); pick(key); } }}>
          <Icon size={17}/><RailName>{short ?? label}</RailName>{changed && <i className="ed-rail-dot" title="Has changes"/>}
        </button>;
      })}{rail.tools}</Rail>
    </div>
  </PanelContext.Provider>;
}

/**
 * A section of settings. In a Panel it shows on its own tab, or when its title or keywords match the search (then open).
 * `tip` is one plain sentence under the title; `help` opens the guide's article on it.
 */
/** A small heading between groups on one tab, hidden on other tabs and while searching. */
export function TabHeading({ tab, children }: { tab: string; children: ReactNode }) {
  const panel = useContext(PanelContext);
  if (panel && (panel.query || panel.tab !== tab)) return null;
  return <h4 className="ed-tab-heading">{children}</h4>;
}

/** Where a section keeps its help, so a Hint deep inside can put its words there. */
const HelpSlot = createContext<{ element: HTMLElement | null; join: () => () => void } | null>(null);

/**
 * Words that explain a section. They wait behind its ⓘ and open in place under the heading, never floating over the controls.
 * Progress, problems and results are messages, not help: show those as they are.
 */
export function Hint({ children }: { children: ReactNode }) {
  const slot = useContext(HelpSlot);
  const join = slot?.join;
  useEffect(() => join?.(), [join]);
  if (!slot) return <p className="ed-tip">{children}</p>;
  return slot.element ? createPortal(<p>{children}</p>, slot.element) : null;
}

/** A heading or one control with its own ⓘ, which opens the explanation beneath it. */
export function InfoRow({ info, children }: { info: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return <div className={`ed-info-row ${open ? 'open' : ''}`}>
    <div>{children}<button type="button" className={`ed-icon small ed-help-button ${open ? 'on' : ''}`} aria-expanded={open} aria-label={t('What this does')} onClick={() => setOpen(!open)}><Info size={13}/></button></div>
    {open && <div className="ed-info"><p>{info}</p></div>}
  </div>;
}
export const InfoHead = ({ info, children }: { info: ReactNode; children: ReactNode }) => <InfoRow info={info}><h3 className="ed-sub">{children}</h3></InfoRow>;

/** The same for a whole list or tab without a heading of its own: one quiet line that opens. */
export function InfoLine({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return <div className="ed-info-line"><button type="button" aria-expanded={open} onClick={() => setOpen(!open)}><Info size={13}/>{t('How this works')}</button>{open && <div className="ed-info"><p>{children}</p></div>}</div>;
}

/** The first few of a long set of tiles, always with the chosen one, and a button for the rest. */
export function useShort<T>(items: T[], isChosen: (item: T) => boolean, room = 6): { shown: T[]; more: ReactNode } {
  const [all, setAll] = useState(false);
  if (items.length <= room + 1) return { shown: items, more: null };
  const picked = items.filter(isChosen);
  const few = new Set([...picked, ...items.filter((item) => !picked.includes(item)).slice(0, Math.max(0, room - picked.length))]);
  const shown = all ? items : items.filter((item) => few.has(item));
  return { shown, more: <button type="button" className="ed-show-all" aria-expanded={all} onClick={() => setAll(!all)}>{all ? t('Show fewer') : t('Show all {count}', { count: items.length })}</button> };
}

export function Group({ title, startOpen = false, changed = false, tab, keywords = '', tip, help, pro = false, onlyWhen, summary, children }: { title: string; startOpen?: boolean; changed?: boolean; tab?: string; keywords?: string; tip?: string; help?: string; pro?: boolean; /** false: hidden until in use (an effect not on this clip); a search still finds it. */ onlyWhen?: boolean; /** A one-line look at the values, shown in the heading. */ summary?: ReactNode; children: ReactNode }) {
  const panel = useContext(PanelContext);
  const openHelp = useContext(HelpContext);
  const simple = useContext(SimpleContext);
  const layerMode = useContext(LayerModeContext);
  const [alone, setAlone] = useState(opened.get(title) ?? startOpen);
  const [element, setElement] = useState<HTMLElement | null>(null);
  const [helping, setHelping] = useState(false);
  const [helpBox, setHelpBox] = useState<HTMLElement | null>(null);
  const [hints, setHints] = useState(0);
  const wasShowing = useRef(false);
  const joinHelp = useCallback(() => { setHints((count) => count + 1); return () => setHints((count) => count - 1); }, []);
  const slot = useMemo(() => ({ element: helpBox, join: joinHelp }), [helpBox, joinHelp]);
  const join = panel?.join;
  useLayoutEffect(() => (element && join ? join(title, element, startOpen) : undefined), [element, join, title, startOpen]);
  // An effect just added (onlyWhen turning true) opens, so its controls are there at once.
  const was = useRef(onlyWhen);
  const choose = panel?.choose;
  useEffect(() => {
    if (onlyWhen && was.current === false) { if (choose) choose(title); else setAlone(true); }
    was.current = onlyWhen;
  }, [onlyWhen, title, choose]);
  if (layerMode && !LAYER_GROUPS.has(title)) return null;
  // A Pro group already in use stays visible, so the easy editor never hides a setting that is changing the video.
  if (simple && pro && !changed) return null;
  const matches = panel?.query ? `${searchText(title)} ${keywords} ${tip ? searchText(tip) : ''}`.toLowerCase().includes(panel.query) : null;
  if (panel && (matches === false || (matches === null && tab && tab !== panel.tab))) return null;
  if (onlyWhen === false && !matches) return null;
  const showing = (panel ? panel.open === title : alone) || Boolean(matches);
  // Its help folds away with it.
  if (helping && wasShowing.current && !showing) setHelping(false);
  wasShowing.current = showing;
  const toggle = () => {
    if (!panel) { opened.set(title, !alone); setAlone(!alone); return; }
    panel.choose(showing ? null : title);
    // The section above may have closed and pulled this one up out of view.
    if (!showing) requestAnimationFrame(() => element?.scrollIntoView?.({ block: 'nearest' }));
  };
  const words = Boolean(tip) || (showing && hints > 0);
  return <section ref={setElement} className={`ed-group ${showing ? 'open' : ''}`}>
    <div className="ed-group-top">
      <button className="ed-group-head" aria-expanded={showing} onClick={toggle}><ChevronRight size={14}/><span>{t(title)}</span>{summary && <small className="ed-group-summary">{summary}</small>}{changed && <i title="Changed from the default"/>}</button>
      {(help || words) && <button className={`ed-icon small ed-help-button ${helping ? 'on' : ''}`} aria-expanded={words ? helping : undefined} aria-label={`${t(words ? 'What this does' : 'Learn more')}: ${t(title)}`}
        onClick={() => { if (words) setHelping(!helping); else openHelp(help!); }}><Info size={13}/></button>}
    </div>
    <div className="ed-info" hidden={!helping || !words}>
      {tip && <p>{t(tip)}</p>}
      <div ref={setHelpBox}/>
      {help && <button type="button" className="ed-link" onClick={() => openHelp(help)}>{t('Open the guide')}</button>}
    </div>
    {showing && <HelpSlot.Provider value={slot}><div className="ed-group-body">{children}</div></HelpSlot.Provider>}
  </section>;
}

/** Advanced settings, folded away until wanted. A search opens it. */
export function More({ label = 'More options', children }: { label?: string; children: ReactNode }) {
  const panel = useContext(PanelContext);
  const [open, setOpen] = useState(false);
  const simple = useContext(SimpleContext);
  // Nothing inside for this clip (say, a photo on the main track): no empty "More options" to open.
  if (simple || Children.toArray(children).length === 0) return null;
  const showing = open || Boolean(panel?.query);
  return <div className={`ed-more ${showing ? 'open' : ''}`}>
    <button className="ed-more-head" aria-expanded={showing} onClick={() => setOpen(!open)}><ChevronRight size={13}/>{t(label)}</button>
    {showing && <div className="ed-more-body">{children}</div>}
  </div>;
}
