import { useEffect, useRef, useState } from 'react';

import {
  boxPiece,
  clampPoint,
  movePoint,
  nearestHandle,
  type Handle,
  type Piece,
  type Point,
  type Tool,
} from './outline';

const REACH = 10;

interface Props {
  pieces: Piece[];
  tool: Tool;
  colour: string;
  /** Left out, the outline is only shown. */
  onChange?: (pieces: Piece[]) => void;
}

function draw(canvas: HTMLCanvasElement, pieces: Piece[], draft: Point[], colour: string) {
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const context = canvas.getContext('2d');
  if (!context) return;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.lineWidth = 2;
  context.strokeStyle = colour;
  const path = new Path2D();
  const handles: Point[] = [];
  for (const piece of pieces) {
    for (const ring of [piece.outer, ...(piece.holes ?? [])]) {
      ring.forEach(([x, y], index) => {
        if (index === 0) path.moveTo(x * width, y * height);
        else path.lineTo(x * width, y * height);
        handles.push([x, y]);
      });
      path.closePath();
    }
  }
  context.fillStyle = `${colour}33`;
  context.fill(path, 'evenodd');
  context.stroke(path);
  if (draft.length > 0) {
    context.beginPath();
    draft.forEach(([x, y], index) => {
      if (index === 0) context.moveTo(x * width, y * height);
      else context.lineTo(x * width, y * height);
    });
    context.stroke();
  }
  for (const [x, y] of [...handles, ...draft]) {
    context.fillStyle = '#000000';
    context.fillRect(x * width - 4, y * height - 4, 8, 8);
    context.fillStyle = colour;
    context.fillRect(x * width - 3, y * height - 3, 6, 6);
  }
}

/**
 * An outline that can be changed with the pointer, drawn over an image. `move` drags points;
 * `polygon` adds a piece point by point (double-click or click the first point to close);
 * `box` drags out a rectangle.
 */
export function Editor({ pieces, tool, colour, onChange: change }: Props) {
  const onChange = change ?? (() => undefined);
  const ref = useRef<HTMLCanvasElement>(null);
  const [draft, setDraft] = useState<Point[]>([]);
  const [dragging, setDragging] = useState<Handle | null>(null);
  const [corner, setCorner] = useState<Point | null>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    draw(canvas, pieces, draft, colour);
    const observer = new ResizeObserver(() => draw(canvas, pieces, draft, colour));
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [pieces, draft, colour]);

  const at = (event: React.PointerEvent | React.MouseEvent): Point => {
    const box = event.currentTarget.getBoundingClientRect();
    return clampPoint([
      (event.clientX - box.left) / box.width,
      (event.clientY - box.top) / box.height,
    ]);
  };
  const size = (): [number, number] => [
    ref.current?.clientWidth ?? 1,
    ref.current?.clientHeight ?? 1,
  ];

  const closeDraft = (points: Point[]) => {
    if (points.length >= 3) onChange([...pieces, { outer: points, holes: [] }]);
    setDraft([]);
  };

  return (
    <canvas
      ref={ref}
      className={change ? 'overlay editor' : 'overlay'}
      data-tool={tool}
      data-points={pieces.reduce((sum, piece) => sum + piece.outer.length, 0)}
      onPointerDown={(event) => {
        const point = at(event);
        const [width, height] = size();
        event.currentTarget.setPointerCapture(event.pointerId);
        if (tool === 'move') {
          setDragging(nearestHandle(pieces, point, width, height, REACH));
        } else if (tool === 'box') {
          setCorner(point);
          setDraft([point]);
        } else {
          const first = draft[0];
          const closes =
            first !== undefined &&
            draft.length >= 3 &&
            Math.hypot((first[0] - point[0]) * width, (first[1] - point[1]) * height) <= REACH;
          if (closes) closeDraft(draft);
          else setDraft([...draft, point]);
        }
      }}
      onPointerMove={(event) => {
        const point = at(event);
        if (tool === 'move' && dragging) onChange(movePoint(pieces, dragging, point));
        if (tool === 'box' && corner) {
          setDraft(boxPiece(corner, point)?.outer.concat([corner]) ?? [corner]);
        }
      }}
      onPointerUp={(event) => {
        setDragging(null);
        if (tool === 'box' && corner) {
          const made = boxPiece(corner, at(event));
          if (made) onChange([...pieces, made]);
          setCorner(null);
          setDraft([]);
        }
      }}
      onDoubleClick={() => {
        // The second click of a double-click has already added a point; drop it.
        if (tool === 'polygon') closeDraft(draft.slice(0, -1));
      }}
    />
  );
}
