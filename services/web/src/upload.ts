import { api, ApiError } from './api/client';

export const CHUNK_BYTES = 8 * 1024 * 1024;
const ATTEMPTS = 5;
const PLATE_FILE = /\.(exr|dpx|png|jpe?g|tiff?|mov|mp4)$/i;

export interface PickedFile {
  path: string;
  file: File;
}

/** Keep the plate files of a folder selection, under their paths inside that folder. */
export function plateFiles(files: File[]): PickedFile[] {
  return files
    .map((file) => ({ path: file.webkitRelativePath || file.name, file }))
    .filter(({ path }) => PLATE_FILE.test(path) && !path.split('/').some((p) => p.startsWith('.')));
}

const VIDEO_FILE = /\.(mov|mp4)$/i;

/** Turn a file or folder name into a valid show, sequence or shot code. */
export function codeFrom(name: string | undefined): string {
  return (name ?? '').replace(/[^A-Za-z0-9._-]+/g, '_').replace(/^[._-]+/, '');
}

/**
 * Lay out loose files as `folder/shot/file`, which is what the scanner expects. Each video is
 * one shot; image files sharing a name apart from the frame number are one shot.
 */
export function shotFiles(files: File[], folder: string): PickedFile[] {
  return plateFiles(files).map(({ file }) => {
    const stem = file.name.replace(/\.[^.]+$/, '');
    const name = VIDEO_FILE.test(file.name) ? stem : stem.replace(/[._-]?\d+$/, '');
    return { path: `${folder}/${codeFrom(name) || folder}/${file.name}`, file };
  });
}

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Upload one file in chunks. Starts from what the server already has, so selecting the same
 * folder again resumes an interrupted upload.
 */
export async function uploadFile(
  { path, file }: PickedFile,
  onBytes: (received: number) => void,
  signal: AbortSignal,
): Promise<void> {
  let failures = 0;
  for (;;) {
    signal.throwIfAborted();
    try {
      let state = await api.uploadStatus(path);
      if (state.complete && state.received !== file.size) {
        throw new ApiError(409, `a different file already exists at ${path}`);
      }
      while (!state.complete) {
        signal.throwIfAborted();
        const chunk = file.slice(state.received, state.received + CHUNK_BYTES);
        state = await api.uploadChunk(path, state.received, file.size, chunk);
        onBytes(state.received);
        failures = 0;
      }
      onBytes(state.received);
      return;
    } catch (error) {
      // Lost connections and wrong offsets are retried; refusals are not.
      const refused = error instanceof ApiError && error.status < 500 && error.status !== 409;
      failures += 1;
      if (refused || failures >= ATTEMPTS || signal.aborted) throw error;
      await pause(1000 * failures);
    }
  }
}
