import { useCallback, useEffect, useState } from 'react';

import { api, type ShowNode } from './api/client';
import { AddShots } from './AddShots';
import { ShotTree } from './ShotTree';
import { Viewer } from './Viewer';

const COLORSPACES = ['ACEScg', 'ACES2065-1', 'ACEScct', 'sRGB', 'ARRI LogC3 (EI800)', 'ARRI LogC4'];

export function App() {
  const [shows, setShows] = useState<ShowNode[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState('');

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
        <button type="button" onClick={() => setSelected(null)}>
          Add shots
        </button>
        {error && <p className="error">{error}</p>}
        <ShotTree shows={shows} selected={selected} onSelect={setSelected} />
      </aside>
      <div className="content">
        {selected === null ? (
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
