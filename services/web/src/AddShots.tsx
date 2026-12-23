import { useCallback, useEffect, useState } from 'react';

import { api, type PlateRoot, type ScanResult, type ShotScan } from './api/client';
import { Uploader } from './Uploader';

const CODE = /[^A-Za-z0-9._-]+/g;

function codeFrom(name: string | undefined): string {
  return (name ?? '').replace(CODE, '_').replace(/^[._-]+/, '');
}

function describe(candidate: ShotScan['candidates'][number]): string {
  const range =
    candidate.first_frame == null
      ? 'video'
      : `${candidate.first_frame}–${candidate.last_frame}, ${candidate.frame_count} frames`;
  const gaps = candidate.missing_frames?.length
    ? `, ${candidate.missing_frames.length} missing`
    : '';
  return `${candidate.path} (${range}${gaps})`;
}

function Confirm({ scan, onImported }: { scan: ScanResult; onImported: () => void }) {
  const parts = scan.path.split('/').filter(Boolean);
  const [show, setShow] = useState(codeFrom(parts[parts.length - 2]));
  const [sequence, setSequence] = useState(codeFrom(parts[parts.length - 1]));
  const [colorspace, setColorspace] = useState('');
  const [chosen, setChosen] = useState<Record<string, string>>(() =>
    Object.fromEntries(scan.shots.map((shot) => [shot.code, shot.candidates[0]?.path ?? ''])),
  );
  const [error, setError] = useState('');
  const shots = scan.shots.flatMap((shot) => {
    const path = chosen[shot.code];
    return path ? [{ code: shot.code, plate_path: path }] : [];
  });

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        setError('');
        api
          .importShots({
            root: scan.root,
            path: scan.path,
            show_code: show,
            sequence_code: sequence,
            colorspace: colorspace.trim() || null,
            shots,
          })
          .then((result) => {
            if (result.skipped.length) {
              setError(`Already imported: ${result.skipped.join(', ')}`);
            }
            onImported();
          })
          .catch((problem: Error) => setError(problem.message));
      }}
    >
      <table>
        <thead>
          <tr>
            <th>Shot</th>
            <th>Plate to use</th>
          </tr>
        </thead>
        <tbody>
          {scan.shots.map((shot) => (
            <tr key={shot.code}>
              <td>{shot.code}</td>
              <td>
                {shot.skipped_reason ? (
                  <span className="warning">Skipped: {shot.skipped_reason}</span>
                ) : (
                  <select
                    aria-label={`Plate for ${shot.code}`}
                    value={chosen[shot.code]}
                    onChange={(event) => setChosen({ ...chosen, [shot.code]: event.target.value })}
                  >
                    <option value="">Do not import</option>
                    {shot.candidates.map((candidate) => (
                      <option key={candidate.path} value={candidate.path}>
                        {describe(candidate)}
                      </option>
                    ))}
                  </select>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row">
        <label>
          Show
          <input required value={show} onChange={(event) => setShow(event.target.value)} />
        </label>
        <label>
          Sequence
          <input required value={sequence} onChange={(event) => setSequence(event.target.value)} />
        </label>
        <label>
          Colour space
          <input
            list="colorspaces"
            placeholder="automatic"
            value={colorspace}
            onChange={(event) => setColorspace(event.target.value)}
          />
        </label>
        <button type="submit" disabled={shots.length === 0}>
          Import {shots.length} shot{shots.length === 1 ? '' : 's'}
        </button>
      </div>
      {error && <p className="error">{error}</p>}
    </form>
  );
}

export function AddShots({ onImported }: { onImported: () => void }) {
  const [root, setRoot] = useState<PlateRoot>('plates');
  const [path, setPath] = useState('');
  const [folders, setFolders] = useState<string[]>([]);
  const [scan, setScan] = useState<ScanResult | null>(null);
  const [error, setError] = useState('');

  const open = useCallback((nextRoot: PlateRoot, nextPath: string) => {
    setRoot(nextRoot);
    setPath(nextPath);
    setScan(null);
    setError('');
    api
      .browse(nextRoot, nextPath)
      .then((listing) => setFolders(listing.directories))
      .catch((problem: Error) => {
        setFolders([]);
        setError(problem.message);
      });
  }, []);

  useEffect(() => {
    api
      .browse('plates', '')
      .then((listing) => setFolders(listing.directories))
      .catch((problem: Error) => setError(problem.message));
  }, []);

  const runScan = (scanRoot: PlateRoot, scanPath: string) => {
    api
      .scan(scanRoot, scanPath)
      .then(setScan)
      .catch((problem: Error) => setError(problem.message));
  };
  const up = path.split('/').slice(0, -1).join('/');

  return (
    <section>
      <h2>Add shots</h2>
      <div className="row">
        <button type="button" disabled={root === 'plates'} onClick={() => open('plates', '')}>
          Studio share
        </button>
        <button type="button" disabled={root === 'uploads'} onClick={() => open('uploads', '')}>
          Uploads
        </button>
      </div>
      {root === 'uploads' && (
        <Uploader
          onUploaded={(folder) => {
            open('uploads', folder);
            runScan('uploads', folder);
          }}
        />
      )}
      <p>
        Folder: <code>/{path}</code>
      </p>
      <ul className="folders">
        {path && (
          <li>
            <button type="button" onClick={() => open(root, up)}>
              ↑ Up
            </button>
          </li>
        )}
        {folders.map((name) => (
          <li key={name}>
            <button type="button" onClick={() => open(root, path ? `${path}/${name}` : name)}>
              {name}/
            </button>
          </li>
        ))}
      </ul>
      <button type="button" onClick={() => runScan(root, path)}>
        Scan this folder as a sequence
      </button>
      {error && <p className="error">{error}</p>}
      {scan && scan.shots.length === 0 && <p>This folder has no subfolders, so no shots.</p>}
      {scan && scan.shots.length > 0 && (
        <Confirm key={`${scan.root}/${scan.path}`} scan={scan} onImported={onImported} />
      )}
    </section>
  );
}
