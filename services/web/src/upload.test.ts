import { describe, expect, it } from 'vitest';

import { shotFiles } from './upload';

const file = (name: string) => new File([''], name);

describe('shotFiles', () => {
  it('makes one shot per video and one per image sequence', () => {
    const picked = shotFiles(
      [
        file('My Shot v2.mov'),
        file('SH0010.1001.exr'),
        file('SH0010.1002.exr'),
        file('0001.png'),
        file('notes.txt'),
      ],
      'SQ010',
    );
    expect(picked.map((item) => item.path)).toEqual([
      'SQ010/My_Shot_v2/My Shot v2.mov',
      'SQ010/SH0010/SH0010.1001.exr',
      'SQ010/SH0010/SH0010.1002.exr',
      'SQ010/SQ010/0001.png',
    ]);
  });
});
