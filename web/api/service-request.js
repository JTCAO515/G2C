// POST /api/service-request
// Request form for an English–Chinese business companion in Guangzhou (#1777). A person on our team reads
// each request and replies by email. Visitors only ever talk to go2china.space.
//
// SERVICE_REQUEST_ENABLED is the switch, and it must stay false until all of these are true:
//   1. The privacy policy (docs/privacy/privacy-policy.md) is public at /privacy; its first publication
//      needs JT's own sign-off. The form links to /privacy.
//   2. DEFAULT_DESTINATION in api/_service-request-destination.js is the service lane's request backend
//      (W9, contract #1768), not the log-only stand-in.
//   3. The coordinator has named who receives the requests, and one test request has reached them (#32).
// While it is false this endpoint answers 404 to every request and reads nothing.
// The page has its own copy of the switch in service-request.js; scripts/test_web_service_request.cjs
// checks that the two agree. Turning it on means changing both constants (and the destination).
"use strict";

const {
  POLICY_VERSION,
  checkPolicyVersion,
  emailAddress,
  generateRefId,
  readForm,
  send,
  text
} = require("./_form");

const { DEFAULT_DESTINATION } = require("./_service-request-destination");

const SERVICE_REQUEST_ENABLED = false;

// The only service and city the form offers. The server sets the city itself; the browser cannot change it.
const SERVICE = "English–Chinese business companion";
const CITY = "Guangzhou";
const LANGUAGES = ["en", "zh", "ru", "es", "fr", "ar", "ja", "ko"];
const LIMITS = { name: 100, note: 1000 };
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const DAY_MS = 24 * 60 * 60 * 1000;
const BEIJING_OFFSET_MS = 8 * 60 * 60 * 1000;
const MAX_DAYS_AHEAD = 365;
// Every box on the form must be ticked (PIPIA addendum 13.4): read the privacy policy, plus three separate
// consents. Each must be literally true; a missing box answers 400 and nothing is forwarded.
const CONSENTS = ["readPolicy", "consentTravel", "consentCompanion", "consentCrossBorder"];

const beijingDate = (ms) => new Date(ms + BEIJING_OFFSET_MS).toISOString().slice(0, 10);

// A real calendar date (YYYY-MM-DD) from today in Beijing up to MAX_DAYS_AHEAD days ahead.
function checkDate(value, nowMs) {
  if (typeof value !== "string" || !DATE.test(value)) return "";
  const ms = Date.parse(`${value}T00:00:00Z`);
  if (Number.isNaN(ms) || new Date(ms).toISOString().slice(0, 10) !== value) return "";
  if (value < beijingDate(nowMs) || value > beijingDate(nowMs + MAX_DAYS_AHEAD * DAY_MS)) return "";
  return value;
}

// Validates the browser payload once, here at the trust boundary.
// Returns { ok, data }, or { ok: false, status, error, field }: 400 for a missing consent, 422 otherwise.
function validate(body, nowMs = Date.now()) {
  if (!body || typeof body !== "object" || Array.isArray(body)) return { ok: false, status: 422, error: "invalid", field: "body" };
  const unticked = CONSENTS.find((name) => body[name] !== true);
  if (unticked) return { ok: false, status: 400, error: "consent_required", field: unticked };
  const policyCheck = checkPolicyVersion(body);
  if (!policyCheck.ok) {
    return {
      ok: false,
      status: 400,
      error: "policy_version_mismatch",
      field: "policyVersion",
      expectedPolicyVersion: policyCheck.expectedPolicyVersion
    };
  }
  const data = {
    service: SERVICE,
    city: CITY,
    name: text(body.name, LIMITS.name),
    email: emailAddress(body.email),
    date: checkDate(body.date, nowMs),
    note: text(body.note, LIMITS.note),
    lang: LANGUAGES.includes(body.lang) ? body.lang : "en",
    consents: [...CONSENTS],
    policyVersion: policyCheck.policyVersion
  };
  const invalid = (field) => ({ ok: false, status: 422, error: "invalid", field });
  if (body.service !== SERVICE) return invalid("service");
  if (!data.name) return invalid("name");
  if (!data.email) return invalid("email");
  if (!data.date) return invalid("date");
  return { ok: true, data };
}

function createHandler({ enabled, destination, now = Date.now }) {
  return async function handler(req, res) {
    // Switched off: behave as if the endpoint did not exist. Nothing is read, logged or forwarded.
    if (!enabled) return send(res, 404, { ok: false, error: "not_found" });

    const form = await readForm(req, res);
    if (!form) return;
    const checked = validate(form.body, now());
    if (!checked.ok) {
      const payload = { ok: false, error: checked.error, field: checked.field };
      if (checked.expectedPolicyVersion) payload.expectedPolicyVersion = checked.expectedPolicyVersion;
      return send(res, checked.status, payload);
    }

    const refId = generateRefId("SR");
    try {
      await destination.deliver({ ...checked.data, refId, receivedAt: new Date(now()).toISOString() });
      return send(res, 200, { ok: true, refId, policyVersion: checked.data.policyVersion });
    } catch (_) {
      // The error may quote the request; log only that delivery failed.
      console.error("service-request: delivery failed");
      return send(res, 502, { ok: false, error: "upstream" });
    }
  };
}

module.exports = createHandler({ enabled: SERVICE_REQUEST_ENABLED, destination: DEFAULT_DESTINATION });
module.exports.SERVICE_REQUEST_ENABLED = SERVICE_REQUEST_ENABLED;
module.exports.POLICY_VERSION = POLICY_VERSION;
module.exports.SERVICE = SERVICE;
module.exports.CONSENTS = CONSENTS;
module.exports.createHandler = createHandler;
module.exports.validate = validate;
