import { useCallback, useEffect, useState } from 'react';

import { api, type ShowNode } from './api/client';
import { AddShots } from './AddShots';
import { Export } from './Export';
import { SequenceReview } from './SequenceReview';
import { Settings } from './Settings';
import { ShotTree } from './ShotTree';
import { Viewer } from './Viewer';

const COLORSPACES = ['ACEScg', 'ACES2065-1', 'ACEScct', 'sRGB', 'ARRI LogC3 (EI800)', 'ARRI LogC4'];

export function App() {
  const [shows, setShows] = useState<ShowNode[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [settings, setSettings] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [sequence, setSequence] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const refresh = useCallback(() => {
    api
      .tree()
      .then((next) => {
        setShows(next);
        setError('');
      })
      .catch((problem: Error) => setError(`Server not reachable: ${problem.message}`));
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 2000);
    return () => clearInterval(timer);
  }, [refresh]);

  return (
    <main>
      <aside>
        <h1>Autotate</h1>
        <div className="row">
          <button
            type="button"
            onClick={() => {
              setSelected(null);
              setSequence(null);
              setSettings(false);
              setExporting(false);
            }}
          >
            Add shots
          </button>
          <button
            type="button"
            title="Make the brief, JSON and annotated frames of approved shots"
            onClick={() => {
              setExporting(true);
              setSequence(null);
              setSettings(false);
            }}
          >
            Export
          </button>
          <button
            type="button"
            onClick={() => {
              setSettings(true);
              setExporting(false);
            }}
          >
            Settings
          </button>
        </div>
        {error && <p className="error">{error}</p>}
        {notice && <p role="status">{notice}</p>}
        <ShotTree
          shows={shows}
          selected={settings || exporting || sequence !== null ? null : selected}
          onSelect={(id) => {
            setSelected(id);
            setSequence(null);
            setSettings(false);
            setExporting(false);
          }}
          onReviewSequence={(id) => {
            setSequence(id);
            setSettings(false);
            setExporting(false);
          }}
          onRunSequence={(id) => {
            api
              .runSequence(id)
              .then((run) => {
                const skipped = run.skipped.map((s) => `${s.code}: ${s.reason}`).join('; ');
                setNotice(
                  `Started ${run.jobs.length} shot${run.jobs.length === 1 ? '' : 's'}.` +
                    (skipped ? ` Skipped ${skipped}.` : ''),
                );
                refresh();
              })
              .catch((problem: Error) => setNotice(problem.message));
          }}
        />
      </aside>
      <div className="content">
        {settings ? (
          <Settings />
        ) : exporting ? (
          <Export shows={shows} />
        ) : sequence !== null ? (
          <SequenceReview
            key={sequence}
            sequenceId={sequence}
            code={
              shows.flatMap((show) => show.sequences).find((s) => s.id === sequence)?.code ?? ''
            }
            onOpen={(id) => {
              setSelected(id);
              setSequence(null);
            }}
          />
        ) : selected === null ? (
          <AddShots onImported={refresh} />
        ) : (
          <Viewer key={selected} shotId={selected} />
        )}
      </div>
      <datalist id="colorspaces">
        {COLORSPACES.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
    </main>
  );
}
