import { useCallback, useEffect, useState } from 'react';

import { api, type ShotReviewSummary } from './api/client';

interface Props {
  sequenceId: number;
  code: string;
  onOpen: (shotId: number) => void;
}

/** A sequence's shots, least certain first, and approval of the whole sequence at once. */
export function SequenceReview({ sequenceId, code, onOpen }: Props) {
  const [rows, setRows] = useState<ShotReviewSummary[]>([]);
  const [minimum, setMinimum] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(() => {
    api
      .sequenceReview(sequenceId)
      .then(setRows)
      .catch((problem: Error) => setError(problem.message));
  }, [sequenceId]);
  useEffect(() => load(), [load]);

  const threshold = minimum.trim() === '' ? null : Number(minimum) / 100;
  const valid = threshold === null || (threshold >= 0 && threshold <= 1);
  const proposed = rows.reduce((sum, row) => sum + row.proposed, 0);

  return (
    <section>
      <h2>Sequence {code}</h2>
      <p className="hint">
        Shots with the least certain proposals are listed first. Open those; approve the rest
        together.
      </p>
      <form
        className="row"
        onSubmit={(event) => {
          event.preventDefault();
          const which =
            threshold === null
              ? `all ${proposed} proposed annotations`
              : `every proposed annotation at ${minimum}% confidence or more`;
          if (!window.confirm(`Approve ${which} in sequence ${code}?`)) return;
          setError('');
          api
            .approveSequence(sequenceId, threshold)
            .then((result) => {
              setMessage(`Approved ${result.approved} annotations.`);
              load();
            })
            .catch((problem: Error) => setError(problem.message));
        }}
      >
        <label>
          Minimum confidence (%)
          <input
            type="number"
            min={0}
            max={100}
            placeholder="none"
            value={minimum}
            onChange={(event) => setMinimum(event.target.value)}
          />
        </label>
        <button type="submit" disabled={!valid || proposed === 0}>
          Approve all
        </button>
        {message && <span role="status">{message}</span>}
        {error && <span className="error">{error}</span>}
      </form>
      <table className="tasks">
        <thead>
          <tr>
            <th>Shot</th>
            <th>Status</th>
            <th>Proposed</th>
            <th>Lowest confidence</th>
            <th>Approved</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.shot_id}>
              <td>
                <button type="button" className="small" onClick={() => onOpen(row.shot_id)}>
                  {row.code}
                </button>
              </td>
              <td>{row.status.replace('_', ' ')}</td>
              <td>{row.proposed}</td>
              <td>
                {row.lowest_confidence == null
                  ? '-'
                  : `${Math.round(row.lowest_confidence * 100)}%`}
              </td>
              <td>{row.approved}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
