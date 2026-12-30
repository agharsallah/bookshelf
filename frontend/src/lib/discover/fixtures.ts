/** Test data for Discover: one paper, its pick, a run and the interests, each overridable. */
import type { DigestNews, DigestQuestion, DiscoveryPaper, GivenAnswer, Interests, NewsLink, PaperConnections, PaperOverview, Pick, RunActivity, RunProgress } from '../api/types/discover';
import type { JobPublic } from '../api/types/jobs';

export const paper = (over: Partial<DiscoveryPaper> = {}): DiscoveryPaper => ({
  id: 'p1',
  title: 'Agents that check their own work',
  authors: ['Ada Lovelace', 'Alan Turing', 'Grace Hopper', 'Edsger Dijkstra'],
  abstract: 'We study agents.',
  categories: ['cs.AI'],
  topics: ['LLM agents'],
  sources: ['arxiv'],
  published_on: '2026-12-22',
  venue: null,
  peer_reviewed: false,
  is_survey: false,
  arxiv_id: '2612.00001',
  doi: null,
  url: 'https://arxiv.org/abs/2612.00001',
  pdf_url: null,
  code_url: null,
  project_url: null,
  signals: { upvotes: null, stars: null, citations: null, citation_percentile: null, citations_per_month: null },
  grades: null,
  overview: null,
  connections: null,
  reports: [],
  feedback: [],
  shelf: { state: 'none', document_slug: null, job_id: null },
  explanations: [],
  remembered: [],
  delivered_on: null,
  delivered_run_id: null,
  ...over,
});

export const overview = (over: Partial<PaperOverview> = {}): PaperOverview => ({
  problem: 'Agents fail quietly.',
  idea: 'Let them check.',
  key_result: 'Errors halve.',
  limits: 'One benchmark.',
  for_whom: 'Agent builders.',
  quotes: [{ text: 'errors drop by 51%', supports: 'key_result' }],
  basis: 'full_text',
  takeaway: 'An agent that checks its work makes half the errors.',
  terms: [{ term: 'Self-check', meaning: 'A second look by the same model.' }],
  check: { question: 'Why does checking help?', answer: 'It catches errors before they spread.' },
  ...over,
});

export const connections = (over: Partial<PaperConnections> = {}): PaperConnections => ({
  relations: [
    {
      relation: 'contradicts',
      text: 'It finds that a second look does not help small models.',
      known: { kind: 'claim', title: 'Reflexion', text: 'Self-reflection adds 8%.', slug: 'reflexion', anchor: 'ch05/s02', paper_id: null },
    },
  ],
  try_this: { goal: 'Ship the review agent', text: 'Add one checking step before it posts.' },
  ...over,
});

export const newsLink = (over: Partial<NewsLink> = {}): NewsLink => ({
  source: 'Hacker News',
  site: 'status.ansible.example',
  title: 'Galaxy is down',
  url: 'https://status.ansible.example/',
  summary: '',
  discussion_url: 'https://news.ycombinator.com/item?id=2',
  points: 206,
  comments: 84,
  ...over,
});

export const news = (over: Partial<DigestNews> = {}): DigestNews => ({
  stories: [
    {
      headline: 'Ansible Galaxy is offline after a breach',
      text: 'An attacker got in.',
      sources: ['Hacker News', 'Techmeme'],
      links: [newsLink(), newsLink({ source: 'Techmeme', site: 'lava.example', url: 'https://lava.example/a', discussion_url: null, points: null, comments: null })],
    },
    { headline: 'A language gets proofs', text: 'It is for agents.', why: 'It touches your topic Agents.', sources: ['InfoQ'], links: [newsLink({ source: 'InfoQ', url: 'https://infoq.com/proofs', title: 'Proofs' })] },
  ],
  talked_about: [{ text: 'A post says reviews by agents are slow.', link: newsLink({ site: 'x.com', url: 'https://x.com/a/status/1', points: 828, comments: 1 }) }],
  worth_reading: { text: 'How to publish repositories.', link: newsLink({ source: 'Simon Willison', site: 'simonwillison.net', title: 'Publishing Git repos', url: 'https://simonwillison.net/git' }) },
  sections: [
    { name: 'Discussions', links: [newsLink()] },
    { name: 'Engineering', links: [newsLink({ source: 'InfoQ', site: 'infoq.com', title: 'Types and agents', url: 'https://infoq.com/types', summary: 'A study.', discussion_url: null, comments: null })] },
  ],
  missing: [],
  read_at: '2026-12-29T08:00:00Z',
  ...over,
});

export const question = (over: Partial<DigestQuestion> = {}): DigestQuestion => ({
  kind: 'recall',
  paper_id: 'p1',
  paper_title: 'Agents that check their own work',
  source_key: 'overview',
  question: 'Why does checking help?',
  answer: null,
  ...over,
});

export const given = (over: Partial<GivenAnswer> = {}): GivenAnswer => ({
  id: 'a1',
  state: 'graded',
  error: null,
  answer: 'It finds mistakes.',
  verdict: 'partly',
  feedback: 'You named the effect, not the reason.',
  gap: { concept: 'Error propagation', text: 'Early mistakes grow with every step.' },
  expected: 'It catches errors before they spread.',
  due: '2026-12-26T08:00:00Z',
  ...over,
});

export const pick = (over: Partial<Pick> = {}): Pick => ({
  position: 0,
  track: 'new',
  wildcard: false,
  score: 0.62,
  score_parts: { interest: 0.3, triage: 0.22, freshness: 0.1 },
  why: ['Matches your topic LLM agents'],
  paper: paper(),
  ...over,
});

export const run = (over: Partial<RunProgress> = {}): RunProgress => ({
  id: 'r1',
  run_date: '2026-12-23',
  sequence: 0,
  trigger: 'manual',
  state: 'running',
  stage: 'collect',
  error: null,
  job_id: 'j1',
  headline: null,
  paper_titles: [],
  counts: { found: 0, new: 0, eligible: 0, triaged: 0, picked: 0, rejected: {} },
  created_at: '2026-12-23T07:00:00Z',
  finished_at: null,
  activity: null,
  ...over,
});

export const job = (over: Partial<JobPublic> = {}): JobPublic => ({
  id: 'j1',
  kind: 'discovery_collect',
  document_id: null,
  anchor: null,
  skill: null,
  skill_version: null,
  payload: { run_id: 'r1' },
  state: 'running',
  attempts: 1,
  error: null,
  result: null,
  run_mode: null,
  duration_ms: null,
  created_at: '2026-12-23T07:00:00Z',
  started_at: null,
  finished_at: null,
  ...over,
});

export const interests = (over: Partial<Interests> = {}): Interests => ({
  enabled: true,
  run_at: '07:00',
  topics: [{ name: 'LLM agents', description: 'Agents that plan.' }],
  goals: [],
  categories: ['cs.AI'],
  boost_keywords: [],
  block_keywords: [],
  authors: [],
  new_per_run: 5,
  proven_per_run: 3,
  proven_months: 6,
  wildcard: true,
  ...over,
});

export const activity = (over: Partial<RunActivity> = {}): RunActivity => ({
  step: { key: 'comparing', done: 1216, total: 2000, base: 200, detail: null, started_at: '2026-12-23T07:01:00Z' },
  searches: [
    { source: 'arxiv', query: 'cs.AI, cs.CL', found: 719, ok: true },
    { source: 'huggingface', query: 'Daily Papers of the last 30 days', found: 0, ok: false },
    { source: 'openalex', query: 'Most cited papers, asked again once a week', found: null, ok: true },
  ],
  graded: [],
  reading: [],
  updated_at: '2026-12-23T07:03:00Z',
  ...over,
});
