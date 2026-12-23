import { useRef, useState } from 'react';

import { plateFiles, uploadFile } from './upload';

/** Upload a folder from the user's own computer, then hand its name to the scanner. */
export function Uploader({ onUploaded }: { onUploaded: (folder: string) => void }) {
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const abort = useRef<AbortController | null>(null);

  async function upload(files: File[]) {
    const picked = plateFiles(files);
    const folder = picked[0]?.path.split('/')[0];
    setError('');
    if (!folder) {
      setError('No image or video files in that folder.');
      return;
    }
    const total = picked.reduce((sum, item) => sum + item.file.size, 0);
    const controller = new AbortController();
    abort.current = controller;
    setBusy(true);
    let done = 0;
    try {
      for (const [index, item] of picked.entries()) {
        await uploadFile(
          item,
          (received) => {
            const percent = total ? Math.floor(((done + received) / total) * 100) : 100;
            setMessage(`File ${index + 1} of ${picked.length}, ${percent}%`);
          },
          controller.signal,
        );
        done += item.file.size;
      }
      setMessage(`Uploaded ${picked.length} files.`);
      onUploaded(folder);
    } catch (problem) {
      const reason = controller.signal.aborted ? 'Stopped.' : (problem as Error).message;
      setError(`${reason} Choose the same folder again to continue where it stopped.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="row">
      <label>
        Choose a sequence folder on this computer
        <input
          type="file"
          disabled={busy}
          // Folder selection is not in React's input types.
          {...{ webkitdirectory: '' }}
          onChange={(event) => {
            void upload(Array.from(event.target.files ?? []));
            event.target.value = '';
          }}
        />
      </label>
      {busy && (
        <button type="button" onClick={() => abort.current?.abort()}>
          Stop
        </button>
      )}
      <span role="status">{message}</span>
      {error && <span className="error">{error}</span>}
    </div>
  );
}
