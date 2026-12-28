import { useState } from 'react';

import { api, type Annotation, type Flag, type Review, type TaskType } from './api/client';
import type { Piece, Tool } from './outline';
import { TASK_COLORS, TASK_TYPES, taskName } from './taskColors';

/** The annotation being corrected or drawn. `id` is null for a new one. */
export interface Draft {
  id: number | null;
  pieces: Piece[];
  tool: Tool;
  task_type: TaskType;
  label: string;
  instruction: string;
  /** How many pieces the saved outline has. A piece drawn after them is a rough region. */
  saved: number;
}

export function draftOf(annotation: Annotation): Draft {
  const { id, task_type, label, instruction, polygon } = annotation;
  return {
    id,
    pieces: polygon,
    tool: 'move',
    task_type,
    label,
    instruction,
    saved: polygon.length,
  };
}

export const NEW_DRAFT: Draft = {
  id: null,
  pieces: [],
  tool: 'polygon',
  task_type: 'roto',
  label: '',
  instruction: '',
  saved: 0,
};

const TOOLS: [Tool, string][] = [
  ['move', 'Move points'],
  ['polygon', 'Draw polygon'],
  ['box', 'Draw box'],
];

interface Props {
  shotId: number;
  review: Review;
  frame: number;
  draft: Draft | null;
  onDraft: (draft: Draft | null) => void;
  onFrame: (frame: number) => void;
  onChanged: () => void;
}

function DraftForm(props: {
  shotId: number;
  frame: number;
  draft: Draft;
  onDraft: (draft: Draft | null) => void;
  onChanged: () => void;
}) {
  const { shotId, frame, draft, onDraft, onChanged } = props;
  const [error, setError] = useState('');
  const ready = draft.pieces.length > 0 && draft.label.trim() && draft.instruction.trim();
  const [solving, setSolving] = useState(false);
  const rough = draft.id !== null ? draft.pieces[draft.saved] : undefined;
  const solve = (mode: 'add' | 'remove') => {
    if (draft.id === null || !rough) return;
    setSolving(true);
    setError('');
    api
      .refineAnnotation(draft.id, mode, rough)
      .then((solved) => {
        onDraft(draftOf(solved));
        onChanged();
      })
      .catch((problem: Error) => setError(problem.message))
      .finally(() => setSolving(false));
  };
  const save = () => {
    const fields = {
      task_type: draft.task_type,
      label: draft.label.trim(),
      instruction: draft.instruction.trim(),
      polygon: draft.pieces,
    };
    const saved =
      draft.id === null
        ? api.addAnnotation(shotId, { ...fields, frame, complexity: 'medium' })
        : api.editAnnotation(draft.id, fields);
    saved
      .then(() => {
        onDraft(null);
        onChanged();
      })
      .catch((problem: Error) => setError(problem.message));
  };
  return (
    <form
      className="draft"
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <h3>{draft.id === null ? `New region on frame ${frame}` : 'Correct this region'}</h3>
      <div className="row">
        {TOOLS.map(([tool, name]) => (
          <button
            key={tool}
            type="button"
            className={draft.tool === tool ? 'small selected' : 'small'}
            onClick={() => onDraft({ ...draft, tool })}
          >
            {name}
          </button>
        ))}
        <button type="button" className="small" onClick={() => onDraft({ ...draft, pieces: [] })}>
          Clear outline
        </button>
      </div>
      <p className="hint">
        Polygon: click each point, then double-click or click the first point to close. Box: drag.
      </p>
      {draft.id !== null && (
        <div className="row">
          <button
            type="button"
            className="small"
            disabled={!rough || solving}
            onClick={() => solve('add')}
          >
            Add this area
          </button>
          <button
            type="button"
            className="small"
            disabled={!rough || solving}
            onClick={() => solve('remove')}
          >
            Remove this area
          </button>
          <span className="hint">
            {solving
              ? 'Solving…'
              : 'Draw a rough polygon or box over an area, then add it to the region or remove it. The model finds the exact edge and the result is saved at once.'}
          </span>
        </div>
      )}
      <div className="row">
        <label>
          Task
          <select
            value={draft.task_type}
            onChange={(event) => onDraft({ ...draft, task_type: event.target.value as TaskType })}
          >
            {TASK_TYPES.map((type) => (
              <option key={type} value={type}>
                {taskName(type)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Label
          <input
            value={draft.label}
            maxLength={256}
            onChange={(event) => onDraft({ ...draft, label: event.target.value })}
          />
        </label>
      </div>
      <label htmlFor="draft-instruction">Instruction for the artist</label>
      <textarea
        id="draft-instruction"
        rows={2}
        value={draft.instruction}
        onChange={(event) => onDraft({ ...draft, instruction: event.target.value })}
      />
      <div className="row">
        <button type="submit" disabled={!ready}>
          Save
        </button>
        <button type="button" onClick={() => onDraft(null)}>
          Cancel
        </button>
        {error && <span className="error">{error}</span>}
      </div>
    </form>
  );
}

function FlagRow({
  flag,
  onFrame,
  onChanged,
}: { flag: Flag } & Pick<Props, 'onFrame' | 'onChanged'>) {
  const [converting, setConverting] = useState(false);
  const [type, setType] = useState<TaskType>('paint_object');
  const [phrase, setPhrase] = useState('');
  const [error, setError] = useState('');
  const fail = (problem: Error) => setError(problem.message);
  return (
    <li>
      <button type="button" className="small" onClick={() => onFrame(flag.frame)}>
        {flag.frame}
      </button>{' '}
      {flag.note}{' '}
      {!converting && (
        <>
          <button type="button" className="small" onClick={() => setConverting(true)}>
            Convert to task
          </button>
          <button
            type="button"
            className="small"
            onClick={() => api.dismissFlag(flag.id).then(onChanged).catch(fail)}
          >
            Dismiss
          </button>
        </>
      )}
      {converting && (
        <form
          className="row"
          onSubmit={(event) => {
            event.preventDefault();
            api.convertFlag(flag.id, type, phrase.trim()).then(onChanged).catch(fail);
          }}
        >
          <select
            aria-label="Task type"
            value={type}
            onChange={(event) => setType(event.target.value as TaskType)}
          >
            {TASK_TYPES.map((name) => (
              <option key={name} value={name}>
                {taskName(name)}
              </option>
            ))}
          </select>
          <input
            aria-label="What to find, 1 to 5 words"
            placeholder="what to find, 1 to 5 words"
            value={phrase}
            onChange={(event) => setPhrase(event.target.value)}
          />
          <button type="submit" className="small" disabled={!phrase.trim()}>
            Add task
          </button>
          <button type="button" className="small" onClick={() => setConverting(false)}>
            Cancel
          </button>
        </form>
      )}
      {error && <span className="error"> {error}</span>}
    </li>
  );
}

/** Annotations of the current frame with approve, reject and edit, and the shot's flags. */
export function ReviewPanel(props: Props) {
  const { shotId, review, frame, draft, onDraft, onFrame, onChanged } = props;
  const [error, setError] = useState('');
  const here = review.annotations.filter((annotation) => annotation.frame === frame);
  const proposed = review.annotations.filter((a) => a.status === 'proposed').length;
  const fail = (problem: Error) => setError(problem.message);
  const setStatus = (id: number, status: Annotation['status']) =>
    api.editAnnotation(id, { status }).then(onChanged).catch(fail);
  if (review.keyframes.length === 0 && review.annotations.length === 0) return null;
  return (
    <section>
      <div className="row">
        <h3>Annotations on frame {frame}</h3>
        <button
          type="button"
          className="small"
          disabled={draft !== null}
          onClick={() => onDraft(NEW_DRAFT)}
        >
          Draw a region
        </button>
        <button
          type="button"
          className="small"
          disabled={proposed === 0}
          onClick={() => {
            const question = `Approve all ${proposed} proposed annotations of this shot?`;
            if (window.confirm(question)) api.approveShot(shotId).then(onChanged).catch(fail);
          }}
        >
          Approve all ({proposed})
        </button>
        {error && <span className="error">{error}</span>}
      </div>
      {draft && (
        <DraftForm
          shotId={shotId}
          frame={frame}
          draft={draft}
          onDraft={onDraft}
          onChanged={onChanged}
        />
      )}
      {here.length === 0 && <p className="hint">None on this frame. Keyframes are listed above.</p>}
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
              <th />
            </tr>
          </thead>
          <tbody>
            {here.map((annotation) => (
              <tr key={annotation.id} className={draft?.id === annotation.id ? 'selected' : ''}>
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
                <td>
                  {annotation.status}
                  {annotation.source === 'human' && <span className="hint"> edited</span>}
                </td>
                <td>
                  <button
                    type="button"
                    className="small"
                    disabled={annotation.status === 'approved'}
                    onClick={() => setStatus(annotation.id, 'approved')}
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    className="small"
                    disabled={annotation.status === 'rejected'}
                    onClick={() => setStatus(annotation.id, 'rejected')}
                  >
                    Reject
                  </button>
                  <button
                    type="button"
                    className="small"
                    disabled={draft !== null}
                    onClick={() => onDraft(draftOf(annotation))}
                  >
                    Edit
                  </button>
                </td>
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
              <FlagRow key={flag.id} flag={flag} onFrame={onFrame} onChanged={onChanged} />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
