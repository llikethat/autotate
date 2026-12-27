import type { Annotation } from './api/client';

export type Point = [number, number];
export type Piece = Annotation['polygon'][number];
export type Tool = 'move' | 'polygon' | 'box';

/** Which point of which ring of which piece. Ring 0 is the outer ring; holes follow. */
export interface Handle {
  piece: number;
  ring: number;
  point: number;
}

const clamp = (value: number) => Math.min(1, Math.max(0, value));

/** Keep a point inside the frame. */
export function clampPoint([x, y]: Point): Point {
  return [clamp(x), clamp(y)];
}

function rings(piece: Piece): Point[][] {
  return [piece.outer, ...(piece.holes ?? [])];
}

/**
 * The outline point nearest to `at`, if it is within `reach`. Distances are measured in
 * pixels, so `width` and `height` are the size the outline is drawn at.
 */
export function nearestHandle(
  pieces: Piece[],
  at: Point,
  width: number,
  height: number,
  reach: number,
): Handle | null {
  let best: Handle | null = null;
  let bestDistance = reach;
  pieces.forEach((piece, pieceIndex) => {
    rings(piece).forEach((ring, ringIndex) => {
      ring.forEach(([x, y], pointIndex) => {
        const distance = Math.hypot((x - at[0]) * width, (y - at[1]) * height);
        if (distance <= bestDistance) {
          bestDistance = distance;
          best = { piece: pieceIndex, ring: ringIndex, point: pointIndex };
        }
      });
    });
  });
  return best;
}

/** A copy of the outline with one point moved. */
export function movePoint(pieces: Piece[], handle: Handle, to: Point): Piece[] {
  return pieces.map((piece, pieceIndex) => {
    if (pieceIndex !== handle.piece) return piece;
    const moved = rings(piece).map((ring, ringIndex) =>
      ringIndex === handle.ring
        ? ring.map((point, index) => (index === handle.point ? clampPoint(to) : point))
        : ring,
    );
    return { outer: moved[0] ?? piece.outer, holes: moved.slice(1) };
  });
}

/** A rectangular piece between two opposite corners, or null if it has no area. */
export function boxPiece(a: Point, b: Point): Piece | null {
  const [x0, x1] = [Math.min(a[0], b[0]), Math.max(a[0], b[0])];
  const [y0, y1] = [Math.min(a[1], b[1]), Math.max(a[1], b[1])];
  if (x1 - x0 < 0.002 || y1 - y0 < 0.002) return null;
  return {
    outer: [
      [x0, y0],
      [x1, y0],
      [x1, y1],
      [x0, y1],
    ],
    holes: [],
  };
}
