import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { fakeApi } from '../review/testing/fakeApi';
import { AtlasExplorer, openHref } from './AtlasExplorer';
import { ids, shelf, wire } from './fixtures';
import { DEFAULT_LENS } from './lens';

/** The list is written once it is opened. */
async function openList() {
  await userEvent.click(screen.getByText('The map as a list'));
  await screen.findByRole('heading', { name: 'Concepts' });
  return within(screen.getByText('The map as a list').closest('details') as HTMLElement);
}

function setup(lens = DEFAULT_LENS) {
  const { api } = fakeApi({ 'GET graph/atlas': () => wire(shelf()) });
  render(<AtlasExplorer initial={shelf()} lens={lens} api={api} />);
  return openList();
}

beforeEach(() => history.replaceState(null, '', '/map'));

describe('<AtlasExplorer>', () => {
  it('shows the whole shelf, and a selected concept leads back to where it is read', async () => {
    const list = await setup();
    expect(screen.getByText('8 marks, 9 connections')).toBeTruthy();

    await userEvent.click(list.getByRole('button', { name: /little's law/ }));

    const panel = within(screen.getByRole('complementary', { name: 'Selection' }));
    expect(panel.getByRole('heading', { name: "little's law" })).toBeTruthy();
    expect(panel.getByText('In 2 books, 3 passages')).toBeTruthy();
    expect(panel.getByRole('link', { name: 'Read Queues' }).getAttribute('href')).toBe('/documents/flow/read/ch01');
    expect(panel.getByRole('link', { name: 'Read Stories' }).getAttribute('href')).toBe('/documents/talks/read/ch01');
    expect(panel.getByRole('link', { name: 'Open the concept page' }).getAttribute('href')).toBe('/concepts/law');
    expect(location.search).toContain(`sel=${encodeURIComponent(ids.law)}`);
  });

  it('a chapter names the chapters that share its ideas, across books', async () => {
    const list = await setup();
    await userEvent.click(list.getByRole('button', { name: /^Queues/ }));

    const panel = within(screen.getByRole('complementary', { name: 'Selection' }));
    expect(panel.getByRole('link', { name: 'Read this chapter' }).getAttribute('href')).toBe('/documents/flow/read/ch01');
    expect(panel.getByText("via little's law")).toBeTruthy();
    await userEvent.click(panel.getByRole('button', { name: /Stories/ }));
    expect(panel.getByRole('heading', { name: 'Stories' })).toBeTruthy();
  });

  it('the lens narrows to one kind of connection, dimming then hiding the rest', async () => {
    const list = await setup();
    await userEvent.click(screen.getByRole('radio', { name: 'Lens' }));
    const lens = within(screen.getByRole('complementary', { name: 'Lens' }));

    await userEvent.click(lens.getByRole('button', { name: 'contradicts' }));

    expect(screen.getByText('2 of 8 marks and 1 of 9 connections in view')).toBeTruthy();
    expect(list.getAllByText('(outside the lens)', { exact: false })).toHaveLength(6);
    expect(location.search).toBe('?mode=lens&links=contradicts');

    await userEvent.click(lens.getByRole('radio', { name: 'Hide' }));

    expect(list.getAllByRole('button').map((b) => b.textContent)).toEqual([expect.stringMatching(/^wip limit/), expect.stringMatching(/^big batch/)]);
    await userEvent.click(lens.getByRole('button', { name: 'Clear the lens' }));
    expect(screen.getByText('8 marks, 9 connections')).toBeTruthy();
  });

  it('maps one collection, and fetches the whole shelf when asked', async () => {
    const { api, calls } = fakeApi({ 'GET graph/atlas': () => wire(shelf()) });
    const scoped = { ...DEFAULT_LENS, collection: 'queues' };
    render(<AtlasExplorer initial={shelf()} lens={scoped} scope={{ slug: 'queues', name: 'Queues' }} api={api} />);

    expect(screen.getByRole('heading', { name: 'Map of Queues' })).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Show the whole shelf' }));

    await waitFor(() => expect(calls.find((c) => c.path === 'graph/atlas')?.query).toEqual({ include_proposed: false }));
    expect(screen.getByRole('heading', { name: 'Map' })).toBeTruthy();
    expect(location.search).not.toContain('collection');
  });

  it('fetches the atlas its lens asks for when the page brings none', async () => {
    const { api, calls } = fakeApi({ 'GET graph/atlas': () => wire(shelf()) });
    const lens = { ...DEFAULT_LENS, collection: 'queues', proposed: true };
    render(<AtlasExplorer lens={lens} scope={{ slug: 'queues', name: 'Queues' }} api={api} />);

    expect(screen.getByRole('heading', { name: 'Map of Queues' })).toBeTruthy();
    expect(screen.getByText('Drawing the map…')).toBeTruthy();
    expect(await screen.findByText('8 marks, 9 connections')).toBeTruthy();
    expect(calls.map((c) => [c.path, c.query])).toEqual([['graph/atlas', { include_proposed: true, collection: 'queues' }]]);
  });

  it('says so when the atlas cannot be fetched', async () => {
    const { api } = fakeApi({
      'GET graph/atlas': () => {
        throw new Error('offline');
      },
    });
    render(<AtlasExplorer lens={DEFAULT_LENS} api={api} />);

    expect(await screen.findByText('The map could not be loaded.')).toBeTruthy();
    expect(screen.queryByText('Drawing the map…')).toBeNull();
  });

  it('proposed links are another atlas: the toggle fetches it, and bridges can be asked for', async () => {
    const proposed = shelf();
    proposed.edges.push({ ...proposed.edges[6]!, id: 'p1', relation: 'contradicts', status: 'proposed', src: ids.law, dst: ids.batch });
    const { api, calls } = fakeApi({ 'GET graph/atlas': () => wire(proposed), 'POST graph/bridges': () => ({ jobs: ['j1', 'j2'] }) });
    render(<AtlasExplorer initial={shelf()} lens={{ ...DEFAULT_LENS, mode: 'lens' }} api={api} />);
    const lens = within(screen.getByRole('complementary', { name: 'Lens' }));

    await userEvent.click(lens.getByRole('checkbox', { name: 'Proposed links, waiting for you' }));

    await waitFor(() => expect(screen.getByText('8 marks, 10 connections')).toBeTruthy());
    expect(calls.find((c) => c.path === 'graph/atlas')?.query).toEqual({ include_proposed: true });
    expect(location.search).toContain('proposed=1');

    await userEvent.click(lens.getByRole('button', { name: 'Ask how the books relate' }));

    expect(await lens.findByText(/Queued 2 bridge jobs/)).toBeTruthy();
    expect(calls.at(-1)).toMatchObject({ method: 'POST', path: 'graph/bridges' });
  });

  it('traces a path between two marks, each step readable, the ends in the URL', async () => {
    const atlas = shelf();
    const limits = atlas.edges.find((e) => e.id === 'm2')!;
    limits.evidence = [`${atlas.nodes[3]?.document?.id}#ch02/p004`];
    const { api } = fakeApi({});
    render(<AtlasExplorer initial={atlas} lens={DEFAULT_LENS} api={api} />);
    const list = await openList();
    await userEvent.click(list.getByRole('button', { name: /^Limits/ }));
    const panel = within(screen.getByRole('complementary', { name: 'Selection' }));

    await userEvent.click(panel.getByRole('button', { name: 'Find a path from here' }));
    await userEvent.type(panel.getByRole('combobox', { name: 'The other end' }), 'Stories (Talks)');

    expect(panel.getByText('3 steps, the strongest chain the shelf holds.')).toBeTruthy();
    const steps = panel.getAllByRole('listitem').map((li) => li.textContent);
    expect(steps[1]).toContain("wip limit supports little's law");
    expect(steps[2]).toContain("Stories mentions little's law");
    expect(panel.getByRole('link', { name: 'Read step 1' }).getAttribute('href')).toBe('/documents/flow/read/ch02/p004');
    expect(location.search).toBe(
      `?sel=${encodeURIComponent(ids.limits)}&from=${encodeURIComponent(ids.limits)}&to=${encodeURIComponent(ids.stories)}`,
    );

    await userEvent.click(panel.getByRole('button', { name: 'Swap ends' }));
    expect(panel.getByRole('heading', { name: 'Stories to Limits' })).toBeTruthy();
    await userEvent.click(panel.getByRole('button', { name: 'Done' }));
    expect(location.search).not.toContain('from=');
  });

  it('opens a mark where it lives', () => {
    const [flow, , queues, , , law] = shelf().nodes;
    expect([flow, queues, law].map((n) => (n ? openHref(n) : null))).toEqual(['/documents/flow', '/documents/flow/read/ch01', '/concepts/law']);
  });
});
