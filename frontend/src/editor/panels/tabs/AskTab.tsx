import AskPanel from "../../AskPanel";
import { useEditorPanel } from "../../state/EditorContext";
import type { EditorLeftRailBindings } from '../EditorLeftRail';

export function AskTabSection1() {
  const { leftTab, timeline, askOptions, askProject, runAsk, openMusicReview } = useEditorPanel<EditorLeftRailBindings>('left');
  return (<>{leftTab === 'ask' && timeline && <div data-keep-panel><AskPanel onLowerMusic={openMusicReview} timeline={timeline} options={askOptions} project={askProject} onApply={runAsk}/></div>}</>);
}
