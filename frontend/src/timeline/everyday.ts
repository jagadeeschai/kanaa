import { newClip, REST_TRANSFORM, type GraphicIcon, type Timeline, type TextItem, type SourceFacts } from './model.ts';

export const templates = [
  { name: 'Shop offer', tamil: 'கடைச் சலுகை', slots: ['Product'], fields: ['Shop', 'Product', 'Price', 'Offer ends', 'Order contact'], icons: ['bag','tag','mobile'] },
  { name: 'Event invitation', tamil: 'விழா அழைப்பு', slots: ['Invitation photo'], fields: ['Event', 'Names', 'Date and time', 'Venue', 'RSVP'], icons: ['mail','calendar','pin'] },
  { name: 'Before and after', tamil: 'முன்பும் பின்பும்', slots: ['Before','After'], fields: ['Project', 'Detail to notice', 'Contact'], icons: ['search','tick','mobile'] },
  { name: 'Menu of the day', tamil: 'இன்றைய உணவு', slots: ['First dish','Second dish','Third dish'], fields: ['Kitchen','Dish 1','Price 1','Dish 2','Price 2','Dish 3','Price 3','Order deadline and contact'], icons: ['plate','plate','plate'] },
  { name: 'Song release teaser', tamil: 'பாடல் முன்னோட்டம்', slots: ['Cover art'], fields: ['Song','Artist','Lyric line','Release date','Listen on'], icons: ['record','headphones','calendar'] },
  { name: 'Customer review', tamil: 'வாடிக்கையாளர் கருத்து', slots: ['Customer or work','Finished result'], fields: ['Business','Quote','Customer','Result','Contact'], icons: ['quote','star','mobile'] },
  { name: 'Match-day result', tamil: 'போட்டி முடிவு', slots: ['Teams','Player photo'], fields: ['Teams','Score','Winning margin','Player of the match','Club'], icons: ['scoreboard','trophy','star'] },
] as const;
export const looks = {
  'Warm paper': ['#fff0ce','#532f20','#ffce78'],
  'Bright storefront': ['#ffdc3e','#182356','#ffdc3e'],
  'Minimal white': ['#ffffff','#142f2d','#99f3da'],
};
export type Brief = { index: number; fields: string[]; media: number[]; logo?: number; look: keyof typeof looks; tamil: boolean;
  audio?: { asset_id: string; duration: number; name: string; beats: number[] }; cue: number; split: number; x: number; y: number };
export function buildEveryday(b: Brief, facts: (id: number) => SourceFacts): Timeline {
  const spec = templates[b.index], f = b.fields;
  if (!spec || spec.fields.some((_, i) => !f[i]?.trim()) || spec.slots.some((_, i) => !b.media[i])) throw Error('Fill every field and choose the pictures.');
  const [paper, ink, accent] = looks[b.look];
  const song = b.index === 4, total = song ? 20 : 15;
  const beat = b.audio?.beats.find(t => t >= 5 && t <= 7);
  const middle = song ? beat ?? 5 : b.index === 5 ? b.cue : 5;
  const end = song ? 14 : 10;
  const layers: Timeline['layers'] = [];
  function shot(media: number, id: string, start: number, length: number) {
    const source = facts(media);
    if (source.media_type === 'video' && (source.duration ?? 0) < length) throw Error('Choose a photo or a clip at least ' + length + 's long for ' + id);
    return { ...newClip(source,id), start, out:length, muted: !!b.audio || id === 'after' };
  }
  const starts = b.index === 3 ? [0,5,10] : b.index === 5 ? [0,middle] : b.index === 6 ? [0,10] : [0];
  const shots = starts.map((start,i) => shot(b.media[i], 'shot-'+i,start,(starts[i+1] ?? total)-start));
  if (song) {
    shots[0].enter = {preset:'slide-right',duration:.9};
    shots[0].transform.keyframes = {scale:[{t:0,v:.82},{t:1,v:1,ease:'easeOut'},{t:total,v:1.12}]};
  }
  if (b.index === 3) shots.forEach(clip => { clip.enter = {preset:'slide-up',duration:.45}; });
  layers.push({id:'main',kind:'video',name:'Main',magnetic:true,items:shots});
  if (b.index === 2) layers.push({id:'result',kind:'video',name:'After',items:[shot(b.media[1],'after',0,total)]});
  if (b.logo) {
    const logo = shot(b.logo,'brand',0,total);
    logo.transform = {...REST_TRANSFORM,x:.85,y:b.index === 2 ? .23 : .1,scale:.13};
    layers.push({id:'logo',kind:'video',name:'Logo',items:[logo]});
  }
  function title(id: string, text: string, start: number, length: number, y: number, size: number, preset: NonNullable<TextItem['enter']>['preset']): TextItem {
    return {id,text,start,length,size,position:'center',style:'band',band_color:paper,color:ink,
      transform:{...REST_TRANSFORM,y},enter:{preset,duration:.45}};
  }
  function add(name: string, items: TextItem[]) {
    layers.push({id:'track-'+layers.length,kind:'text',name,items});
  }
  if (b.index === 2) {
    add('Comparison',[{...title('divider','Compare',0,total,.5,36,'fade'),enter:null,
      graphic:{kind:'compare-divider',style:'clean',from:[.5,.5],to:[.5,.5],width:1,height:1,line_width:.005,
        compare_clip:'after',split_from:1,split_to:b.split,split_delay:1,split_move:3,before_label:b.tamil?'முன்பு':'Before',after_label:b.tamil?'பின்பு':'After'}}]);
    add('Detail',[{...title('detail','Detail',5,5,.5,36,'write-on'),color:accent,
      graphic:{kind:'circle',style:'clean',from:[b.x,b.y],to:[b.x,b.y],width:.25,height:.15,line_width:.006}}]);
  }
  const cards = [
    [[f[0],f[1]],[f[2],f[3]],[f[4],f[0]]],
    [[f[0],f[1]],[f[2],f[3]],[f[3],f[4]]],
    [[f[0],''],[f[1],''],[f[2],'']],
    [[f[1],f[2]],[f[3],f[4]],[f[5],f[6]]],
    [[f[0],f[1]],[f[2],f[0]],[f[3],f[4]]],
    [['“'+f[1]+'”',f[2]],[f[3],f[0]],[f[4],f[0]]],
    [[f[0],f[1]],[f[2],f[1]],[f[3],f[4]]],
  ][b.index];
  const times = [0,middle,end,total];
  const headlines: TextItem[] = [], details: TextItem[] = [], icons: TextItem[] = [];
  cards.forEach(([headline,detail],i) => {
    const start = times[i], length = times[i+1]-start;
    const card = title('headline-'+i,headline,start,length,.68,Math.min(55,Math.max(25,Math.floor(630/headline.length))),i===2?'fade':i?'pop':'slide-up');
    if ((b.index === 0 && i===1) || (b.index===1 && i===1) || (b.index===6 && i===0)) {
      card.transform = {...card.transform!,keyframes:{tilt_x:[{t:0,v:76,ease:'easeOut'},{t:.55,v:0,ease:'linear'}]}};
    }
    if (b.index === 6 && i === 0) card.enter = {preset:'slide-down',duration:.5};
    if (b.index === 5 && i === 0) card.enter = {preset:'slide-left',duration:.5};
    if (b.index === 4 && i === 1) card.enter = {preset:'pop',duration:.22};
    headlines.push(card);
    if (detail) {
      const line = title('detail-'+i,detail,start+.45,length-.45,.81,Math.min(36,Math.max(21,Math.floor(670/detail.length))),'fade');
      if (b.index === 6 && i === 0) line.transform = {...line.transform!,keyframes:{tilt_x:[{t:0,v:-78},{t:.45,v:0,ease:'easeOut'}]}};
      details.push({...line,band_color:ink,color:paper});
    }
    icons.push({...title('icon-'+i,spec.name,start,length,.5,36,'write-on'),color:accent,
      graphic:{kind:'icon',icon:spec.icons[i] as GraphicIcon,icon_badge:true,style:'clean',from:[.5,.5],to:[.5,.18],width:.17,height:.1,line_width:.005}});
  });
  if (b.index === 1) {
    icons[0].transform = {...REST_TRANSFORM,keyframes:{y:[{t:0,v:.78},{t:1,v:.5,ease:'easeOut'}],tilt_x:[{t:0,v:78},{t:.65,v:0}]}};
    icons[2].enter = {preset:'bounce',duration:.6};
  }
  if (b.index === 6) shots[1].enter = {preset:'slide-left',duration:.5};
  add('Headlines',headlines); add('Details',details); add('Icons',icons);
  if (b.index===3) {
    add('Kitchen',[title('kitchen',f[0],0,total,.09,30,'fade')]);
    add('Order deadline',[title('order',f[7],0,total,.91,22,'fade')]);
  }
  if (b.audio) layers.push({kind:'audio',id:'track',name:'Music',items:[{id:'audio',asset_id:b.audio.asset_id,name:b.audio.name,start:0,in:0,out:Math.min(total,b.audio.duration),speed:1,muted:false,volume:1,fade_in:.15,fade_out:.6,duck:false}]});
  return {version:2,format:{width:1080,height:1920,fps:30},layers};
}
