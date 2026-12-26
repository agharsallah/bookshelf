import { describe, expect, it } from 'vitest';
import { quietText, searchRows, startedText, stepView, timeLeft } from './activity';
import { activity } from './fixtures';

const at = (time: string) => Date.parse(`2026-12-23T${time}Z`);
const step = (over: object) => ({ ...activity().step!, ...over });

describe('the step a run is at', () => {
  it('says how far it is and how long it may take, from the pace since it started', () => {
    // 1,016 compared in two minutes, 784 to go; the 200 of an earlier try do not count as speed.
    expect(stepView(activity(), at('07:03:00'))).toMatchObject({
      text: 'Comparing abstracts with your topics',
      count: '1,216 of 2,000 abstracts',
      left: 'About 2 minutes left',
    });
  });

  it('gives no time before there is a pace, or when nothing is left', () => {
    expect(timeLeft(step({ done: 200 }), at('07:03:00'))).toBeNull();
    expect(timeLeft(step({}), at('07:01:02'))).toBeNull();
    expect(timeLeft(step({ done: 2000 }), at('07:03:00'))).toBeNull();
    expect(timeLeft(step({ done: 1990 }), at('07:03:00'))).toBe('Less than a minute left');
  });

  it('shows no bar for a step that cannot be counted', () => {
    expect(stepView(activity({ step: step({ key: 'digest', total: null }) }), at('07:03:00'))).toMatchObject({ text: 'Writing the digest', total: null, count: null, left: null });
    expect(stepView(null, 0)).toBeNull();
  });
});

describe('time in words', () => {
  it('says when it started', () => {
    expect(startedText('2026-12-23T07:00:00Z', at('07:00:30'))).toBe('Started just now');
    expect(startedText('2026-12-23T07:00:00Z', at('07:12:00'))).toBe('Started 12 min ago');
    expect(startedText('2026-12-23T07:00:00Z', at('08:05:00'))).toBe('Started 1 h 5 min ago');
  });

  it('speaks up only when nothing has been heard for a while', () => {
    expect(quietText(activity(), at('07:04:00'))).toBeNull();
    expect(quietText(activity(), at('07:06:00'))).toMatch(/^Nothing new for 3 minutes/);
  });
});

it('lists every search with what it gave', () => {
  expect(searchRows(activity()).map((r) => [r.source, r.result])).toEqual([
    ['arXiv', '719 papers'],
    ['Hugging Face', 'Could not be read'],
    ['OpenAlex', 'Up to date'],
  ]);
});
