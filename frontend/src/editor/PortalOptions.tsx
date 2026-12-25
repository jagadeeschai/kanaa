import { t } from '../i18n';
import type { Transition } from '../timeline/animation';
import { PORTAL_COLOR, PORTAL_COLORS } from '../timeline/transitions';

const SIDES = [['left', 'Left'], [null, 'Middle'], ['right', 'Right']] as const;
/** What a portal's light is, and where in the picture it opens. */
export function PortalOptions({ value, onChange, disabled = false }: { value: Transition; onChange: (next: Transition) => void; disabled?: boolean }) {
  const colour = (value.color ?? PORTAL_COLOR).toLowerCase(), side = value.direction === 'left' || value.direction === 'right' ? value.direction : null;
  return <>
    <div className="tp-direction" role="group" aria-label={t('Its light')}><span>{t('Its light')}</span>
      {PORTAL_COLORS.map(([hex, label]) => <button key={hex} className={`ed-icon small tp-swatch ${colour === hex ? 'on' : ''}`} aria-label={t(label)} aria-pressed={colour === hex} title={t(label)} disabled={disabled} style={{ background: hex }} onClick={() => onChange({ ...value, color: hex === PORTAL_COLOR ? null : hex })}/>)}
      <label className="tp-colour" title={t('Any colour')}><input type="color" aria-label={t('Any colour')} disabled={disabled} value={colour} onChange={(event) => onChange({ ...value, color: event.target.value })}/></label></div>
    <div className="tp-direction" role="group" aria-label={t('Opens')}><span>{t('Opens')}</span>
      {SIDES.map(([id, label]) => <button key={label} className={`ed-button ${side === id ? 'on' : ''}`} aria-pressed={side === id} disabled={disabled} onClick={() => onChange({ ...value, direction: id })}>{t(label)}</button>)}</div>
  </>;
}
