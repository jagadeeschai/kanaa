import { useEffect, useRef, useState } from 'react';
import { fetchTextImage } from '../../../api/client';
import { t } from '../../../i18n';
import { DOODLES, MANY_PARTS, PAINTS } from '../../../timeline/doodles';
import type { Doodle } from '../../../timeline/model';
import { createGraphicActions } from '../../actions/graphics';
import { InfoLine, useShort } from '../../layout';
import { useEditor } from '../../state/EditorContext';

const drawn = new Map<string, string>();  // Each mark's own picture, drawn once while Kanaa is open.
const TILE = { width: 480, height: 260, fps: 30 };
const TILES: { id: Doodle | 'birds' | 'birds-above'; label: string }[] = [{ id: 'birds', label: 'Birds flying' }, { id: 'birds-above', label: 'Birds from above' }, ...DOODLES];

function pictureOf(id: (typeof TILES)[number]['id']) {
  const birds = id === 'birds' || id === 'birds-above', middle = { from: [.5, .5], to: [.5, .5] };
  const graphic = birds ? { kind: 'birds', style: 'clean', ...middle, height: .3, width: .3, birds: 3, from_above: id === 'birds-above', colors: ['#f5842a', '#f4f1ea', '#22b3b0'] }
    : { kind: 'doodle', style: 'clean', ...middle, width: .3, height: .7, line_width: .035, doodle: id, colors: MANY_PARTS.includes(id) ? PAINTS.slice(0, 3) : ['#f4f1ea'] };
  return fetchTextImage({ id: 'tile', start: 0, length: 2, text: 'x', style: 'plain', position: 'center', color: '#f4f1ea', size: 44, graphic }, TILE, null, birds ? 2 : 0);
}

/** Small things a hand draws over the picture, and birds that fly across it. */
export function DoodlesSection() {
  const editor = useEditor();
  const timelineRef = useRef(editor.timeline); timelineRef.current = editor.timeline;
  const engineRef = useRef({ currentTime: editor.now, seek: editor.seek }); engineRef.current = { currentTime: editor.now, seek: editor.seek };
  const actions = createGraphicActions(() => ({ timelineRef, engineRef, change: editor.change,
    setSelectedId: (id) => { if (typeof id !== 'function') editor.select(id); }, sourceFor: () => undefined, setError: () => {} }));
  const list = useShort(TILES, () => false, 9);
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
  const add = (id: (typeof TILES)[number]['id']) => (id === 'birds' || id === 'birds-above' ? actions.addExplainerGraphic('birds', [.5, .2], id === 'birds-above' ? 'above' : undefined) : actions.addExplainerGraphic('doodle', [.5, .4], id));
  return <section className="ed-add" aria-label={t('Hand-drawn marks and birds')}><h3 className="ed-sub">{t('Hand-drawn marks and birds')}</h3>
    <InfoLine>{t('Notes from a guitar, a surprise, a heart: drawn on where you are in the video. Then drag them to where they belong.')}</InfoLine>
    <div className="ed-templates">{list.shown.map(({ id, label }) => <button key={id} className="ed-template" onClick={() => add(id)}>
      <span className="ed-template-art">{drawn.has(id) && <img src={drawn.get(id)} alt=""/>}</span><span>{t(label)}</span></button>)}</div>{list.more}</section>;
}
