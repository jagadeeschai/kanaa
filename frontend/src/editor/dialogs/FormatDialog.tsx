import { X } from 'lucide-react';
import { t } from '../../i18n';
import { TallOffer } from '../../components/TallVersion';
import { FORMATS, type Format, type Timeline } from "../../timeline/model";

export function FormatDialog({ clipFormat, current, onChoose, onClose, tall }: { /** Offered for a wide lyric video, where a tall shape alone would cut people off. */ tall?: { projectId: number; timeline: Timeline }; clipFormat: Format | null; current: Format; onChoose: (format: Format) => void; /** Leaves the shape as it is; a new project has to choose one. */ onClose?: () => void }) {
  return <div className="ed-modal" role="dialog" aria-modal="true" aria-label="Choose a format"><div className="ed-card">{onClose && <button className="ed-close" aria-label={t('Cancel')} onClick={onClose}><X size={18}/></button>}
    <h2>Where will you post this?</h2><p>You can change this at any time.</p>
    <div className="ed-formats">{FORMATS.map((format) => <button key={format.id} onClick={() => onChoose({ ...current, width: format.width, height: format.height })}>
      <i style={{ aspectRatio: `${format.width} / ${format.height}` }}/><strong>{format.label}</strong><span>{format.ratio}</span></button>)}
      {clipFormat && <button onClick={() => onChoose({ ...clipFormat, width: Math.min(clipFormat.width, 3840), height: Math.min(clipFormat.height, 3840) })}><i style={{ aspectRatio: `${clipFormat.width} / ${clipFormat.height}` }}/><strong>Same as my clip</strong><span>{clipFormat.width} × {clipFormat.height}</span></button>}
    </div>{tall && onClose && <TallOffer {...tall} onClose={onClose}/>}</div></div>;
}
