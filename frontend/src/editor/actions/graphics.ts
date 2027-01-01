import { addGraphic, clipLength, REST_TRANSFORM, type Bird, type Clip, type Doodle, type ExplainerGraphic, type GraphicKind, type TextItem, type Timeline, type VideoLayer } from '../../timeline/model';
import { BIRDS, flight, isDoodle, MANY_PARTS, PAINTS } from '../../timeline/doodles';
import { newId } from '../editor-constants';
import { graphicStateCount } from '../../timeline/graphics';
export { graphicBox } from '../../timeline/graphics';
import { fetchTextImage, getClipPeaks, getSongPeaks, graphicOutline } from '../../api/client';
import { frameToSource, sourceToFrame } from '../../timeline/tracking';
import { sourceAt } from '../../timeline/ramp';
import { VISUALIZER_STATES_PER_SECOND } from '../../timeline/graphics';

type Size = { width: number; height: number };
type Input = {
  timelineRef: React.MutableRefObject<Timeline | null>;
  engineRef: React.MutableRefObject<{ currentTime: number; seek: (at: number) => void } | null>;
  change: (timeline: Timeline) => void;
  setSelectedId: React.Dispatch<React.SetStateAction<string | null>>;
  sourceFor: (mediaId: number) => Size | undefined;
  setError: (message: string) => void;
};

const HIGHLIGHTS: GraphicKind[] = ['circle', 'box'];
const clampShare = (value: number) => Math.round(Math.max(-0.05, Math.min(1.05, value)) * 10000) / 10000;

/** The top picture or video at time t whose frame covers `point`, with where the point is in its source. */
export function pictureAt(timeline: Timeline, t: number, point: [number, number], sourceFor: (mediaId: number) => Size | undefined): { clip: Clip; source: Size; at: [number, number] } | null {
  for (const layer of [...timeline.layers].reverse()) {
    if (layer.kind !== 'video' || layer.hidden) continue;
    for (const clip of (layer as VideoLayer).items) {
      if (t < clip.start - 1e-3 || t >= clip.start + clipLength(clip)) continue;
      const source = sourceFor(clip.media_id);
      const at = source && frameToSource(clip, source, timeline.format, t - clip.start, point[0], point[1]);
      if (source && at) return { clip, source, at };
    }
  }
  return null;
}

export function createGraphicActions(getInput: () => Input) {
  const place = (graphic: ExplainerGraphic, label: string, colour: string, at: number) => {
    const { timelineRef, engineRef, change, setSelectedId } = getInput();
    const current = timelineRef.current;
    if (!current) return;
    const id = newId();
    const text: TextItem = { id, start: at, length: graphic.kind === 'birds' ? 6 : graphic.kind === 'doodle' ? 2.5 : 3, text: label, style: 'plain', position: 'center', color: colour, size: 44,
      enter: { preset: graphic.kind === 'callout' || graphic.kind === 'icon' ? 'pop' : graphic.kind === 'visualizer' ? 'fade' : 'reveal', duration: graphic.kind === 'map' ? 1.6 : graphic.kind === 'spotlight' || graphic.kind === 'backlight' ? .8 : graphic.kind === 'visualizer' ? .4 : .65 },
      ...(graphic.kind === 'lower-third' ? { exit: { preset: 'reveal' as const, duration: .45 } } : ['count-up', 'chapter-card', 'bar-chart', 'line-chart', 'pie-chart'].includes(graphic.kind) ? { exit: { preset: 'fade' as const, duration: .4 } } : graphic.kind === 'doodle' ? { exit: { preset: 'pop' as const, duration: .25 } } : {}),
      transform: graphic.kind === 'birds' ? { ...REST_TRANSFORM, keyframes: flight(6) } : REST_TRANSFORM, graphic };
    if (graphic.kind === 'birds') delete text.enter;
    change(addGraphic(current, text, newId()));
    setSelectedId(id);
    setTimeout(() => engineRef.current?.seek(at + 1), 0);
  };
  const now = () => Math.round((getInput().engineRef.current?.currentTime ?? 0) * 1000) / 1000;

  const addExplainerGraphic = (kind: GraphicKind, point: [number, number], doodle: Doodle | Bird | 'above' = 'notes') => {
    if(kind==='source'){place({kind,style:'documentary',from:[.5,.95],to:[.5,.95],width:.92,height:.075,line_width:.003},'Source: …','#ddb168',now());return;}
    if(kind==='map'){
      place({kind,style:'documentary',from:[.5,.5],to:[.5,.5],width:.84,height:.76,line_width:.006,map_region:'tamil-nadu',map_route:true,map_zoom:true,map_places:[{name:'சென்னை',lat:13.0827,lon:80.2707},{name:'கோயம்புத்தூர்',lat:11.0168,lon:76.9558}]},'Map','#ffffff',now());return;
    }
    if (kind === 'doodle' && doodle !== 'above' && !BIRDS.some(({ id }) => id === doodle)) {
      place({ kind, style: 'hand-drawn', from: point, to: point, width: .12, height: .2, line_width: .012, doodle: doodle as Doodle, ...(MANY_PARTS.includes(doodle as Doodle) ? { colors: PAINTS.slice(0, 3) } : {}) }, 'Hand-drawn mark', PAINTS[0], now());
      return;
    }
    if (kind === 'birds') {
      const { id: bird, many, colors, height, tile } = BIRDS.find(({ id }) => id === doodle) ?? BIRDS[0];
      place({ kind, style: 'clean', from: [.5, .2], to: [.5, .2], width: .3, height, line_width: .006, birds: many, bird, facing: 'right', ...(doodle === 'above' ? { from_above: true } : {}), colors }, bird === 'bird' ? 'Birds' : tile, colors[1] ?? colors[0], now());
      return;
    }
    if (kind === 'icon') {
      const format=getInput().timelineRef.current?.format;
      place({kind,style:'clean',from:point,to:point,width:.22*(format ? format.height/format.width : .5625),height:.22,line_width:.006,icon:'pin',icon_badge:true},'Icon','#ffffff',now());
      return;
    }
    if (kind === 'timeline-bar') {
      place({ kind, style: 'documentary', from: [.5,.5], to: [.5,.5], width: .84, height: .64, line_width: .006,
        points: [{date:'300 BCE',label:'சங்க காலம்'},{date:'1947',label:'விடுதலை'},{date:'இன்று',label:'புதிய தொடக்கம்'}] }, 'Timeline bar', '#ffffff', now());
      return;
    }
    if (kind === 'code') {
      place({ kind, style: 'clean', from: [.5, .5], to: [.5, .5], width: .78, height: .6, line_width: .006, code_language: 'sql', code_title: 'worksheet.sql',
        code_lines: ['-- One line per step, or set the steps', 'SELECT city, COUNT(*) AS orders', 'FROM sales', 'GROUP BY city;'], code_steps: [1, 4] }, 'Code', '#ffffff', now());
      return;
    }
    if (kind === 'diagram') {
      place({ kind, style: 'documentary', from: [.5, .5], to: [.5, .5], width: .86, height: .72, line_width: .006,
        diagram_nodes: [{ id: 'a', label: 'தரவு', sub: 'Source', x: .18, y: .5, step: 0 }, { id: 'b', label: 'செயலாக்கம்', sub: 'Process', x: .5, y: .5, shape: 'round', step: 1 },
          { id: 'c', label: 'அறிக்கை', sub: 'Report', x: .82, y: .5, shape: 'cylinder', step: 2 }],
        diagram_edges: [{ source: 'a', target: 'b', step: 1, flow: true }, { source: 'b', target: 'c', step: 2, flow: true }] }, 'Diagram', '#ffffff', now());
      return;
    }
    if (kind === 'step-list') {
      place({ kind, style: 'documentary', from: [.5, .5], to: [.5, .5], width: .78, height: .78, line_width: .006,
        steps: ['திட்டமிடுங்கள்', 'உருவாக்குங்கள்', 'பகிருங்கள்'], highlight_current: true }, 'Step list', '#ffffff', now());
      return;
    }
    if (kind === 'lower-third') {
      place({ kind, style: 'clean', from: [.07, .78], to: [.07, .78], width: .42, height: .14, line_width: .006, role: 'Role or organisation' }, 'Name', '#ffffff', now());
      return;
    }
    if (kind === 'count-up') {
      place({ kind, style: 'clean', from: [.5, .5], to: [.5, .5], width: .34, height: .2, line_width: .006, count_from: 0, count_to: 2000, label: 'years', prefix: '', suffix: '', indian_grouping: false, tamil_numerals: false }, 'Count-up number', '#ffffff', now());
      return;
    }
    if (kind === 'chapter-card') {
      place({ kind, style: 'documentary', from: [.5, .5], to: [.08, .12], width: .42, height: .22, line_width: .006, card_mode: 'full' }, 'Part 2 — சங்க காலம்', '#f5c11b', now());
      return;
    }
    if (kind === 'bar-chart') {
      place({ kind, style: 'documentary', from: [.5, .5], to: [.5, .5], width: .72, height: .62, line_width: .006,
        data: [{ label: 'சென்னை', value: 82 }, { label: 'மதுரை', value: 61 }, { label: 'கோவை', value: 74 }], chart_orientation: 'horizontal', highlight_index: 0, show_values: true, indian_grouping: true }, 'Bar chart', '#ffffff', now());
      return;
    }
    if (kind === 'line-chart') {
      place({ kind, style: 'documentary', from: [.5, .5], to: [.5, .5], width: .76, height: .62, line_width: .007,
        data: [{ label: '2022', value: 42 }, { label: '2023', value: 68 }, { label: '2024', value: 57 }, { label: '2025', value: 84 }], show_values: true, indian_grouping: true }, 'Line chart', '#ffffff', now());
      return;
    }
    if (kind === 'pie-chart') {
      place({ kind, style: 'documentary', from: [.5, .5], to: [.5, .5], width: .74, height: .64, line_width: .006,
        data: [{ label: 'கல்வி', value: 42 }, { label: 'சுகாதாரம்', value: 31 }, { label: 'போக்குவரத்து', value: 27 }], donut: true, show_values: true }, 'Pie chart', '#ffffff', now());
      return;
    }
    const x = Math.max(.04, Math.min(.96, point[0])), y = Math.max(.04, Math.min(.96, point[1]));
    // Keep a useful arrow length at every edge instead of clamping a fixed top-left tail into a tiny line.
    const tailX = x < .28 ? Math.min(.96, x + .2) : x - .2;
    const tailY = y < .24 ? Math.min(.96, y + .16) : y - .16;
    const spot = kind === 'spotlight' || kind === 'backlight';
    place({ kind, style: HIGHLIGHTS.includes(kind) ? 'documentary' : 'clean', from: [tailX, tailY], to: [x, y], width: spot ? .3 : .25, height: spot ? .42 : .18, line_width: .006, ...(spot ? { dim: kind === 'backlight' ? .45 : .6 } : {}) },
      kind === 'callout' ? 'Type your label' : kind.replace('arrow-', '').replace('-', ' '), kind === 'backlight' ? '#3aa3c9' : HIGHLIGHTS.includes(kind) ? '#f5c11b' : '#ffffff', now());
  };

  /** Glow outline: Click to choose finds the thing under the click in that moment's picture; its edge becomes the graphic. */
  const addGlowOutline = async (point: [number, number]) => {
    const { timelineRef, sourceFor, setError } = getInput();
    const current = timelineRef.current;
    if (!current) return;
    const t = now();
    const under = pictureAt(current, t, point, sourceFor);
    if (!under) { setError('Right-click on a picture or video to outline something in it.'); return; }
    const local = t - under.clip.start;
    try {
      const { shape } = await graphicOutline(under.clip.media_id, under.at[0], under.at[1], Math.max(0, sourceAt(under.clip, local)));
      const framed = shape.map(([u, v]) => sourceToFrame(under.clip, under.source, current.format, local, u, v)).map(([x, y]) => [clampShare(x), clampShare(y)] as [number, number]);
      const xs = framed.map((p) => p[0]), ys = framed.map((p) => p[1]);
      const centre: [number, number] = [Math.max(0, Math.min(1, (Math.min(...xs) + Math.max(...xs)) / 2)), Math.max(0, Math.min(1, (Math.min(...ys) + Math.max(...ys)) / 2))];
      place({ kind: 'outline', style: 'neon', from: centre, to: centre, width: .25, height: .18, line_width: .005, shape: framed }, 'glow outline', '#42f5e9', t);
    } catch (problem) { setError((problem as Error).message); }
  };
  /** Before / after split over this overlay clip: the divider runs for the whole clip; the clip shows right of it. */
  const addComparison = (clipId: string) => {
    const { timelineRef, change, setSelectedId, setError, engineRef } = getInput();
    const current = timelineRef.current;
    if (!current) return;
    const layer = current.layers.find((each): each is VideoLayer => each.kind === 'video' && each.items.some((clip) => clip.id === clipId));
    const clip = layer?.items.find((each) => each.id === clipId);
    if (!layer || !clip) return;
    if (layer === current.layers.find((each) => each.kind === 'video')) { setError('Put the "after" clip on a layer above the "before" one, then choose Before / after split on it.'); return; }
    const id = newId();
    const graphic: ExplainerGraphic = { kind: 'compare-divider', style: 'clean', from: [.5, .5], to: [.5, .5], width: 1, height: 1, line_width: .004,
      compare_clip: clip.id, split_from: 1, split_to: .5, split_delay: .3, split_move: 1.2, before_label: 'முன்', after_label: 'பின்' };
    const text: TextItem = { id, start: clip.start, length: Math.round(clipLength(clip) * 1000) / 1000, text: 'Before / after', style: 'plain', position: 'center', color: '#ffffff', size: 44, transform: REST_TRANSFORM, graphic };
    change(addGraphic(current, text, newId()));
    setSelectedId(id);
    setTimeout(() => engineRef.current?.seek(clip.start + .3 + 1.2), 0);
  };

  /** Music visualizer: loudness baked from the song (or the clip) under the playhead, so preview and exports match. */
  const addVisualizer = async (point: [number, number]) => {
    const { timelineRef, setError } = getInput();
    const current = timelineRef.current;
    if (!current) return;
    const t = now();
    try {
      let peaks: { peaks_per_second: number; peaks: number[] } | null = null;
      let offset = 0;
      for (const layer of current.layers) {
        if (layer.kind !== 'audio') continue;
        for (const sound of layer.items) {
          if (t >= sound.start && t < sound.start + (sound.out - sound.in) / (sound.speed || 1)) {
            if (sound.asset_id) peaks = await getSongPeaks(sound.asset_id);
            else if (sound.media_id) peaks = await getClipPeaks(sound.media_id);
            offset = sound.in + (t - sound.start) * (sound.speed || 1);
            break;
          }
        }
        if (peaks) break;
      }
      if (!peaks) {
        const under = pictureAt(current, t, [.5, .5], getInput().sourceFor);
        if (under) {
          peaks = await getClipPeaks(under.clip.media_id);
          offset = sourceAt(under.clip, t - under.clip.start);
        }
      }
      if (!peaks || !peaks.peaks.length) { setError('No music or clip sound under the playhead to visualise.'); return; }
      const length = 6;
      const states = Math.min(300, Math.max(2, Math.round(length * VISUALIZER_STATES_PER_SECOND)));
      const values = Array.from({ length: states }, (_, index) => {
        const at = offset + (index / (states - 1)) * length;
        const p = Math.max(0, Math.min(peaks.peaks.length - 1, Math.round(at * peaks.peaks_per_second)));
        return Math.round(Math.max(0, Math.min(1, peaks.peaks[p])) * 1000) / 1000;
      });
      place({ kind: 'visualizer', style: 'clean', from: [Math.max(.1, Math.min(.9, point[0])), Math.max(.1, Math.min(.9, point[1]))], to: [Math.max(.1, Math.min(.9, point[0])), Math.max(.1, Math.min(.9, point[1]))],
        width: .6, height: .16, line_width: .006, values, viz_bars: 48, viz_mode: 'bars' }, 'Music visualizer', '#ffffff', t);
    } catch (problem) { setError((problem as Error).message); }
  };

  return { addExplainerGraphic, addGlowOutline, addComparison, addVisualizer };
}

/** Graphic pictures still to fetch, and how many are being drawn now. A long lesson can hold hundreds (every state of
 *  every step list), so they are fetched a few at a time, earliest in the video first: the server stays free for
 *  everything else (opening a project, playback, exports) instead of drawing them all at once. */
const MAX_DRAWING = 2;
let waiting: { key: string; run: () => Promise<void> }[] = [];
let drawing = 0;

function pump() {
  while (drawing < MAX_DRAWING && waiting.length) {
    const next = waiting.shift()!;
    drawing += 1;
    void next.run().finally(() => { drawing -= 1; pump(); });
  }
}

export function queueGraphicFrames(texts: TextItem[], format: Timeline['format'], keyOf: (text: TextItem, format: Timeline['format']) => string, images: Map<string, string | 'loading'>, ready: () => void) {
  // A new call (another project, an edit) replaces what was still waiting: those pictures may no longer be needed.
  for (const old of waiting) if (images.get(old.key) === 'loading') images.delete(old.key);
  waiting = [];
  const graphics = texts.filter((text) => text.graphic && (text.enter?.preset === 'reveal' || isDoodle(text.graphic) || ['step-list','timeline-bar','visualizer','diagram','code'].includes(text.graphic.kind)))
    .sort((a, b) => a.start - b.start);
  for (const text of graphics) {
    for (let frame = 0; frame < graphicStateCount(text, format.fps); frame += 1) {
      const key = `${keyOf(text, format)}|graphic${frame}`;
      if (images.has(key)) continue;
      images.set(key, 'loading');
      waiting.push({ key, run: () => fetchTextImage(text, format, null, frame).then((url) => { images.set(key, url); ready(); }).catch(() => { images.delete(key); }) });
    }
  }
  pump();
}
