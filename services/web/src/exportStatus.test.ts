import { expect, test } from 'vitest';

import type { Job } from './api/client';
import { exportActive, exportText } from './exportStatus';

const job = (fields: Partial<Job>): Job => ({
  id: 1,
  shot_id: 1,
  kind: 'export',
  state: 'queued',
  progress: 0,
  created_at: '2026-12-24T10:00:00Z',
  updated_at: '2026-12-24T10:00:00Z',
  ...fields,
});

test('describes each state of an export job', () => {
  expect(exportText(null)).toBe('not exported');
  expect(exportText(job({ state: 'queued' }))).toBe('waiting');
  expect(exportText(job({ state: 'running', progress: 0.42 }))).toBe('exporting 42%');
  expect(exportText(job({ state: 'succeeded', progress: 1 }))).toBe('done');
  expect(exportText(job({ state: 'failed', error: 'nothing is approved yet' }))).toBe(
    'failed: nothing is approved yet',
  );
});

test('an export is active while it waits or runs', () => {
  expect(exportActive(job({ state: 'queued' }))).toBe(true);
  expect(exportActive(job({ state: 'running' }))).toBe(true);
  expect(exportActive(job({ state: 'failed' }))).toBe(false);
  expect(exportActive(undefined)).toBe(false);
});
