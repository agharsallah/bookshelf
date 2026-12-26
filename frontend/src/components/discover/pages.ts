/** The pages of Discover, in the order its navigation shows them. */
export const DISCOVER_PAGES = [
  { key: 'today', href: '/discover', label: 'Today' },
  { key: 'best', href: '/discover/best', label: 'Best of the last months' },
  { key: 'find', href: '/discover/find', label: 'Find a paper' },
  { key: 'runs', href: '/discover/runs', label: 'Past digests' },
  { key: 'saved', href: '/discover/saved', label: 'Saved' },
  { key: 'interests', href: '/discover/interests', label: 'Interests' },
] as const;

export type DiscoverPage = (typeof DISCOVER_PAGES)[number]['key'];
