import { defineConfig } from 'astro/config';

export default defineConfig({
  output: 'static',
  site: 'https://go2china.space',
  trailingSlash: 'never',
  publicDir: './public',
  build: {
    format: 'directory',
    inlineStylesheets: 'always',
    assets: 'v2',
  },
  compressHTML: true,
});
