import type { ExportFile, Job } from './api/client';

/** What each export file is called on the page. */
export const EXPORT_FILE_NAMES: Record<ExportFile, string> = {
  'brief.pdf': 'Brief (PDF)',
  'annotations.json': 'Annotations (JSON)',
  'frames.zip': 'Annotated frames (zip)',
};

/** True while an export job is waiting or running. */
export function exportActive(job: Job | null | undefined): boolean {
  return job?.state === 'queued' || job?.state === 'running';
}

/** A short text of the latest export job of a shot. */
export function exportText(job: Job | null | undefined): string {
  if (!job) return 'not exported';
  if (job.state === 'running') return `exporting ${Math.round(job.progress * 100)}%`;
  if (job.state === 'failed') return `failed: ${job.error ?? 'unknown error'}`;
  if (job.state === 'succeeded') return 'done';
  return 'waiting';
}
