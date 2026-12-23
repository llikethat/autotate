import { api, type ShowNode } from './api/client';
import { statusText } from './frames';

interface Props {
  shows: ShowNode[];
  selected: number | null;
  onSelect: (shotId: number) => void;
}

export function ShotTree({ shows, selected, onSelect }: Props) {
  if (shows.length === 0) return <p className="hint">No shots yet. Use “Add shots”.</p>;
  return (
    <ul className="tree">
      {shows.map((show) => (
        <li key={show.id}>
          <strong>{show.code}</strong>
          <ul>
            {show.sequences.map((sequence) => (
              <li key={sequence.id}>
                {sequence.code}
                <ul>
                  {sequence.shots.map(({ shot, job }) => (
                    <li key={shot.id}>
                      <button
                        type="button"
                        className={shot.id === selected ? 'shot selected' : 'shot'}
                        onClick={() => onSelect(shot.id)}
                      >
                        {shot.status === 'ingested' && shot.first_frame != null && (
                          <img
                            src={api.frameUrl(shot.id, shot.first_frame, 'thumb', job?.id ?? 0)}
                            alt=""
                          />
                        )}
                        <span>{shot.code}</span>
                        <span className="badge">
                          {statusText(shot.status ?? 'new', job?.progress)}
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
