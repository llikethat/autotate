import { useEffect, useRef } from 'react';

import type { Annotation, Flag } from './api/client';
import { FLAG_COLOR, TASK_COLORS } from './taskColors';

type Ring = [number, number][];

function trace(path: Path2D, ring: Ring, width: number, height: number) {
  ring.forEach(([x, y], index) => {
    if (index === 0) path.moveTo(x * width, y * height);
    else path.lineTo(x * width, y * height);
  });
  path.closePath();
}

function label(context: CanvasRenderingContext2D, text: string, x: number, y: number) {
  context.font = '13px system-ui, sans-serif';
  const width = context.measureText(text).width + 8;
  const top = Math.max(0, y - 18);
  const colour = context.strokeStyle;
  context.fillStyle = 'rgba(0, 0, 0, 0.75)';
  context.fillRect(x, top, width, 18);
  context.fillStyle = colour;
  context.fillText(text, x + 4, top + 13);
}

function outline(annotation: Annotation, width: number, height: number): Path2D {
  const path = new Path2D();
  for (const piece of annotation.polygon) {
    trace(path, piece.outer, width, height);
    for (const hole of piece.holes ?? []) trace(path, hole, width, height);
  }
  return path;
}

function draw(
  canvas: HTMLCanvasElement,
  annotations: Annotation[],
  flags: Flag[],
  selected: number | null,
) {
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const context = canvas.getContext('2d');
  if (!context) return;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  for (const annotation of annotations) {
    const colour = TASK_COLORS[annotation.task_type];
    const path = outline(annotation, width, height);
    const chosen = annotation.id === selected;
    // With one region chosen the others step back so it stands out.
    context.globalAlpha = selected === null || chosen ? 1 : 0.35;
    context.lineWidth = chosen ? 4 : 2;
    context.fillStyle = chosen ? `${colour}55` : `${colour}33`;
    // Even-odd filling leaves the holes empty.
    context.fill(path, 'evenodd');
    context.strokeStyle = colour;
    context.setLineDash(annotation.status === 'approved' ? [] : [6, 4]);
    context.stroke(path);
    context.setLineDash([]);
    label(context, annotation.label, annotation.bbox[0] * width, annotation.bbox[1] * height);
  }
  context.globalAlpha = 1;
  context.lineWidth = 2;
  for (const flag of flags) {
    const [x0, y0, x1, y1] = flag.bbox;
    context.strokeStyle = FLAG_COLOR;
    context.setLineDash([2, 4]);
    context.strokeRect(x0 * width, y0 * height, (x1 - x0) * width, (y1 - y0) * height);
    context.setLineDash([]);
    label(context, 'Not in scope', x0 * width, y0 * height);
  }
}

interface Props {
  annotations: Annotation[];
  flags: Flag[];
  selected: number | null;
  /** Called with the region under a click, or null for a click on nothing. */
  onSelect: (id: number | null) => void;
}

/** Outlines of the current frame's annotations and flags, drawn over the proxy. */
export function Overlay({ annotations, flags, selected, onSelect }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    draw(canvas, annotations, flags, selected);
    const observer = new ResizeObserver(() => draw(canvas, annotations, flags, selected));
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [annotations, flags, selected]);
  return (
    <canvas
      ref={ref}
      className="overlay pick"
      data-count={annotations.length}
      onClick={(event) => {
        const canvas = event.currentTarget;
        const context = canvas.getContext('2d');
        if (!context) return;
        const box = canvas.getBoundingClientRect();
        const x = event.clientX - box.left;
        const y = event.clientY - box.top;
        // Clicking again on overlapping regions walks through them, smallest first.
        const under = annotations
          .filter((a) => {
            context.save();
            context.setTransform(1, 0, 0, 1, 0, 0);
            const hit = context.isPointInPath(outline(a, box.width, box.height), x, y, 'evenodd');
            context.restore();
            return hit;
          })
          .sort((a, b) => area(a) - area(b));
        const at = under.findIndex((a) => a.id === selected);
        onSelect(under.length === 0 ? null : (under[(at + 1) % under.length]?.id ?? null));
      }}
    />
  );
}

function area(annotation: Annotation): number {
  const [x0, y0, x1, y1] = annotation.bbox;
  return (x1 - x0) * (y1 - y0);
}
