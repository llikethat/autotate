import { useCallback, useEffect, useState } from 'react';

import { api, type Review, type ShotDetail } from './api/client';
import { nearestFrame, statusText, stepFrame } from './frames';
import { Editor } from './Editor';
import { Overlay } from './Overlay';
import { References } from './References';
import { ReviewPanel, type Draft } from './ReviewPanel';
import { ScopePanel } from './ScopePanel';
import { TASK_COLORS } from './taskColors';
import { Tracks } from './Tracks';

const DEFAULT_FPS = 24;

/** One line telling the user what to do next on this shot. */
function nextStep(status: string, review: Review | null): string {
  if (!review || review.keyframes.length === 0) {
    return 'Step 1: type the scope of work below, then annotate.';
  }
  const proposed = review.annotations.filter((a) => a.status === 'proposed').length;
  if (proposed > 0)
    return `Step 2: review ${proposed} proposed region${proposed === 1 ? '' : 's'}.`;
  if (status === 'approved') return 'Step 3: everything is reviewed. Open Export for the brief.';
  return 'Nothing to review. Draw a region, or change the scope and annotate again.';
}
const PRELOAD = 8;

function Details({ detail }: { detail: ShotDetail }) {
  const { shot, frames } = detail;
  const rows: [string, string][] = [
    ['Plate', shot.plate_path],
    ['Format', shot.format_info ?? '-'],
    ['Resolution', shot.width ? `${shot.width} × ${shot.height}` : '-'],
    ['Frame range', shot.first_frame == null ? '-' : `${shot.first_frame}–${shot.last_frame}`],
    ['Frames', `${frames.length}`],
    ['Frame rate', shot.fps ? `${Math.round(shot.fps * 1000) / 1000} fps` : 'not stored in file'],
    ['Colour space', shot.colorspace ?? 'automatic'],
  ];
  return (
    <dl className="details">
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function ColorspaceForm({ detail, onQueued }: { detail: ShotDetail; onQueued: () => void }) {
  const [value, setValue] = useState(detail.shot.colorspace ?? '');
  const [error, setError] = useState('');
  return (
    <form
      className="row"
      onSubmit={(event) => {
        event.preventDefault();
        setError('');
        api
          .ingestAgain(detail.shot.id, value.trim() || null)
          .then(onQueued)
          .catch((problem: Error) => setError(problem.message));
      }}
    >
      <label>
        Colour space
        <input
          list="colorspaces"
          value={value}
          placeholder="automatic"
          onChange={(event) => setValue(event.target.value)}
        />
      </label>
      <button type="submit">Ingest again</button>
      {error && <span className="error">{error}</span>}
    </form>
  );
}

interface PlayerProps {
  detail: ShotDetail;
  review: Review | null;
  onChanged: () => void;
  onFrameShown: (frame: number) => void;
}

function Player({ detail, review, onChanged, onFrameShown }: PlayerProps) {
  const { shot, frames, job } = detail;
  const [frame, setFrameNumber] = useState(frames[0] ?? 0);
  const [playing, setPlaying] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [keyError, setKeyError] = useState('');
  // An outline belongs to one frame, so moving to another frame ends the edit.
  const setFrame = useCallback((next: number | ((frame: number) => number)) => {
    setDraft(null);
    setFrameNumber(next);
  }, []);
  const version = job?.id ?? 0;
  const current = nearestFrame(frames, frame);
  const url = useCallback(
    (n: number) => api.frameUrl(shot.id, n, 'proxy', version),
    [shot.id, version],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      // Keys typed into a form field belong to it, and Space on a button presses the button.
      const target = event.target as HTMLElement;
      if (target.closest('textarea, select, input:not([type="range"])')) return;
      if (event.key === ' ' && target.closest('button, summary')) return;
      const step = event.shiftKey ? 10 : 1;
      if (event.key === 'ArrowRight') setFrame((f) => stepFrame(frames, f, step));
      else if (event.key === 'ArrowLeft') setFrame((f) => stepFrame(frames, f, -step));
      else if (event.key === ' ') setPlaying((p) => !p);
      else return;
      event.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [frames, setFrame]);

  useEffect(() => onFrameShown(current), [current, onFrameShown]);

  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(
      () => {
        setFrame((f) =>
          f === frames[frames.length - 1] ? (frames[0] ?? f) : stepFrame(frames, f, 1),
        );
      },
      1000 / (shot.fps ?? DEFAULT_FPS),
    );
    return () => clearInterval(timer);
  }, [playing, frames, shot.fps, setFrame]);

  useEffect(() => {
    for (let ahead = 1; ahead <= PRELOAD; ahead += 1) {
      new Image().src = url(stepFrame(frames, current, ahead));
    }
  }, [current, frames, url]);

  const deleteKeyframe = (key: number) => {
    const count = review?.annotations.filter((a) => a.frame === key).length ?? 0;
    const question =
      `Delete keyframe ${key}?` +
      (count > 0 ? ` Its ${count} annotation${count === 1 ? '' : 's'} will be deleted too.` : '');
    if (!window.confirm(question)) return;
    setKeyError('');
    api
      .deleteKeyframe(shot.id, key)
      .then(onChanged)
      .catch((problem: Error) => setKeyError(problem.message));
  };

  return (
    <div className="review">
      <div className="review-main">
        <div className="stage">
          <img className="plate" src={url(current)} alt={`${shot.code} frame ${current}`} />
          {review && (
            <Overlay
              annotations={review.annotations.filter(
                (a) => a.frame === current && a.id !== draft?.id && a.status !== 'rejected',
              )}
              flags={review.flags.filter((f) => f.frame === current)}
              selected={selected}
              onSelect={setSelected}
            />
          )}
          {draft && (
            <Editor
              pieces={draft.pieces}
              tool={draft.tool}
              colour={TASK_COLORS[draft.task_type]}
              onChange={(pieces) => setDraft({ ...draft, pieces })}
            />
          )}
        </div>
        <div className="row">
          <button type="button" onClick={() => setPlaying((p) => !p)}>
            {playing ? 'Pause' : 'Play'}
          </button>
          <input
            className="scrubber"
            type="range"
            aria-label="Timeline"
            min={frames[0]}
            max={frames[frames.length - 1]}
            value={current}
            onChange={(event) => setFrame(nearestFrame(frames, Number(event.target.value)))}
          />
          <strong className="frame-number">{current}</strong>
        </div>
        <p className="hint">
          ←/→ one frame, with Shift ten frames, Space plays. Click a region on the picture to select
          it.
        </p>
        {review && review.keyframes.length > 0 && (
          <div className="row">
            <span className="hint">Keyframes</span>
            {review.keyframes.map((key) => (
              <span key={key} className="chip">
                <button
                  type="button"
                  className={key === current ? 'small selected' : 'small'}
                  title={`Go to keyframe ${key}`}
                  onClick={() => {
                    setPlaying(false);
                    setFrame(key);
                  }}
                >
                  {key}
                </button>
                {review.keyframes.length > 1 && (
                  <button
                    type="button"
                    className="small remove"
                    title={`Delete keyframe ${key}`}
                    aria-label={`Delete keyframe ${key}`}
                    onClick={() => deleteKeyframe(key)}
                  >
                    ×
                  </button>
                )}
              </span>
            ))}
            {keyError && <span className="error">{keyError}</span>}
          </div>
        )}
        {review && (
          <Tracks
            review={review}
            first={frames[0] ?? current}
            last={frames[frames.length - 1] ?? current}
            frame={current}
            onFrame={(wanted) => setFrame(nearestFrame(frames, wanted))}
          />
        )}
      </div>
      {review && (
        <ReviewPanel
          selected={selected}
          onSelect={setSelected}
          shotId={shot.id}
          review={review}
          frame={current}
          draft={draft}
          onDraft={(next) => {
            if (next) setPlaying(false);
            setDraft(next);
          }}
          onFrame={setFrame}
          onChanged={onChanged}
        />
      )}
    </div>
  );
}

export function Viewer({ shotId }: { shotId: number }) {
  const [detail, setDetail] = useState<ShotDetail | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    api
      .shot(shotId)
      .then((next) => {
        setDetail(next);
        setError('');
      })
      .catch((problem: Error) => setError(problem.message));
  }, [shotId]);

  useEffect(() => load(), [load]);

  const active = (state: string | undefined) => state === 'queued' || state === 'running';
  const busy = active(detail?.job?.state);
  const run = detail?.pipeline_job;
  const annotating = active(run?.state);
  const [review, setReview] = useState<Review | null>(null);
  const [runError, setRunError] = useState('');
  const [shown, setShown] = useState<number | null>(null);
  const [edits, setEdits] = useState(0);

  useEffect(() => {
    let current = true;
    api
      .review(shotId)
      .then((next) => {
        if (current) setReview(next);
      })
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [shotId, run?.id, run?.state, edits]);

  const onChanged = useCallback(() => {
    setEdits((count) => count + 1);
    load();
  }, [load]);

  useEffect(() => {
    if (!busy && !annotating) return;
    const timer = setInterval(load, 1000);
    return () => clearInterval(timer);
  }, [busy, annotating, load]);

  if (error) return <p className="error">{error}</p>;
  if (!detail) return <p>Loading…</p>;
  const { shot, job, frames } = detail;
  return (
    <section>
      <h2>
        {shot.code} <span className="badge">{statusText(shot.status ?? 'new', job?.progress)}</span>
      </h2>
      {job?.state === 'failed' && job.error && <p className="error">{job.error}</p>}
      {shot.missing_frames && shot.missing_frames.length > 0 && (
        <p className="warning">Missing frames: {shot.missing_frames.join(', ')}</p>
      )}
      <div className="row actions">
        <button
          type="button"
          className="primary"
          disabled={busy || annotating || shot.first_frame == null}
          onClick={() => {
            setRunError('');
            api
              .runShot(shot.id)
              .then(load)
              .catch((problem: Error) => setRunError(problem.message));
          }}
        >
          {review && review.keyframes.length > 0 ? 'Annotate again' : 'Annotate this shot'}
        </button>
        {annotating && <progress value={run?.progress ?? 0} max={1} aria-label="Annotating" />}
        <span role="status">
          {annotating ? `Annotating ${Math.round((run?.progress ?? 0) * 100)}%` : ''}
        </span>
        <span className="hint">{nextStep(shot.status ?? 'new', review)}</span>
        {run?.state === 'failed' && <span className="error">{run.error}</span>}
        {runError && <span className="error">{runError}</span>}
      </div>
      {!busy && frames.length > 0 && (
        <Player
          key={`${shot.id}-${job?.id}`}
          detail={detail}
          review={review}
          onChanged={onChanged}
          onFrameShown={setShown}
        />
      )}
      <ScopePanel shotId={shot.id} ingested={shot.first_frame != null} />
      {frames.length > 0 && <References shotId={shot.id} frame={shown} />}
      <details className="references">
        <summary>Shot details and colour space</summary>
        <Details detail={detail} />
        <ColorspaceForm key={shot.id} detail={detail} onQueued={load} />
      </details>
    </section>
  );
}
