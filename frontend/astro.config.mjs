// @ts-check
import { defineConfig, envField, fontProviders, memoryCache } from 'astro/config';

import react from '@astrojs/react';
import node from '@astrojs/node';
import vercel from '@astrojs/vercel';
import { cacheVercel } from '@astrojs/vercel/cache';

// The server deploy (docs/DEPLOY.md) builds with SITE_HOST=<public host>. Behind its HTTPS
// proxy Astro then trusts X-Forwarded-Proto for that host, which its own origin check on
// writes needs. The dependencies are bundled, so dist/ runs without node_modules.
const siteHost = process.env.SITE_HOST;

// Left alone, every module two pages share becomes a file of its own: 40 to 120 of them a
// page, each found only once the one importing it has arrived. So React's pieces travel
// together, and so does what the layout's scripts need on every page. Components are left to
// the bundler: their CSS modules must stay with the pages that use them.
const codeSplitting = {
  groups: [
    { name: 'react', test: /node_modules[\\/](react|react-dom|scheduler|@astrojs[\\/]react)[\\/]|rolldown[\\/]runtime/ },
    {
      name: 'shell',
      test: /[\\/]src[\\/](lib[\\/](api[\\/](client|errors|health|index)|page|theme|workshop|mermaid|activity[\\/]\w+|navigation-loading)|components[\\/](shell[\\/]\w+|search[\\/](palette|palette-trigger|links|recent|url-state|modes)|listen[\\/]playing-event))\.ts$|[\\/]astro[\\/]dist[\\/](transitions|prefetch)[\\/]|vite[\\/]preload-helper/,
    },
  ],
};

// https://astro.build/config
export default defineConfig({
  ...(siteHost && { security: { allowedDomains: [{ hostname: siteHost, protocol: 'https' }] } }),

  vite: {
    ...(siteHost && { ssr: { noExternal: true } }),
    environments: { client: { build: { rolldownOptions: { output: { codeSplitting } } } } },
  },

  env: {
    schema: {
      PUBLIC_APP_NAME: envField.string({
        context: 'client',
        access: 'public',
        default: 'Bookshelf',
      }),
      // Public backend base URL (including /api/v1). Used server-side unless
      // API_INTERNAL_URL overrides it; the browser always goes through /api.
      // Read-only showcase (docs/DEMO.md): greys out adding and the local-only tools,
      // and the /api proxy refuses every write.
      PUBLIC_DEMO: envField.boolean({
        context: 'client',
        access: 'public',
        default: false,
      }),
      PUBLIC_API_URL: envField.string({
        context: 'client',
        access: 'public',
        optional: true,
      }),
      // Server-only backend base URL, for when the server reaches the backend on a
      // different host than the public one (containers, private network).
      API_INTERNAL_URL: envField.string({
        context: 'server',
        access: 'secret',
        optional: true,
      }),
      // Sent as X-API-Key by the /api proxy on mutating requests. Never shipped to the browser.
      API_SECRET: envField.string({
        context: 'server',
        access: 'secret',
        optional: true,
      }),
      // Comma-separated hosts this server answers (DNS-rebinding guard, src/middleware.ts).
      // An entry without a port allows any port. Unset: localhost, 127.0.0.1 and [::1].
      ALLOWED_HOSTS: envField.string({
        context: 'server',
        access: 'secret',
        optional: true,
      }),
    },
  },

  // Self-hosted at build time by the Fonts API (no runtime call to Google). `optional`: a font
  // that is in the browser's cache is used from the first paint, and one that is not leaves
  // the page as first drawn, in a stand-in of the same measure, instead of repainting it. So
  // only a first ever visit can show the stand-ins; the files are cached for a year.
  fonts: [
    {
      provider: fontProviders.google(),
      name: 'Source Serif 4',
      cssVariable: '--font-source-serif',
      weights: ['300 800'],
      display: 'optional',
      styles: ['normal', 'italic'],
      fallbacks: ['Georgia', 'serif'],
    },
    {
      provider: fontProviders.google(),
      name: 'Hanken Grotesk',
      cssVariable: '--font-hanken',
      weights: ['400 800'],
      display: 'optional',
      styles: ['normal'],
      fallbacks: ['system-ui', 'sans-serif'],
    },
    {
      provider: fontProviders.google(),
      name: 'IBM Plex Mono',
      cssVariable: '--font-plex-mono',
      weights: [400, 500],
      display: 'optional',
      styles: ['normal'],
      fallbacks: ['ui-monospace', 'monospace'],
    },
  ],

  // ClientRouter prefetches every link; on hover that server-renders each page you pass
  // over (dozens of backend calls apiece). On tap it still starts just before the click.
  prefetch: {
    prefetchAll: true,
    defaultStrategy: 'tap',
  },

  // Cache for on-demand responses that opt in (lib/route-cache.ts, lib/demo-cache.ts): in
  // process, or Vercel's CDN on Vercel (the demo deploy). A server island's URL carries its
  // component encrypted afresh on every render (`e`); left out of the memory key, a
  // prop-less island such as Today's is found again on the next visit.
  cache: {
    provider: process.env.VERCEL ? cacheVercel() : memoryCache({ query: { exclude: ['e'] } }),
  },

  integrations: [react()],

  // Vercel sets VERCEL during its builds (the demo deploy); everywhere else, Node.
  adapter: process.env.VERCEL ? vercel() : node({ mode: 'standalone' }),
});
