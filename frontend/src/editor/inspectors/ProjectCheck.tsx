import { useState } from 'react';
import { type CheckIssue, checkProject } from '../../api/client';
import { t } from '../../i18n';
import { timecode } from '../../timeline/model';
import { useEditor } from '../state/EditorContext';
import { Group } from '../layout';

const KINDS: Record<CheckIssue['kind'], string> = {
  gap: 'Black gap', 'off-frame': 'Off the picture', small: 'Small words', captions: 'Over the captions',
  contrast: 'Hard to read', covers: 'Covering each other', still: 'Nothing changes',
};

/** Finds what a viewer would notice before an export; clicking an issue goes to it and selects what causes it. */
export function ProjectCheckGroup() {
  const { timeline, projectId, seek, select, pause } = useEditor();
  const [issues, setIssues] = useState<CheckIssue[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function run() {
    setBusy(true); setError('');
    try { setIssues((await checkProject(projectId, timeline)).issues); }
    catch (problem) { setError(problem instanceof Error ? problem.message : String(problem)); }
    finally { setBusy(false); }
  }
  function go(issue: CheckIssue) {
    pause(); seek(issue.start + Math.min(.5, (issue.end - issue.start) / 2));
    if (issue.item_id) select(issue.item_id);
  }
  return <Group title="Check the video" tab="check" startOpen changed={Boolean(issues?.length)} keywords="check review problems mistakes off screen clipped cut off overlap readable contrast black gap qa lint" tip="Finds black gaps, words off the picture or too small, things covering each other and words hard to read." help="project-check">
    <button className="ed-button wide primary" disabled={busy} onClick={run}>{busy ? t('Checking…') : issues ? t('Check again') : t('Run the check')}</button>
    {error ? <p role="alert">{error}</p> : null}
    {issues && !issues.length ? <p role="status">{t('Nothing found: no gaps, nothing off the picture, nothing covering anything.')}</p> : null}
    {issues?.length ? <ul className="ed-check-list" aria-label={t('Check the video')}>
      {issues.map((issue, index) => <li key={index}><button className="ed-check-issue" onClick={() => go(issue)}>
        <span className="ed-check-when">{timecode(issue.start)}</span> <strong>{t(KINDS[issue.kind])}</strong>
        <span className="ed-check-message">{issue.message}</span></button></li>)}
    </ul> : null}
  </Group>;
}
