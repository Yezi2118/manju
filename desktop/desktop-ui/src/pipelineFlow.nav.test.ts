import { describe, expect, it } from 'vitest';
import { pipelineStepNavTarget } from './pipelineFlow';

describe('pipelineStepNavTarget', () => {
  it('storyboard/generate always navigate to storyboard (no asset gate)', () => {
    expect(pipelineStepNavTarget('storyboard')).toEqual({ kind: 'page', page: 'storyboard' });
    expect(pipelineStepNavTarget('generate')).toEqual({ kind: 'page', page: 'storyboard' });
  });
  it('early steps stay on script page', () => {
    for (const id of ['script', 'summary', 'project', 'characters', 'scenes'] as const) {
      expect(pipelineStepNavTarget(id)).toEqual({ kind: 'page', page: 'script' });
    }
  });
  it('prompt_preview opens preview node', () => {
    expect(pipelineStepNavTarget('prompt_preview')).toEqual({ kind: 'prompt_preview' });
  });
  it('export goes to output', () => {
    expect(pipelineStepNavTarget('export')).toEqual({ kind: 'page', page: 'output' });
  });
});
