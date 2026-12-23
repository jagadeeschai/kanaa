import { Trash2, TriangleAlert } from 'lucide-react';

/** Asks before every transition comes off the main track. */
export function ClearTransitionsDialog({ count, onKeep, onRemove }: { count: number; onKeep: () => void; onRemove: () => void }) {
  return <div className="ed-modal" role="dialog" aria-modal="true" aria-label="Remove all transitions"><div className="ed-card small">
    <h2 className="ed-confirm-title"><TriangleAlert size={18}/>Remove all transitions?</h2>
    <p className="ed-tip">{count === 1 ? 'One transition comes' : `${count} transitions come`} off the main track, and each cut becomes a plain jump. One Undo brings them all back.</p>
    <div className="ed-pair">
      <button className="ed-button" onClick={onKeep}>Keep them</button>
      <button className="ed-button ed-danger" autoFocus onClick={onRemove}><Trash2 size={14}/>Remove all</button>
    </div>
  </div></div>;
}
