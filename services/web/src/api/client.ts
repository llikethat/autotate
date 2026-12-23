import type { components } from './schema';

type Schemas = components['schemas'];
export type Health = Schemas['Health'];
export type Shot = Schemas['Shot'];
export type Job = Schemas['Job'];
export type ShowNode = Schemas['ShowNode'];
export type ShotSummary = Schemas['ShotSummary'];
export type ShotDetail = Schemas['ShotDetail'];
export type ShotScan = Schemas['ShotScan'];
export type Listing = Schemas['Listing'];
export type ScanResult = Schemas['ScanResult'];
export type ImportRequest = Schemas['ImportRequest'];
export type ImportResult = Schemas['ImportResult'];
export type UploadState = Schemas['UploadState'];
export type PlateRoot = Schemas['PlateRoot'];

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const detail = typeof body?.detail === 'string' ? body.detail : response.statusText;
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export const api = {
  tree: () => request<ShowNode[]>('/tree'),
  shot: (id: number) => request<ShotDetail>(`/shots/${id}`),
  ingestAgain: (id: number, colorspace: string | null) =>
    post<ShotSummary>(`/shots/${id}/ingest`, { colorspace }),
  browse: (root: PlateRoot, path: string) =>
    request<Listing>(`/browse?${new URLSearchParams({ root, path })}`),
  scan: (root: PlateRoot, path: string) => post<ScanResult>('/scan', { root, path }),
  importShots: (body: ImportRequest) => post<ImportResult>('/imports', body),
  uploadStatus: (path: string) =>
    request<UploadState>(`/uploads/status?${new URLSearchParams({ path })}`),
  uploadChunk: (path: string, offset: number, total: number, chunk: Blob) =>
    request<UploadState>(
      `/uploads/chunk?${new URLSearchParams({ path, offset: `${offset}`, total: `${total}` })}`,
      { method: 'PUT', headers: { 'Content-Type': 'application/octet-stream' }, body: chunk },
    ),
  frameUrl: (id: number, frame: number, size: 'proxy' | 'thumb', version: number) =>
    `/api/shots/${id}/frames/${frame}/${size}.jpg?v=${version}`,
};
