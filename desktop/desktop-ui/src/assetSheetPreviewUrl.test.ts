import { describe, it, expect } from 'vitest';
import { buildSheetPreviewUrl } from './components/AssetSheetGallery';

describe('buildSheetPreviewUrl', () => {
  it('joins episode dir + refs/character + file and encodes the path', () => {
    const u = buildSheetPreviewUrl({
      episodeDir: 'C:\\Users\\13905\\Desktop\\测试\\11月10日18时55分',
      kind: 'character',
      file: '苏小满.jpg',
    });
    expect(u.startsWith('/api/artifact?path=')).toBe(true);
    expect(u).toContain(encodeURIComponent('苏小满.jpg'));
    expect(u).toContain(encodeURIComponent('11月10日18时55分'));
    expect(u).not.toMatch(/%5C/);
    expect(decodeURIComponent(u.split('path=')[1] || '')).toContain('refs/character/苏小满.jpg');
  });

  it('prefers server-provided url even without episodeDir', () => {
    const u = buildSheetPreviewUrl({
      episodeDir: '',
      kind: 'character',
      file: '苏小满.jpg',
      serverUrl: '/api/artifact?path=abc',
      mtime: 1794308424,
    });
    expect(u).toBe('/api/artifact?path=abc&v=1794308424');
  });

  it('returns empty without dir or server url', () => {
    expect(buildSheetPreviewUrl({ kind: 'character', file: 'x.jpg' })).toBe('');
  });
});
