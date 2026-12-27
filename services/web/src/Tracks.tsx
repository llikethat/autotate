import type { Review } from './api/client';
import { TASK_COLORS } from './taskColors';

interface Props {
  review: Review;
  first: number;
  last: number;
  frame: number;
  onFrame: (frame: number) => void;
}

/** One row per tracked object, with a bar for every range of frames it is visible on. */
export function Tracks({ review, first, last, frame, onFrame }: Props) {
  if (review.tracks.length === 0) return null;
  const span = Math.max(1, last - first);
  const position = (n: number) => `${((n - first) / span) * 100}%`;
  return (
    <div className="tracks" aria-label="Tracks">
      {review.tracks.map((track) => {
        const sample = review.annotations.find((a) => a.track_id === track.id);
        const colour = sample ? TASK_COLORS[sample.task_type] : '#d4d4d8';
        return (
          <div key={track.id} className="track">
            <span className="track-name">{sample?.label ?? `track ${track.id}`}</span>
            <div
              className="track-bar"
              onClick={(event) => {
                const box = event.currentTarget.getBoundingClientRect();
                onFrame(Math.round(first + ((event.clientX - box.left) / box.width) * span));
              }}
            >
              {track.visible_ranges.map(([start, end]) => (
                <span
                  key={start}
                  className="track-range"
                  title={`${start}–${end}`}
                  style={{
                    left: position(start),
                    width: `max(2px, calc(${position(end)} - ${position(start)}))`,
                    background: colour,
                  }}
                />
              ))}
              <span className="track-cursor" style={{ left: position(frame) }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}
