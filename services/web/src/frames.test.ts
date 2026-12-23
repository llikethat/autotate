import { expect, test } from 'vitest';

import { nearestFrame, statusText, stepFrame } from './frames';

const FRAMES = [1001, 1002, 1004, 1005];

test('steps through real frame numbers and stops at the ends', () => {
  expect(stepFrame(FRAMES, 1002, 1)).toBe(1004);
  expect(stepFrame(FRAMES, 1001, -1)).toBe(1001);
  expect(stepFrame(FRAMES, 1002, 10)).toBe(1005);
});

test('scrubbing over a gap lands on an existing frame', () => {
  expect(nearestFrame(FRAMES, 1003)).toBe(1002);
});

test('shows ingest progress', () => {
  expect(statusText('ingesting', 0.5)).toBe('ingesting 50%');
  expect(statusText('needs_review', undefined)).toBe('needs review');
});

test('statusText shows annotation progress', () => {
  expect(statusText('processing', 0.5)).toBe('annotating 50%');
  expect(statusText('needs_review', 1)).toBe('needs review');
});
