/** Move `step` frames through the available frame numbers, stopping at either end. */
export function stepFrame(frames: number[], current: number, step: number): number {
  const index = frames.indexOf(current);
  if (index < 0) return frames[0] ?? current;
  return frames[Math.min(frames.length - 1, Math.max(0, index + step))] ?? current;
}

/** The available frame closest to `wanted`, for scrubbing across gaps. */
export function nearestFrame(frames: number[], wanted: number): number {
  return frames.reduce(
    (best, frame) => (Math.abs(frame - wanted) < Math.abs(best - wanted) ? frame : best),
    frames[0] ?? wanted,
  );
}

/** A short text of the job or shot state for badges. */
export function statusText(status: string, progress: number | undefined): string {
  if (status === 'ingesting' && progress !== undefined) {
    return `ingesting ${Math.round(progress * 100)}%`;
  }
  if (status === 'processing') {
    return progress === undefined ? 'annotating' : `annotating ${Math.round(progress * 100)}%`;
  }
  return status.replace('_', ' ');
}
