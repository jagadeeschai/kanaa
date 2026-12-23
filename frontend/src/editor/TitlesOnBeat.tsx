/** Titles on the beat (timeline/beats.ts titlesOnBeats): every title starts on the song's nearest beat, in one click. */
import { InfoHead } from './layout';
import { useState } from 'react';
import { Type } from 'lucide-react';
import { t } from '../i18n';
import { beatSound, titlesOnBeats } from '../timeline/beats';
import { textLayers } from '../timeline/model';
import { useSongBeats } from './hooks/useSongBeats';
import { useEditor } from './state/EditorContext';

export default function TitlesOnBeat() {
  const { timeline, change } = useEditor();
  const { beats } = useSongBeats(timeline);
  const [note, setNote] = useState<string | null>(null);
  const titles = textLayers(timeline).some((layer) => layer.items.length > 0);
  const run = () => {
    if (!beatSound(timeline)) { setNote(t('Add a song first. The titles follow its beat.')); return; }
    if (!beats) return;
    const result = titlesOnBeats(timeline, beats);
    if (result.moved) change(result.timeline);
    setNote(result.moved ? `${result.moved} ${t(result.moved === 1 ? 'title now starts on the beat. ⌘Z undoes it.' : 'titles now start on the beat. ⌘Z undoes it.')}` : t('Your titles already start on the beat, or none is near one.'));
  };
  return <section className="ed-add" aria-label={t('Titles on the beat')}><InfoHead info={<>{t("Each title starts on the song's nearest beat (within half a second), so words land with the music. Dragged items snap to beats too.")}</>}>{t('Titles on the beat')}</InfoHead>
    <button className="ed-button wide" disabled={!titles || (Boolean(beatSound(timeline)) && !beats)} onClick={run}><Type size={14}/>{beats === null && beatSound(timeline) ? t('Listening for the beat…') : t('Move titles to the beat')}</button>
    {note && <p className="ed-tip" role="status">{note}</p>}</section>;
}
