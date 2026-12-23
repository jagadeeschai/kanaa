import { useEffect, useState, type ReactNode } from 'react';
import { ArrowRight, ChevronLeft } from 'lucide-react';
import { inOrder, isCollection, seriesOf, shelve, type Collection, type Shelved } from '../api/shelf';
import { BoxedSet, keepName } from './cinema';
import { PAGE, Pager } from './shelf';

const ON_A_SHELF = 12;
export type Place = { collection: string; series: string };
export const TOP: Place = { collection: '', series: '' };

/** The page's own title, or the collection or series being looked at with the way back out. */
export function ShelfTitle({ title, place, onPlace }: { title: string; place: Place; onPlace: (place: Place) => void }) {
  return <div>{place.collection && <button className="text-button shelf-back" onClick={() => onPlace(place.series ? { ...place, series: '' } : TOP)}><ChevronLeft size={16}/>{place.series ? <span {...keepName(place.collection)}>{place.collection}</span> : <span>{title}</span>}</button>}
    <h1>{place.series ? <span data-keep-language>{place.series}</span> : place.collection ? <span {...keepName(place.collection)}>{place.collection}</span> : title}</h1></div>;
}

/** What of `items` belongs to a place. */
export const itemsIn = <T extends Shelved>(items: T[], { collection, series }: Place) => {
  if (!collection) return items;
  const whole = shelve(items).find((entry): entry is Collection<T> => isCollection(entry) && entry.name === collection);
  return (whole?.projects ?? []).filter((item) => !series || seriesOf(item.name) === series);
};

/** Collections first, then single videos; inside a collection, a row for each series; inside a series, its parts in order.
 * `items` are already those of the place; a search looks through them all at once. */
export function Shelves<T extends Shelved>({ items, place, onPlace, searching, list, card, picture }: { items: T[]; place: Place; onPlace: (place: Place) => void; searching: boolean; list?: boolean; card: (item: T) => ReactNode; picture: (item: T) => number }) {
  const [page, setPage] = useState(0);
  useEffect(() => { setPage(0); }, [place.collection, place.series, searching]);
  if (place.collection && !place.series && !searching) {
    const groups = new Map<string, T[]>();
    for (const item of items) { const name = seriesOf(item.name) ?? place.collection; groups.set(name, [...(groups.get(name) ?? []), item]); }
    if (groups.size > 1) return <>{[...groups].map(([name, members]) => <section key={name} className="shelf-home in-series" aria-label={name}>
      <div className="section-heading"><h2><span {...keepName(name)}>{name}</span><small>{members.length}</small></h2>{members.length > 3 && <button className="text-button" onClick={() => onPlace({ ...place, series: name })}>View all <ArrowRight size={16}/></button>}</div>
      <div className="reel">{inOrder(members).slice(0, ON_A_SHELF).map(card)}</div></section>)}</>;
  }
  const shelved = searching ? items : place.collection ? inOrder(items) : shelve(items);
  const entries = [...shelved.filter(isCollection), ...shelved.filter((entry) => !isCollection(entry))] as (Collection<T> | T)[];
  const at = Math.min(page, Math.max(0, Math.ceil(entries.length / PAGE) - 1));  // Deleting can empty the last page.
  return <><div className={`film-grid ${list ? 'list' : ''} ${place.series ? 'in-series' : ''}`}>{entries.slice(at * PAGE, (at + 1) * PAGE).map((entry) => (isCollection(entry) ? <BoxedSet key={entry.name} collection={entry} picture={picture} onOpen={() => onPlace({ collection: entry.name, series: '' })}/> : card(entry)))}</div><Pager page={at} total={entries.length} onPage={setPage}/></>;
}
