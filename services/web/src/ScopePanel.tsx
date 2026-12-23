import { useCallback, useEffect, useState } from 'react';

import { api, type ScopeItem, type ScopeItemFields, type ShotScope } from './api/client';

const TASK_TYPES: ScopeItemFields['task_type'][] = [
  'roto',
  'garbage_matte',
  'core_matte',
  'paint_marker',
  'paint_wire_rig',
  'paint_object',
  'paint_shadow',
  'clean_plate',
  'paint_cleanup',
  'other',
];
const POLL_MS = 1500;

const label = (value: string) => value.replaceAll('_', ' ');

function LevelText(props: {
  level: ShotScope['levels'][number];
  onSaved: () => void;
  onError: (message: string) => void;
}) {
  const { level, onSaved, onError } = props;
  const [text, setText] = useState(level.text);
  const changed = text !== level.text;
  return (
    <div className="level">
      <label htmlFor={`scope-${level.level}`}>Scope for this {level.level}</label>
      <textarea
        id={`scope-${level.level}`}
        rows={4}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <button
        type="button"
        disabled={!changed}
        onClick={() => {
          api
            .saveScope(level.level, level.owner_id, text)
            .then(onSaved)
            .catch((problem: Error) => onError(problem.message));
        }}
      >
        {changed ? `Save ${level.level} scope` : 'Saved'}
      </button>
    </div>
  );
}

function ItemRow(props: {
  item: ScopeItem | null;
  onSave: (fields: ScopeItemFields) => Promise<unknown>;
  onDelete?: () => void;
}) {
  const { item, onSave, onDelete } = props;
  const empty: ScopeItemFields = {
    task_type: 'roto',
    target_phrase: '',
    description: '',
    priority: 1,
  };
  const [fields, setFields] = useState<ScopeItemFields>(item ?? empty);
  const changed =
    !item ||
    (Object.keys(empty) as (keyof ScopeItemFields)[]).some((key) => fields[key] !== item[key]);
  const name = item ? `task ${item.id}` : 'new task';
  return (
    <tr>
      <td>
        <select
          aria-label={`Type of ${name}`}
          value={fields.task_type}
          onChange={(event) =>
            setFields({ ...fields, task_type: event.target.value as ScopeItemFields['task_type'] })
          }
        >
          {TASK_TYPES.map((type) => (
            <option key={type} value={type}>
              {label(type)}
            </option>
          ))}
        </select>
      </td>
      <td>
        <input
          aria-label={`Target of ${name}`}
          placeholder="what to find, 1 to 5 words"
          value={fields.target_phrase}
          onChange={(event) => setFields({ ...fields, target_phrase: event.target.value })}
        />
      </td>
      <td className="wide">
        <input
          aria-label={`Description of ${name}`}
          value={fields.description}
          onChange={(event) => setFields({ ...fields, description: event.target.value })}
        />
      </td>
      <td>
        <input
          aria-label={`Priority of ${name}`}
          type="number"
          min={1}
          value={fields.priority}
          onChange={(event) => setFields({ ...fields, priority: Number(event.target.value) })}
        />
      </td>
      <td>{item ? item.source_level : ''}</td>
      <td>
        <button
          type="button"
          disabled={!changed || !fields.target_phrase.trim()}
          onClick={() => {
            void onSave(fields).then(() => {
              if (!item) setFields(empty);
            });
          }}
        >
          {item ? 'Save' : 'Add'}
        </button>
        {onDelete && (
          <button type="button" onClick={onDelete}>
            Delete
          </button>
        )}
      </td>
    </tr>
  );
}

export function ScopePanel({ shotId, ingested }: { shotId: number; ingested: boolean }) {
  const [scope, setScope] = useState<ShotScope | null>(null);
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const busy = scope?.job?.state === 'queued' || scope?.job?.state === 'running';

  useEffect(() => {
    let current = true;
    const load = () => {
      api
        .scope(shotId)
        .then((next) => {
          if (current) setScope(next);
        })
        .catch((problem: Error) => {
          if (current) setError(problem.message);
        });
    };
    load();
    const timer = busy ? setInterval(load, POLL_MS) : undefined;
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [shotId, version, busy]);

  const change = (request: Promise<unknown>) => {
    setError('');
    return request.then(refresh).catch((problem: Error) => {
      setError(problem.message);
      throw problem;
    });
  };
  const act = (request: Promise<unknown>) => void change(request).catch(() => undefined);

  if (!scope) return error ? <p className="error">{error}</p> : null;

  return (
    <section>
      <h3>Scope of work</h3>
      <p className="hint">
        Shot text overrides sequence text, which overrides show text, where they conflict.
      </p>
      <div className="levels">
        {scope.levels.map((level) => (
          <LevelText
            key={`${level.level}-${level.owner_id}`}
            level={level}
            onSaved={refresh}
            onError={setError}
          />
        ))}
      </div>
      {scope.fetched && (
        <p>
          <span className="hint">From the scope source:</span> {scope.fetched}
        </p>
      )}
      <details>
        <summary>Effective scope for this shot</summary>
        <pre>{scope.effective || 'No scope yet.'}</pre>
      </details>
      <div className="row">
        <button
          type="button"
          disabled={busy || !ingested}
          onClick={() => {
            const replace =
              scope.items.length === 0 ||
              window.confirm('This replaces the tasks below, including your changes. Continue?');
            if (replace) act(api.parseScope(shotId));
          }}
        >
          Find roto and paint work
        </button>
        <span role="status">{busy ? 'Reading the scope…' : (scope.note ?? '')}</span>
        {!ingested && <span className="hint">Available after ingest.</span>}
        {scope.job?.state === 'failed' && <span className="error">{scope.job.error}</span>}
      </div>
      {error && <p className="error">{error}</p>}
      <table className="tasks">
        <thead>
          <tr>
            <th>Task</th>
            <th>Target</th>
            <th>Description</th>
            <th>Priority</th>
            <th>From</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {scope.items.map((item) => (
            <ItemRow
              key={JSON.stringify(item)}
              item={item}
              onSave={(fields) => change(api.updateItem(item.id, fields))}
              onDelete={() => act(api.deleteItem(item.id))}
            />
          ))}
          <ItemRow item={null} onSave={(fields) => change(api.addItem(shotId, fields))} />
        </tbody>
      </table>
    </section>
  );
}
