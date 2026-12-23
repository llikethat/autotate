import type { Review } from './api/client';
import { TASK_COLORS, taskName } from './taskColors';

interface Props {
  review: Review;
  frame: number;
  onFrame: (frame: number) => void;
}

/** What the pipeline proposed: annotations of the current frame, and the shot's flags. */
export function Proposals({ review, frame, onFrame }: Props) {
  const here = review.annotations.filter((annotation) => annotation.frame === frame);
  const isKeyframe = review.keyframes.includes(frame);
  if (review.keyframes.length === 0) return null;
  return (
    <section>
      <h3>Annotations on frame {frame}</h3>
      {!isKeyframe && <p className="hint">Annotations are on keyframes. Pick one above.</p>}
      {isKeyframe && here.length === 0 && <p className="hint">None on this keyframe.</p>}
      {here.length > 0 && (
        <table className="tasks">
          <thead>
            <tr>
              <th>Region</th>
              <th>Task</th>
              <th>Instruction</th>
              <th>Difficulty</th>
              <th>Confidence</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {here.map((annotation) => (
              <tr key={annotation.id}>
                <td>
                  <span
                    className="swatch"
                    style={{ background: TASK_COLORS[annotation.task_type] }}
                  />
                  {annotation.label}
                  {annotation.depth_order != null && (
                    <span className="hint"> depth {annotation.depth_order}</span>
                  )}
                </td>
                <td>{taskName(annotation.task_type)}</td>
                <td>{annotation.instruction}</td>
                <td>
                  {annotation.complexity}
                  {(annotation.complexity_reasons ?? []).length > 0 && (
                    <span className="hint">
                      {' '}
                      {(annotation.complexity_reasons ?? []).map(taskName).join(', ')}
                    </span>
                  )}
                </td>
                <td>{Math.round(annotation.confidence * 100)}%</td>
                <td>{annotation.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {review.flags.length > 0 && (
        <>
          <h3>Not in scope — confirm with supervisor</h3>
          <ul className="flags">
            {review.flags.map((flag) => (
              <li key={flag.id}>
                <button type="button" className="small" onClick={() => onFrame(flag.frame)}>
                  {flag.frame}
                </button>{' '}
                {flag.note}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
