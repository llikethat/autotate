import type { components } from './schema';

export type Health = components['schemas']['Health'];

export async function fetchHealth(): Promise<Health> {
  const response = await fetch('/api/healthz');
  if (!response.ok) throw new Error(`health check failed: ${response.status}`);
  return (await response.json()) as Health;
}
