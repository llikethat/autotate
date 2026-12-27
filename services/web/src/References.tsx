import { useCallback, useEffect, useState } from 'react';

import { api, type ReferenceDetail, type ReferenceRegion, type TaskType } from './api/client';
import { Editor } from './Editor';
import type { Piece, Tool } from './outline';
import { TASK_COLORS, TASK_TYPES, taskName } from './taskColors';

type Level = ReferenceDetail['reference']['level'];

interface RegionDraft {
  id: number | null;
  pieces: Piece[];
  tool: Tool;
  task_type: TaskType;
  note: string;
  phrase: string;
}

const NEW_REGION: RegionDraft = {
  id: null,
  pieces: [],
  tool: 'polygon',
  task_type: 'paint_marker',
  note: '',
  phrase: '',
};

function RegionForm(props: {
  draft: RegionDraft;
  onDraft: (draft: RegionDraft | null) => void;
  onSave: () => void;
  error: string;
}) {
  const { draft, onDraft, onSave, error } = props;
  const ready = draft.pieces.length > 0 && (draft.id === null || draft.phrase.trim() !== '');
  return (
    <form
      className="draft"
      onSubmit={(event) => {
        event.preventDefault();
        onSave();
      }}
    >
      <div className="row">
        {(['polygon', 'box', 'move'] as Tool[]).map((tool) => (
          <button
            key={tool}
            type="button"
            className={draft.tool === tool ? 'small selected' : 'small'}
            onClick={() => onDraft({ ...draft, tool })}
          >
            {tool === 'move' ? 'Move points' : `Draw ${tool}`}
          </button>
        ))}
        <button type="button" className="small" onClick={() => onDraft({ ...draft, pieces: [] })}>
          Clear outline
        </button>
      </div>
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
          What to find
          <input
            value={draft.phrase}
            placeholder={draft.id === null ? 'written by the model' : '1 to 5 words'}
            onChange={(event) => onDraft({ ...draft, phrase: event.target.value })}
          />
        </label>
      </div>
      <label htmlFor="region-note">What the artist must do</label>
      <textarea
        id="region-note"
        rows={2}
        value={draft.note}
        onChange={(event) => onDraft({ ...draft, note: event.target.value })}
      />
      <div className="row">
        <button type="submit" disabled={!ready}>
          Save region
        </button>
        <button type="button" onClick={() => onDraft(null)}>
          Cancel
        </button>
        {error && <span className="error">{error}</span>}
      </div>
    </form>
  );
}

function ReferenceCard({ detail, onChanged }: { detail: ReferenceDetail; onChanged: () => void }) {
  const { reference, regions } = detail;
  const [draft, setDraft] = useState<RegionDraft | null>(null);
  const [error, setError] = useState('');
  const fail = (problem: Error) => setError(problem.message);
  const done = () => {
    setDraft(null);
    setError('');
    onChanged();
  };
  const save = () => {
    if (!draft) return;
    const fields = { task_type: draft.task_type, polygon: draft.pieces, note: draft.note.trim() };
    const phrase = draft.phrase.trim();
    const saved =
      draft.id === null
        ? api.addRegion(reference.id, { ...fields, target_phrase: phrase || null })
        : api.editRegion(draft.id, { ...fields, target_phrase: phrase });
    saved.then(done).catch(fail);
  };
  const edit = (region: ReferenceRegion): RegionDraft => ({
    id: region.id,
    pieces: region.polygon,
    tool: 'move',
    task_type: region.task_type,
    note: region.note,
    phrase: region.target_phrase,
  });
  const shown = regions.filter((region) => region.id !== draft?.id);
  return (
    <div className="reference">
      <div className="row">
        <strong>
          Reference {reference.id} — applies to{' '}
          {reference.level === 'sequence' ? 'every shot of the sequence' : 'this shot'}
        </strong>
        <button
          type="button"
          className="small"
          disabled={draft !== null}
          onClick={() => setDraft(NEW_REGION)}
        >
          Outline a region
        </button>
        <button
          type="button"
          className="small"
          onClick={() => {
            if (
              window.confirm('Delete this reference, its regions and the tasks made from them?')
            ) {
              api.deleteReference(reference.id).then(done).catch(fail);
            }
          }}
        >
          Delete reference
        </button>
      </div>
      <div className="stage">
        <img
          className="plate"
          src={api.referenceUrl(reference.id)}
          alt={`Reference ${reference.id}`}
        />
        {shown.map((region) => (
          <Editor
            key={region.id}
            pieces={region.polygon}
            tool="move"
            colour={TASK_COLORS[region.task_type]}
          />
        ))}
        {draft && (
          <Editor
            pieces={draft.pieces}
            tool={draft.tool}
            colour={TASK_COLORS[draft.task_type]}
            onChange={(pieces) => setDraft({ ...draft, pieces })}
          />
        )}
      </div>
      {draft && <RegionForm draft={draft} onDraft={setDraft} onSave={save} error={error} />}
      {!draft && error && <p className="error">{error}</p>}
      {regions.length > 0 && (
        <table className="tasks">
          <thead>
            <tr>
              <th>What to find</th>
              <th>Task</th>
              <th>What the artist must do</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {regions.map((region) => (
              <tr key={region.id}>
                <td>
                  <span className="swatch" style={{ background: TASK_COLORS[region.task_type] }} />
                  {region.target_phrase}
                </td>
                <td>{taskName(region.task_type)}</td>
                <td>{region.note}</td>
                <td>
                  <button
                    type="button"
                    className="small"
                    disabled={draft !== null}
                    onClick={() => setDraft(edit(region))}
                  >
                    Edit
                  </button>
                  <button
                    type="button"
                    className="small"
                    onClick={() => api.deleteRegion(region.id).then(done).catch(fail)}
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

/** Reference images of a shot and its sequence (CLAUDE.md section 6b). */
export function References({ shotId, frame }: { shotId: number; frame: number | null }) {
  const [details, setDetails] = useState<ReferenceDetail[]>([]);
  const [level, setLevel] = useState<Level>('sequence');
  const [error, setError] = useState('');
  const fail = (problem: Error) => setError(problem.message);

  const load = useCallback(() => {
    api
      .references(shotId)
      .then((next) => {
        setDetails(next);
        setError('');
      })
      .catch((problem: Error) => setError(problem.message));
  }, [shotId]);
  useEffect(() => load(), [load]);

  return (
    <details className="references">
      <summary>Reference images ({details.length})</summary>
      <p className="hint">
        Show an example instead of, or as well as, writing scope: add a picture, outline what the
        artists must work on, and every shot it applies to gets that task the next time it is
        annotated.
      </p>
      <div className="row">
        <label>
          Applies to
          <select value={level} onChange={(event) => setLevel(event.target.value as Level)}>
            <option value="sequence">every shot of the sequence</option>
            <option value="shot">this shot only</option>
          </select>
        </label>
        <button
          type="button"
          disabled={frame === null}
          onClick={() => {
            if (frame !== null) api.referenceFromFrame(level, shotId, frame).then(load).catch(fail);
          }}
        >
          Use frame {frame ?? ''} as a reference
        </button>
        <label>
          or upload a picture
          <input
            type="file"
            accept="image/jpeg,image/png,image/tiff"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              if (file) api.uploadReference(level, shotId, file).then(load).catch(fail);
            }}
          />
        </label>
        {error && <span className="error">{error}</span>}
      </div>
      {details.map((detail) => (
        <ReferenceCard key={detail.reference.id} detail={detail} onChanged={load} />
      ))}
    </details>
  );
}
