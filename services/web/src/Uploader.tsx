import { useRef, useState } from 'react';

import { codeFrom, plateFiles, shotFiles, uploadFile, type PickedFile } from './upload';

/** Upload a folder from the user's own computer, then hand its name to the scanner. */
export function Uploader({ onUploaded }: { onUploaded: (folder: string) => void }) {
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState('');
  const abort = useRef<AbortController | null>(null);

  async function upload(picked: PickedFile[]) {
    const folder = picked[0]?.path.split('/')[0];
    setError('');
    if (!folder) {
      setError('No image or video files in that selection.');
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
      setError(`${reason} Choose the same files again to continue where it stopped.`);
    } finally {
      setBusy(false);
    }
  }

  const pick = (input: HTMLInputElement, layout: (files: File[]) => PickedFile[]) => {
    void upload(layout(Array.from(input.files ?? [])));
    input.value = '';
  };
  const folder = codeFrom(name);

  return (
    <div>
      <div className="row">
        <label>
          Choose a sequence folder on this computer
          <input
            type="file"
            disabled={busy}
            // Folder selection is not in React's input types.
            {...{ webkitdirectory: '' }}
            onChange={(event) => pick(event.target, plateFiles)}
          />
        </label>
      </div>
      <div className="row">
        <label>
          Or upload videos or plate files into a new folder named
          <input value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <input
          type="file"
          multiple
          aria-label="Videos or plate files"
          accept=".exr,.dpx,.png,.jpg,.jpeg,.tif,.tiff,.mov,.mp4"
          disabled={busy || !folder}
          onChange={(event) => pick(event.target, (files) => shotFiles(files, folder))}
        />
        {!folder && <span className="hint">Type a folder name first.</span>}
      </div>
      <div className="row">
        {busy && (
          <button type="button" onClick={() => abort.current?.abort()}>
            Stop
          </button>
        )}
        <span role="status">{message}</span>
        {error && <span className="error">{error}</span>}
      </div>
    </div>
  );
}
