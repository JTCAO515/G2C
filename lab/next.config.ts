import type { NextConfig } from 'next';

const config: NextConfig = {
  // PGlite ships WebAssembly and data files that must load from node_modules, not from the bundle.
  serverExternalPackages: ['@electric-sql/pglite'],
  poweredByHeader: false,
};

export default config;
