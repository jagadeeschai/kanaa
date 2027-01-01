import { useEffect, useRef, useState } from 'react';
import { fetchTextImage } from '../../../api/client';
import { t } from '../../../i18n';
import { BIRDS, DOODLES, MANY_PARTS, PAINTS } from '../../../timeline/doodles';
import type { Bird, Doodle } from '../../../timeline/model';
import { createGraphicActions } from '../../actions/graphics';
import { InfoLine, useShort } from '../../layout';
import { useEditor } from '../../state/EditorContext';

const drawn = new Map<string, string>();  // Each mark's own picture, drawn once while Kanaa is open.
const TILE = { width: 480, height: 260, fps: 30 };
type Tile = Doodle | Bird | 'birds-above';
const flying = (id: Tile) => BIRDS.find((one) => one.id === (id === 'birds-above' ? 'bird' : id));
const TILES: { id: Tile; label: string }[] = [...BIRDS.map(({ id, tile }) => ({ id, label: tile })), { id: 'birds-above', label: 'Birds from above' }, ...DOODLES];

function pictureOf(id: (typeof TILES)[number]['id']) {
  const birds = flying(id), middle = { from: [.5, .5], to: [.5, .5] };
  const graphic = birds ? { kind: 'birds', style: 'clean', ...middle, height: birds.many > 1 ? .3 : .6, width: .3, birds: Math.min(3, birds.many), bird: birds.id, from_above: id === 'birds-above', colors: birds.colors }
    : { kind: 'doodle', style: 'clean', ...middle, width: .3, height: .7, line_width: .035, doodle: id as Doodle, colors: MANY_PARTS.includes(id as Doodle) ? PAINTS.slice(0, 3) : ['#f4f1ea'] };
  return fetchTextImage({ id: 'tile', start: 0, length: 2, text: 'x', style: 'plain', position: 'center', color: '#f4f1ea', size: 44, graphic }, TILE, null, birds ? 2 : 0);
}

/** Small things a hand draws over the picture, and birds that fly across it. */
export function DoodlesSection() {
  const editor = useEditor();
  const timelineRef = useRef(editor.timeline); timelineRef.current = editor.timeline;
  const engineRef = useRef({ currentTime: editor.now, seek: editor.seek }); engineRef.current = { currentTime: editor.now, seek: editor.seek };
  const actions = createGraphicActions(() => ({ timelineRef, engineRef, change: editor.change,
    setSelectedId: (id) => { if (typeof id !== 'function') editor.select(id); }, sourceFor: () => undefined, setError: () => {} }));
  const list = useShort(TILES, () => false, 11);
  const [, redraw] = useState(0);
  const wanted = list.shown.filter(({ id }) => !drawn.has(id)).map(({ id }) => id).join();
  useEffect(() => {
    let here = true;
    void (async () => {
      for (const { id } of TILES.filter((tile) => wanted.split(',').includes(tile.id))) {
        if (!here) return;
        if (!drawn.has(id)) await pictureOf(id).then((url) => { drawn.set(id, url); if (here) redraw((n) => n + 1); }).catch(() => {});
      }
    })();
    return () => { here = false; };
  }, [wanted]);
  const add = (id: (typeof TILES)[number]['id']) => (flying(id) ? actions.addExplainerGraphic('birds', [.5, .2], id === 'birds-above' ? 'above' : id) : actions.addExplainerGraphic('doodle', [.5, .4], id as Doodle));
  return <section className="ed-add" aria-label={t('Hand-drawn marks and birds')}><h3 className="ed-sub">{t('Hand-drawn marks and birds')}</h3>
    <InfoLine>{t('Notes from a guitar, a surprise, a heart: drawn on where you are in the video. Then drag them to where they belong.')}</InfoLine>
    <div className="ed-templates">{list.shown.map(({ id, label }) => <button key={id} className="ed-template" onClick={() => add(id)}>
      <span className="ed-template-art">{drawn.has(id) && <img src={drawn.get(id)} alt=""/>}</span><span>{t(label)}</span></button>)}</div>{list.more}</section>;
}
