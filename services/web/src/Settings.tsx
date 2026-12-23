import { useEffect, useState } from 'react';

import { api, type Department } from './api/client';

export function Settings() {
  const [departments, setDepartments] = useState<Department[]>([]);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    api
      .departments()
      .then(setDepartments)
      .catch((problem: Error) => setError(problem.message));
  }, []);

  const toggle = (code: string, enabled: boolean) => {
    const codes = departments
      .filter((d) => (d.code === code ? enabled : d.enabled))
      .map((d) => d.code);
    setMessage('');
    setError('');
    const previous = departments;
    // Show the tick at once; put it back if the server refuses.
    setDepartments(departments.map((d) => (d.code === code ? { ...d, enabled } : d)));
    api
      .selectDepartments(codes)
      .then((next) => {
        setDepartments(next);
        setMessage('Saved.');
      })
      .catch((problem: Error) => {
        setDepartments(previous);
        setError(problem.message);
      });
  };

  return (
    <section>
      <h2>Settings</h2>
      <h3>Departments</h3>
      <p className="hint">
        Only roto and paint produces annotations. The others are listed for possible later use.
      </p>
      {departments.map((department) => (
        <label key={department.code}>
          <input
            type="checkbox"
            checked={department.enabled}
            onChange={(event) => toggle(department.code, event.target.checked)}
          />
          {department.name}
          {!department.annotates && <span className="hint">no annotations</span>}
        </label>
      ))}
      <span role="status">{message}</span>
      {error && <p className="error">{error}</p>}
      <h3>Scope of work</h3>
      <p className="hint">
        Scope is typed on each shot. Reading it from the studio&apos;s in-house API is not part of
        this build.
      </p>
    </section>
  );
}
