import { useCallback, useEffect, useState } from 'react';

import { api, type ShotDetail } from './api/client';
import { nearestFrame, statusText, stepFrame } from './frames';
import { ScopePanel } from './ScopePanel';

const DEFAULT_FPS = 24;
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

function Player({ detail }: { detail: ShotDetail }) {
  const { shot, frames, job } = detail;
  const [frame, setFrame] = useState(frames[0] ?? 0);
  const [playing, setPlaying] = useState(false);
  const version = job?.id ?? 0;
  const current = nearestFrame(frames, frame);
  const url = useCallback(
    (n: number) => api.frameUrl(shot.id, n, 'proxy', version),
    [shot.id, version],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      // Keys typed into a form field or pressed on a button belong to that control.
      const target = event.target as HTMLElement;
      if (target.closest('textarea, select, button, summary, input:not([type="range"])')) return;
      const step = event.shiftKey ? 10 : 1;
      if (event.key === 'ArrowRight') setFrame((f) => stepFrame(frames, f, step));
      else if (event.key === 'ArrowLeft') setFrame((f) => stepFrame(frames, f, -step));
      else if (event.key === ' ') setPlaying((p) => !p);
      else return;
      event.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [frames]);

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
  }, [playing, frames, shot.fps]);

  useEffect(() => {
    for (let ahead = 1; ahead <= PRELOAD; ahead += 1) {
      new Image().src = url(stepFrame(frames, current, ahead));
    }
  }, [current, frames, url]);

  return (
    <div>
      <img className="plate" src={url(current)} alt={`${shot.code} frame ${current}`} />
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
      <p className="hint">←/→ one frame, with Shift ten frames, Space plays.</p>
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

  const busy = detail?.job?.state === 'queued' || detail?.job?.state === 'running';
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(load, 1000);
    return () => clearInterval(timer);
  }, [busy, load]);

  if (error) return <p className="error">{error}</p>;
  if (!detail) return <p>Loading…</p>;
  const { shot, job, frames } = detail;
  return (
    <section>
      <h2>
        {shot.code} <span className="badge">{statusText(shot.status ?? 'new', job?.progress)}</span>
      </h2>
      {job?.error && <p className="error">{job.error}</p>}
      {shot.missing_frames && shot.missing_frames.length > 0 && (
        <p className="warning">Missing frames: {shot.missing_frames.join(', ')}</p>
      )}
      {!busy && frames.length > 0 && <Player key={`${shot.id}-${job?.id}`} detail={detail} />}
      <ScopePanel shotId={shot.id} ingested={shot.first_frame != null} />
      <Details detail={detail} />
      <ColorspaceForm key={shot.id} detail={detail} onQueued={load} />
    </section>
  );
}
