// POST /api/early-access
// Receives the early access application from go2china.space and forwards it to the existing Jotform form
// through the official Jotform API. Visitors only ever talk to go2china.space, so the form works from
// mainland China, where Jotform's own pages are often unreachable.
//
// Environment (set in the Vercel project, never in the repo):
//   JOTFORM_API_KEY   required; a Jotform API key with write access to the form
//   JOTFORM_FORM_ID   optional; defaults to the current early access form
//   JOTFORM_API_BASE  optional; https://api.jotform.com (default), https://eu-api.jotform.com or https://hipaa-api.jotform.com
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

const DEFAULT_FORM_ID = "263094082842055";
const JOTFORM_API_BASES = new Set([
  "https://api.jotform.com", "https://eu-api.jotform.com", "https://hipaa-api.jotform.com"
]);
const REF_CHANNELS = new Set([
  "google", "bing", "chatgpt", "perplexity", "claude", "reddit", "social", "postcard", "direct"
]);

// Jotform question ids (qid) of the early access form, and the option values the form accepts.
const QID = { name: 11, email: 3, source: 4, country: 5, when: 6, dest: 7, needs: 8, note: 9 };
const VALUES = {
  source: ["Friend or family", "Search", "Instagram", "TikTok", "YouTube", "Xiaohongshu (RED)", "Reddit", "Event", "Other"],
  when: ["Within 3 months", "3–6 months", "6–12 months", "Not sure", "Already in China"],
  dest: ["Beijing", "Shanghai", "Xi’an", "Chengdu", "Guangzhou & Shenzhen", "Not sure"],
  needs: ["Payments", "Transport", "Trip planning", "Booking", "Food", "Language", "Visa & entry"]
};
const LIMITS = { name: 100, country: 80, destOther: 80, note: 1000 };

const list = (v, allowed) => (Array.isArray(v) ? [...new Set(v.filter((x) => allowed.includes(x)))] : []);

// Validates the browser payload once, here at the trust boundary. Returns { ok, data } or { ok: false, field }.
function validate(body) {
  if (!body || typeof body !== "object" || Array.isArray(body)) return { ok: false, field: "body" };
  const data = {
    name: text(body.name, LIMITS.name),
    email: emailAddress(body.email),
    source: VALUES.source.includes(body.source) ? body.source : "",
    country: text(body.country, LIMITS.country),
    when: VALUES.when.includes(body.when) ? body.when : "",
    dest: list(body.dest, VALUES.dest),
    destOther: text(body.destOther, LIMITS.destOther),
    needs: list(body.needs, VALUES.needs),
    note: text(body.note, LIMITS.note)
  };
  if (!data.name) return { ok: false, field: "name" };
  if (!data.email) return { ok: false, field: "email" };
  if (!data.source) return { ok: false, field: "source" };
  return { ok: true, data };
}

// Jotform API form fields, keyed by question id.
function buildSubmission(data) {
  const p = new URLSearchParams();
  p.append(`submission[${QID.name}]`, data.name);
  p.append(`submission[${QID.email}]`, data.email);
  p.append(`submission[${QID.source}]`, data.source);
  if (data.country) p.append(`submission[${QID.country}]`, data.country);
  if (data.when) p.append(`submission[${QID.when}]`, data.when);
  data.dest.forEach((d) => p.append(`submission[${QID.dest}][]`, d));
  if (data.destOther) p.append(`submission[${QID.dest}][other]`, data.destOther);
  data.needs.forEach((n) => p.append(`submission[${QID.needs}][]`, n));
  if (data.note) p.append(`submission[${QID.note}]`, data.note);
  return p;
}

async function handler(req, res) {
  const form = await readForm(req, res);
  if (!form) return;
  const { body } = form;

  // The visitor must agree to processing outside mainland China (our endpoint in Hong Kong, Jotform in the
  // United States). The Jotform form has no question for it, so the answer is checked here and not forwarded.
  if (body && typeof body === "object" && !Array.isArray(body) && body.consentAbroad !== true) {
    return send(res, 400, { ok: false, error: "consent_required", field: "consentAbroad" });
  }

  const policyCheck = checkPolicyVersion(body);
  if (!policyCheck.ok) {
    return send(res, 400, {
      ok: false,
      error: "policy_version_mismatch",
      field: "policyVersion",
      expectedPolicyVersion: policyCheck.expectedPolicyVersion
    });
  }

  const checked = validate(body);
  if (!checked.ok) return send(res, 422, { ok: false, error: "invalid", field: checked.field });

  const key = process.env.JOTFORM_API_KEY;
  if (!key) {
    console.error("early-access: JOTFORM_API_KEY is not set");
    return send(res, 503, { ok: false, error: "not_configured" });
  }
  const base = (process.env.JOTFORM_API_BASE || "https://api.jotform.com").replace(/\/+$/, "");
  if (!JOTFORM_API_BASES.has(base)) {
    console.error("early-access: JOTFORM_API_BASE is invalid");
    return send(res, 503, { ok: false, error: "not_configured" });
  }
  const formId = process.env.JOTFORM_FORM_ID || DEFAULT_FORM_ID;

  try {
    const r = await fetch(`${base}/form/${encodeURIComponent(formId)}/submissions`, {
      method: "POST",
      headers: { APIKEY: key, "Content-Type": "application/x-www-form-urlencoded" },
      body: buildSubmission(checked.data),
      redirect: "error",
      signal: AbortSignal.timeout(10000)
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || Number(j.responseCode) !== 200) {
      console.error("early-access: Jotform rejected the submission", r.status);
      return send(res, 502, { ok: false, error: "upstream" });
    }
    const channel = REF_CHANNELS.has(body.refChannel) ? body.refChannel : "direct";
    const refId = generateRefId("EA");
    const policyVersion = policyCheck.policyVersion;
    console.info("early-access: accepted", JSON.stringify({ channel, refId, policyVersion }));
    return send(res, 200, { ok: true, refId, policyVersion });
  } catch (_) {
    console.error("early-access: Jotform request failed");
    return send(res, 502, { ok: false, error: "upstream" });
  }
}

module.exports = handler;
module.exports.POLICY_VERSION = POLICY_VERSION;
module.exports.validate = validate;
module.exports.buildSubmission = buildSubmission;
