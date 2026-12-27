import { api, type ShowNode } from './api/client';
import { statusText } from './frames';

interface Props {
  shows: ShowNode[];
  selected: number | null;
  onSelect: (shotId: number) => void;
  onRunSequence: (sequenceId: number) => void;
  onReviewSequence: (sequenceId: number) => void;
}

export function ShotTree(props: Props) {
  const { shows, selected, onSelect, onRunSequence, onReviewSequence } = props;
  if (shows.length === 0) return <p className="hint">No shots yet. Use “Add shots”.</p>;
  return (
    <ul className="tree">
      {shows.map((show) => (
        <li key={show.id}>
          <strong>{show.code}</strong>
          <ul>
            {show.sequences.map((sequence) => (
              <li key={sequence.id}>
                {sequence.code}{' '}
                <button
                  type="button"
                  className="small"
                  title="Find and annotate the roto and paint work of every shot in this sequence"
                  onClick={() => onRunSequence(sequence.id)}
                >
                  Annotate all
                </button>{' '}
                <button
                  type="button"
                  className="small"
                  title="See which shots need a look, and approve the sequence"
                  onClick={() => onReviewSequence(sequence.id)}
                >
                  Review
                </button>
                <ul>
                  {sequence.shots.map(({ shot, job, pipeline_job: run }) => (
                    <li key={shot.id}>
                      <button
                        type="button"
                        className={shot.id === selected ? 'shot selected' : 'shot'}
                        onClick={() => onSelect(shot.id)}
                      >
                        {shot.status !== 'ingesting' && shot.first_frame != null && (
                          <img
                            src={api.frameUrl(shot.id, shot.first_frame, 'thumb', job?.id ?? 0)}
                            alt=""
                          />
                        )}
                        <span>{shot.code}</span>
                        <span className="badge">
                          {statusText(
                            shot.status ?? 'new',
                            shot.status === 'processing' ? run?.progress : job?.progress,
                          )}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}
