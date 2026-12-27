import { expect, test } from 'vitest';

import { boxPiece, movePoint, nearestHandle, type Piece } from './outline';

const PIECES: Piece[] = [
  {
    outer: [
      [0.1, 0.1],
      [0.5, 0.1],
      [0.5, 0.5],
    ],
    holes: [
      [
        [0.3, 0.2],
        [0.4, 0.2],
        [0.4, 0.3],
      ],
    ],
  },
];

test('finds the nearest outline point within reach, holes included', () => {
  expect(nearestHandle(PIECES, [0.11, 0.1], 1000, 1000, 12)).toEqual({
    piece: 0,
    ring: 0,
    point: 0,
  });
  expect(nearestHandle(PIECES, [0.4, 0.29], 1000, 1000, 12)).toEqual({
    piece: 0,
    ring: 1,
    point: 2,
  });
  expect(nearestHandle(PIECES, [0.8, 0.8], 1000, 1000, 12)).toBeNull();
});

test('moves one point, keeps the rest and stays inside the frame', () => {
  const moved = movePoint(PIECES, { piece: 0, ring: 1, point: 0 }, [1.4, -0.2]);
  expect(moved[0]?.holes?.[0]?.[0]).toEqual([1, 0]);
  expect(moved[0]?.outer).toEqual(PIECES[0]?.outer);
  expect(PIECES[0]?.holes?.[0]?.[0]).toEqual([0.3, 0.2]);
});

test('a dragged box becomes a four-point piece, whichever way it was dragged', () => {
  expect(boxPiece([0.6, 0.7], [0.2, 0.3])?.outer).toEqual([
    [0.2, 0.3],
    [0.6, 0.3],
    [0.6, 0.7],
    [0.2, 0.7],
  ]);
  expect(boxPiece([0.2, 0.2], [0.2, 0.2])).toBeNull();
});
