import { Plus, X } from 'lucide-react';
import { t } from '../../i18n';
import { PAINTS } from '../../timeline/doodles';

/** A few colours that are taken in turn: change one, take one out, add another. `onPaint`'s group joins the steps of one drag. */
export function Paints({ label = 'Colours', colours, id, most = 6, several = true, onPaint }: { label?: string; colours: string[]; id: string; most?: number; several?: boolean; onPaint: (colours: string[], group?: string) => void }) {
  return <div className="ed-color"><span>{t(several ? label : 'Colour')}</span><span className="ed-paints">
    {(several ? colours : colours.slice(0, 1)).map((colour, n) => <span key={n}><input type="color" aria-label={t('Colour {number}', { number: n + 1 })} value={colour} onChange={(event) => onPaint(colours.map((old, k) => (k === n ? event.target.value : old)), `paint-${n}-${id}`)}/>
      {several && colours.length > 1 && <button className="ed-icon small" aria-label={t('Remove colour {number}', { number: n + 1 })} onClick={() => onPaint(colours.filter((_, k) => k !== n))}><X size={11}/></button>}</span>)}
    {several && colours.length < most && <button className="ed-icon small" aria-label={t('Add a colour')} title={t('Add a colour')} onClick={() => onPaint([...colours, PAINTS.find((one) => !colours.includes(one)) ?? PAINTS[0]])}><Plus size={13}/></button>}</span></div>;
}
