/**
 * Blur on fast moves (Timeline.shutter_blur): a moving clip, title or graphic is drawn several times across half a frame and
 * averaged, as a film camera's 180° shutter smears it. Mirrors shutterTaps and poseValue in gpu_render.swift.
 */
export const SHUTTER = 0.5;  // Open for half of each frame, centred on it.

/** An item's middle (shares of the frame across and down) and size, `offset` frames from now. */
export type ShutterPose = (offset: number) => [number, number, number];

/** Where the shutter samples this frame (offsets in frames), or [0] when the item hardly moves: a sample about every
 *  2 pixels its middle and size travel while the shutter is open, from 3 to 16. */
export function shutterTaps(pose: ShutterPose, width: number, height: number): number[] {
  const [x0, y0, s0] = pose(-SHUTTER / 2), [x1, y1, s1] = pose(SHUTTER / 2);
  const travel = Math.hypot((x1 - x0) * width, (y1 - y0) * height) + Math.abs(s1 - s0) * height / 2;
  if (travel < 3) return [0];
  const count = Math.min(16, Math.ceil(travel / 2) + 1);
  return Array.from({ length: count }, (_, i) => SHUTTER * ((i + 0.5) / count - 0.5));
}
