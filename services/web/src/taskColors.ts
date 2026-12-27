import type { TaskType } from './api/client';

/** The one place that says which colour a task type is drawn in. */
export const TASK_COLORS: Record<TaskType, string> = {
  roto: '#60a5fa',
  garbage_matte: '#a78bfa',
  core_matte: '#f472b6',
  paint_marker: '#facc15',
  paint_wire_rig: '#fb923c',
  paint_object: '#f87171',
  paint_shadow: '#2dd4bf',
  clean_plate: '#4ade80',
  paint_cleanup: '#e879f9',
  other: '#d4d4d8',
};

export const FLAG_COLOR = '#ffffff';

export const taskName = (type: string) => type.replaceAll('_', ' ');

export const TASK_TYPES = Object.keys(TASK_COLORS) as TaskType[];
