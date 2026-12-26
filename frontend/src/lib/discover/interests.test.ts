import { describe, expect, it } from 'vitest';
import { interests } from './fixtures';
import { changedFields, chipProblem, serverFieldError, toDraft, validate, type InterestsDraft } from './interests';

const draft = (over: Partial<InterestsDraft> = {}) => ({ ...toDraft(interests()), ...over });
const topic = (name: string, description = '') => ({ name, description });

describe('validate', () => {
  it('accepts what the API sent', () => {
    expect(validate(draft())).toEqual({});
  });

  it('wants named topics that differ, and at least one', () => {
    expect(validate(draft({ topics: [] })).topics).toMatch(/at least one/);
    expect(validate(draft({ topics: Array.from({ length: 13 }, (_, i) => topic(`t${i}`)) })).topics).toMatch(/12/);
    const errors = validate(draft({ topics: [topic('LLM  agents'), topic(' '), topic('llm agents'), topic('x', 'y'.repeat(501))] }));
    expect(Object.keys(errors)).toEqual(['topics.1.name', 'topics.2.name', 'topics.3.description']);
  });

  it('keeps the numbers whole and within what a digest can hold', () => {
    for (const bad of ['', '16', '-1', '2.5', 'x']) expect(validate(draft({ new_per_run: bad })).new_per_run, bad).toBeTruthy();
    expect(validate(draft({ new_per_run: '0', proven_per_run: '15' }))).toEqual({});
    expect(validate(draft({ new_per_run: '0', proven_per_run: '0' })).new_per_run).toMatch(/at least one paper/);
  });

  it('wants a time, a category and a known period', () => {
    expect(Object.keys(validate(draft({ run_at: '24:00', categories: [], proven_months: 5 }))).sort()).toEqual(['categories', 'proven_months', 'run_at']);
  });
});

describe('chipProblem', () => {
  it('refuses doubles, whatever their case, and full lists', () => {
    expect(chipProblem('boost_keywords', ' Tool Use ', ['tool use'])).toMatch(/already/);
    expect(chipProblem('categories', 'cs.AI', Array.from({ length: 20 }, (_, i) => `c${i}`))).toMatch(/20 at most/);
    expect(chipProblem('authors', 'x'.repeat(81), [])).toMatch(/80/);
    expect(chipProblem('authors', 'Percy Liang', ['Ada'])).toBeNull();
  });

  it('knows an arXiv category when it sees one', () => {
    expect(['cs.AI', 'stat.ML', 'quant-ph', 'cond-mat.dis-nn'].map((c) => chipProblem('categories', c, []))).toEqual([null, null, null, null]);
    expect(chipProblem('categories', 'CS AI', [])).toMatch(/not an arXiv category/);
  });
});

describe('saving', () => {
  it('sends only what changed, trimmed and as numbers', () => {
    expect(changedFields(interests(), draft())).toEqual({});
    expect(changedFields(interests(), draft({ new_per_run: '7', topics: [topic(' RAG ', ' Search. ')] }))).toEqual({ new_per_run: 7, topics: [topic('RAG', 'Search.')] });
  });

  it('puts an API refusal beside its field', () => {
    expect(serverFieldError('interests.topics.0.name: too long')).toEqual({ 'topics.0.name': 'too long' });
    expect(serverFieldError('interests.categories.3: no match')).toEqual({ categories: 'no match' });
    expect(serverFieldError('The API could not be reached.')).toEqual({});
  });
});
