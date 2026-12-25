import { defineConfig } from 'astro/config';

const site = process.env.SITE_URL || 'https://www.andreschirinos.com';
const rawBase = process.env.BASE_PATH || '/seprec-data/';
const base = rawBase.endsWith('/') ? rawBase : `${rawBase}/`;

export default defineConfig({
  output: 'static',
  trailingSlash: 'always',
  site,
  base,
  build: {
    inlineStylesheets: 'auto',
  },
});
