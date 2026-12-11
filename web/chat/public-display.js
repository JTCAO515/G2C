// Keep the browser display boundary aligned with the App's LioPublicDisplay.
const privateHosts = new Set(['restapi.amap.com', 'api.go2china.space', 'api-beta.go2china.space']);
const internalTerms = /(?:^|[^A-Za-z0-9_])(?:RUN|NEEDS|INTENT|RLS|UNKNOWN|Needs)(?![A-Za-z0-9_])/;
const serviceDetails =
  /(?:^|[^A-Za-z0-9_])(?:backend|payload|idempotency|reconciliation|request\s+id|(?:signed|operation|request)\s+receipt|original\s+(?:request|action|operation)|run_id|message_id|conversation_id|scope_id|trip_id|job_id|attempt_id|operation_id|candidate_id|source_id|input_sha256|TripProposal|message-send|commit_unknown)(?![A-Za-z0-9_])|[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}/i;
const controlMarkup =
  /<\s*\/?\s*(?:think|analysis|tool_call|tool_result|function_call)(?:\s|>)|\b(?:tool_calls?|function_call)\b|\b(?:calling|invoking)\s+amap\b|工具调用|调用\s*(?:高德|amap)|规划候选|消息投递|原回执|原(?:请求|操作|动作|字节)|(?:高德天气|后台|服务)接口|(?:^|[^a-z0-9])scope[*_`"'\]]*\s*[:=]|\blocal:https?:\/\/[^\s<>]+:[^\s<>]+/i;
function blockedHost(url) {
  return privateHosts.has(url.hostname.toLowerCase().replace(/^\.+|\.+$/g, ''));
}
export function publicSource(raw) {
  try {
    const url = new URL(raw);
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password && !blockedHost(url)
      ? url.href
      : null;
  } catch {
    return null;
  }
}
export function permitsText(text) {
  if (
    typeof text !== 'string' ||
    internalTerms.test(text) ||
    serviceDetails.test(text) ||
    controlMarkup.test(text)
  )
    return false;
  for (const match of text.matchAll(/https?:\/\/[^\s<>，]*/gi)) {
    const address = match[0].split(/[/?#]/).slice(0, 3).join('/');
    for (const s of [address, address.split(/[()（）\[\]{}"']/)[0]]) {
      let u;
      try {
        u = new URL(s.replace(/["')\]}`，。,.!;:]+$/u, ''));
      } catch {
        continue;
      }
      if (blockedHost(u)) return false;
    }
  }
  return true;
}
