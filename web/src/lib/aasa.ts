// Apple Universal Links (AASA) & Smart App Banner configuration helpers.
// All Apple identifiers are injected via build-time environment variables with fail-closed defaults:
//   - APPLE_TEAM_ID (or PUBLIC_APPLE_TEAM_ID): 10-char Apple Developer Team ID (e.g. "A1B2C3D4E5")
//   - APPLE_BUNDLE_ID (or PUBLIC_APPLE_BUNDLE_ID): defaults to "space.go2china.app"
//   - PUBLIC_APP_STORE_ID (or APPLE_APP_STORE_ID): numeric App Store ID (e.g. "6740000000")
//
// Fail-closed posture:
//   - Smart App Banner is NEVER rendered when PUBLIC_APP_STORE_ID is unset or non-numeric.
//   - AASA uses an explicit, unmistakable placeholder Team ID ("REPLACE_TEAM_ID") when APPLE_TEAM_ID
//     is not yet injected in local/CI builds so reviewers immediately see if the env var was omitted.
//   - Production builds with REQUIRE_APPLE_IDS=1 fail closed and throw if APPLE_TEAM_ID or
//     PUBLIC_APP_STORE_ID is missing, invalid, or still set to REPLACE_TEAM_ID.

export const DEFAULT_APPLE_BUNDLE_ID = 'space.go2china.app';
export const UNCONFIGURED_APPLE_TEAM_ID_PLACEHOLDER = 'REPLACE_TEAM_ID';

const TEAM_ID_RE = /^[A-Z0-9]{10}$/;
const BUNDLE_ID_RE = /^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$/;
const APP_STORE_ID_RE = /^\d{6,15}$/;

export interface AasaComponentRule {
  '/': string;
  exclude?: boolean;
  comment: string;
}

export interface AasaDocument {
  applinks: {
    details: Array<{
      appIDs: string[];
      components: AasaComponentRule[];
    }>;
  };
  webcredentials: {
    apps: string[];
  };
}

export type AasaEnvValue = string | number | boolean | null | undefined;

export interface AasaEnvLike {
  APPLE_TEAM_ID?: AasaEnvValue;
  PUBLIC_APPLE_TEAM_ID?: AasaEnvValue;
  APPLE_BUNDLE_ID?: AasaEnvValue;
  PUBLIC_APPLE_BUNDLE_ID?: AasaEnvValue;
  PUBLIC_APP_STORE_ID?: AasaEnvValue;
  APPLE_APP_STORE_ID?: AasaEnvValue;
  REQUIRE_APPLE_IDS?: AasaEnvValue;
}

const AASA_ENV_KEYS = [
  'REQUIRE_APPLE_IDS',
  'APPLE_TEAM_ID',
  'PUBLIC_APPLE_TEAM_ID',
  'APPLE_BUNDLE_ID',
  'PUBLIC_APPLE_BUNDLE_ID',
  'PUBLIC_APP_STORE_ID',
  'APPLE_APP_STORE_ID',
] as const;

function readEnvString(primary?: AasaEnvValue, fallback?: AasaEnvValue): string {
  for (const candidate of [primary, fallback]) {
    if (candidate === undefined || candidate === null) continue;
    const text = String(candidate).trim();
    if (text.length > 0) return text;
  }
  return '';
}

/**
 * Merges build-time env maps (e.g. `import.meta.env` + `process.env`), skipping undefined, null,
 * empty, or whitespace-only values so an empty `PUBLIC_APP_STORE_ID=""` or `REQUIRE_APPLE_IDS=""`
 * in one layer never shadows a valid value in the fallback layer.
 */
export function mergeAasaEnv(
  primary?: AasaEnvLike | null,
  fallback?: AasaEnvLike | null,
): AasaEnvLike {
  const merged: AasaEnvLike = {};
  for (const key of AASA_ENV_KEYS) {
    const value = readEnvString(primary?.[key], fallback?.[key]);
    if (value.length > 0) {
      merged[key] = value;
    }
  }
  return merged;
}

export const AASA_UNIVERSAL_LINK_COMPONENTS: AasaComponentRule[] = [
  { '/': '/api/*', exclude: true, comment: 'Keep API endpoints on web' },
  { '/': '/chat*', exclude: true, comment: 'Keep web chat sessions in browser' },
  { '/': '/login*', exclude: true, comment: 'Keep web login flow in browser' },
  { '/': '/ask-lio*', exclude: true, comment: 'Keep web Ask Lio portal in browser' },
  { '/': '/privacy*', exclude: true, comment: 'Keep legal privacy page readable in browser' },
  { '/': '/concierge*', exclude: true, comment: 'Keep web concierge & checkout strictly in browser (Apple 3.1.1 safe)' },
  { '/': '/start*', exclude: true, comment: 'Keep China Ready Starter Pack web landing page in browser (Apple 3.1.1 safe)' },
  { '/': '/checkout*', exclude: true, comment: 'Keep isolated web checkout strictly in browser (Apple 3.1.1 safe)' },
  { '/': '/tools', exclude: true, comment: 'Keep English web micro-tools hub in browser until native handoff ships' },
  { '/': '/tools/*', exclude: true, comment: 'Keep English web micro-tools in browser until native handoff ships' },
  { '/': '/*/tools', exclude: true, comment: 'Keep localized web micro-tools hubs in browser until native handoff ships' },
  { '/': '/*/tools/*', exclude: true, comment: 'Keep localized web micro-tools in browser until native handoff ships' },
  { '/': '/sim', exclude: true, comment: 'Keep zero-login English China Sim sandbox instant-play in browser' },
  { '/': '/sim/*', exclude: true, comment: 'Keep China Sim subpaths in browser' },
  { '/': '/*/sim', exclude: true, comment: 'Keep localized zero-login China Sim sandboxes instant-play in browser' },
  { '/': '/*/sim/*', exclude: true, comment: 'Keep localized China Sim subpaths in browser' },
  { '/': '/layover', exclude: true, comment: 'Keep zero-login English Transit Flash layover calculator instant in browser' },
  { '/': '/layover/*', exclude: true, comment: 'Keep Transit Flash layover subpaths in browser' },
  { '/': '/*/layover', exclude: true, comment: 'Keep localized Transit Flash layover calculators instant in browser' },
  { '/': '/*/layover/*', exclude: true, comment: 'Keep localized Transit Flash layover subpaths in browser' },
  { '/': '/care', exclude: true, comment: 'Keep zero-login English China Care Bridge hospital admin guide instant in browser' },
  { '/': '/care/*', exclude: true, comment: 'Keep China Care Bridge subpaths in browser' },
  { '/': '/*/care', exclude: true, comment: 'Keep localized China Care Bridge guides instant in browser' },
  { '/': '/*/care/*', exclude: true, comment: 'Keep localized China Care Bridge subpaths in browser' },
  { '/': '/datasets', exclude: true, comment: 'Keep Open Datasets catalog readable in browser for search and AI citations' },
  { '/': '/datasets/*', exclude: true, comment: 'Keep Open Datasets HTML/JSON/Markdown endpoints strictly in browser' },
  { '/': '/t/*', comment: 'Shared interactive trip links (Universal Link clone to app)' },
  { '/': '/plan*', comment: 'Trip planning workspace deep links' },
  { '/': '/c/*', comment: 'Creator co-branded route links' },
  { '/': '/r/*', comment: 'Referral & tool-to-app Universal Link bridge (/r/open, /r/sim, /r/sync)' },
  { '/': '/h/*', comment: 'Partner hotel return-taxi card links' },
];

export function isAppleIdsRequired(env: AasaEnvLike = {}): boolean {
  const raw = readEnvString(env.REQUIRE_APPLE_IDS).toLowerCase();
  return raw === '1' || raw === 'true' || raw === 'yes';
}

export function assertAppleIdsConfigured(env: AasaEnvLike = {}): {
  teamId: string;
  appStoreId: string;
} | null {
  if (!isAppleIdsRequired(env)) return null;

  const issues: string[] = [];
  const rawTeam = readEnvString(env.APPLE_TEAM_ID, env.PUBLIC_APPLE_TEAM_ID);
  const { teamId, configured: teamConfigured } = resolveAppleTeamId(env);
  if (
    !teamConfigured ||
    teamId === UNCONFIGURED_APPLE_TEAM_ID_PLACEHOLDER ||
    rawTeam.toUpperCase().includes(UNCONFIGURED_APPLE_TEAM_ID_PLACEHOLDER)
  ) {
    issues.push(
      'APPLE_TEAM_ID (or PUBLIC_APPLE_TEAM_ID) must be a valid 10-character Apple Developer Team ID and never REPLACE_TEAM_ID',
    );
  }

  const appStoreId = resolveAppStoreId(env);
  if (!appStoreId) {
    issues.push(
      'PUBLIC_APP_STORE_ID (or APPLE_APP_STORE_ID) must be a valid 6-15 digit non-zero App Store numeric ID',
    );
  }

  const rawBundle = readEnvString(env.APPLE_BUNDLE_ID, env.PUBLIC_APPLE_BUNDLE_ID);
  if (rawBundle && !BUNDLE_ID_RE.test(rawBundle)) {
    issues.push(
      'APPLE_BUNDLE_ID (or PUBLIC_APPLE_BUNDLE_ID) must be a valid reverse-DNS bundle identifier when provided',
    );
  }

  if (issues.length > 0) {
    throw new Error(
      `[AASA fail-closed] REQUIRE_APPLE_IDS=1 production build blocked: ${issues.join('; ')}.`,
    );
  }

  return { teamId, appStoreId: appStoreId! };
}

export function resolveAppleTeamId(env: AasaEnvLike = {}): {
  teamId: string;
  configured: boolean;
} {
  const raw = readEnvString(env.APPLE_TEAM_ID, env.PUBLIC_APPLE_TEAM_ID).toUpperCase();
  if (TEAM_ID_RE.test(raw)) {
    return { teamId: raw, configured: true };
  }
  return { teamId: UNCONFIGURED_APPLE_TEAM_ID_PLACEHOLDER, configured: false };
}

export function resolveAppleBundleId(env: AasaEnvLike = {}): string {
  const raw = readEnvString(env.APPLE_BUNDLE_ID, env.PUBLIC_APPLE_BUNDLE_ID);
  if (BUNDLE_ID_RE.test(raw)) {
    return raw;
  }
  return DEFAULT_APPLE_BUNDLE_ID;
}

export function buildAasaDocument(env: AasaEnvLike = {}): AasaDocument {
  assertAppleIdsConfigured(env);
  const { teamId } = resolveAppleTeamId(env);
  const bundleId = resolveAppleBundleId(env);
  const fullAppId = `${teamId}.${bundleId}`;

  return {
    applinks: {
      details: [
        {
          appIDs: [fullAppId],
          components: AASA_UNIVERSAL_LINK_COMPONENTS.map((rule) => ({ ...rule })),
        },
      ],
    },
    webcredentials: {
      apps: [fullAppId],
    },
  };
}

export function resolveAppStoreId(env: AasaEnvLike = {}): string | null {
  const raw = readEnvString(env.PUBLIC_APP_STORE_ID, env.APPLE_APP_STORE_ID);
  if (!APP_STORE_ID_RE.test(raw)) return null;
  // Reject obvious all-zero placeholders like 0000000000.
  if (/^0+$/.test(raw)) return null;
  return raw;
}

export function resolveAppStoreUrl(env: AasaEnvLike = {}): string | null {
  const id = resolveAppStoreId(env);
  return id ? `https://apps.apple.com/app/id${id}` : null;
}

export function buildSmartAppBannerContent(options: {
  appStoreId?: AasaEnvValue;
  canonicalUrl: string;
}): string | null {
  const id = resolveAppStoreId({ PUBLIC_APP_STORE_ID: options.appStoreId ?? undefined });
  if (!id) return null;
  const cleanUrl = (options.canonicalUrl || '').trim();
  if (/^https:\/\/go2china\.space(\/[^\s,]*)?$/.test(cleanUrl)) {
    return `app-id=${id}, app-argument=${cleanUrl}`;
  }
  return `app-id=${id}`;
}
