import { useEffect, useState } from 'react';

import { fetchHealth } from './api/client';
import { StatusLine } from './StatusLine';

export function App() {
  const [status, setStatus] = useState('checking');

  useEffect(() => {
    fetchHealth()
      .then((health) => setStatus(health.status))
      .catch(() => setStatus('unreachable'));
  }, []);

  return (
    <main>
      <h1>Autotate</h1>
      <StatusLine service="API" status={status} />
    </main>
  );
}
