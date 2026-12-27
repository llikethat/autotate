import { useCallback, useEffect, useState } from 'react';

import { api, type ExportState, type ShowNode } from './api/client';
import { EXPORT_FILE_NAMES, exportActive, exportText } from './exportStatus';

interface Props {
  shows: ShowNode[];
}

/** Choose shots, make their brief, JSON and annotated frames, and download them. */
export function Export({ shows }: Props) {
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const [states, setStates] = useState<Map<number, ExportState>>(new Map());
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(() => {
    api
      .exports()
      .then((list) => setStates(new Map(list.map((state) => [state.shot_id, state]))))
      .catch((problem: Error) => setError(problem.message));
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [load]);

  const approved = (shotId: number) => states.get(shotId)?.approved ?? 0;
  const choose = (shotIds: number[], on: boolean) => {
    const next = new Set(chosen);
    for (const id of shotIds) {
      if (on && approved(id) > 0) next.add(id);
      else next.delete(id);
    }
    setChosen(next);
  };

  const generate = () => {
    setError('');
    setMessage('');
    api
      .exportShots([...chosen])
      .then((run) => {
        const skipped = run.skipped.map((s) => `${s.code}: ${s.reason}`).join('; ');
        setMessage(
          `Started ${run.jobs.length} export${run.jobs.length === 1 ? '' : 's'}.` +
            (skipped ? ` Skipped ${skipped}.` : ''),
        );
        setChosen(new Set());
        load();
      })
      .catch((problem: Error) => setError(problem.message));
  };

  return (
    <section>
      <h2>Export</h2>
      <p className="hint">
        Only approved annotations are exported. Each shot gets a PDF brief, a JSON file and a zip of
        annotated frames.
      </p>
      <div className="row">
        <button type="button" disabled={chosen.size === 0} onClick={generate}>
          Generate ({chosen.size})
        </button>
        {message && <span role="status">{message}</span>}
        {error && <span className="error">{error}</span>}
      </div>
      {shows.length === 0 && <p className="hint">No shots yet. Use “Add shots”.</p>}
      {shows.map((show) =>
        show.sequences.map((sequence) => {
          const ready = sequence.shots.map(({ shot }) => shot.id).filter((id) => approved(id) > 0);
          return (
            <div key={sequence.id}>
              <h3>
                {show.code} / {sequence.code}
              </h3>
              <label>
                <input
                  type="checkbox"
                  disabled={ready.length === 0}
                  checked={ready.length > 0 && ready.every((id) => chosen.has(id))}
                  onChange={(event) => choose(ready, event.target.checked)}
                />
                All shots with approved annotations
              </label>
              <table className="tasks">
                <thead>
                  <tr>
                    <th>Shot</th>
                    <th>Status</th>
                    <th>Approved</th>
                    <th>Export</th>
                    <th>Download</th>
                  </tr>
                </thead>
                <tbody>
                  {sequence.shots.map(({ shot }) => {
                    const state = states.get(shot.id);
                    const failed = state?.job?.state === 'failed';
                    return (
                      <tr key={shot.id}>
                        <td>
                          <label>
                            <input
                              type="checkbox"
                              disabled={approved(shot.id) === 0 || exportActive(state?.job)}
                              checked={chosen.has(shot.id)}
                              onChange={(event) => choose([shot.id], event.target.checked)}
                            />
                            {shot.code}
                          </label>
                        </td>
                        <td>{(shot.status ?? 'new').replace('_', ' ')}</td>
                        <td>
                          {approved(shot.id) || <span className="hint">nothing approved</span>}
                        </td>
                        <td className={failed ? 'error' : undefined}>{exportText(state?.job)}</td>
                        <td>
                          {state?.job?.state === 'succeeded' &&
                            state.files.map((name) => (
                              <a key={name} href={api.exportUrl(shot.id, name)} download>
                                {EXPORT_FILE_NAMES[name]}
                              </a>
                            ))}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          );
        }),
      )}
    </section>
  );
}
