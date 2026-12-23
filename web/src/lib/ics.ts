// Pure RFC 5545 .ics calendar file generator with proper escaping, UTF-8 octet folding and CRLF.

export interface IcsEventInput {
  uid: string;
  summary: string;
  description: string;
  url?: string;
  startUtcMs: number;
  durationMinutes?: number;
  alarmMinutesBefore?: number;
  dtStampUtcMs?: number;
}

function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

export function formatIcsUtc(utcMs: number): string {
  const d = new Date(utcMs);
  return (
    String(d.getUTCFullYear()) +
    pad2(d.getUTCMonth() + 1) +
    pad2(d.getUTCDate()) +
    'T' +
    pad2(d.getUTCHours()) +
    pad2(d.getUTCMinutes()) +
    pad2(d.getUTCSeconds()) +
    'Z'
  );
}

export function escapeIcsText(value: string): string {
  return String(value)
    .replace(/\\/g, '\\\\')
    .replace(/\r\n|\r|\n/g, '\\n')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,');
}

// RFC 5545 §3.1: fold lines at 75 octets without splitting multi-byte UTF-8 characters.
export function foldIcsLine(line: string): string {
  const encoder = new TextEncoder();
  const limit = 75;
  if (encoder.encode(line).length <= limit) return line;

  const chunks: string[] = [];
  let current = '';
  let currentBytes = 0;

  for (const ch of line) {
    const chBytes = encoder.encode(ch).length;
    const maxBytes = chunks.length === 0 ? limit : limit - 1; // leading space takes 1 octet
    if (currentBytes + chBytes > maxBytes && current.length > 0) {
      chunks.push(current);
      current = ch;
      currentBytes = chBytes;
    } else {
      current += ch;
      currentBytes += chBytes;
    }
  }
  if (current.length > 0) {
    chunks.push(current);
  }
  return chunks.join('\r\n ');
}

export function buildTicketReleaseIcs(input: IcsEventInput): string {
  const durationMinutes = input.durationMinutes ?? 15;
  const alarmMinutesBefore = input.alarmMinutesBefore ?? 30;
  const dtStamp = formatIcsUtc(input.dtStampUtcMs ?? Date.now());
  const dtStart = formatIcsUtc(input.startUtcMs);
  const dtEnd = formatIcsUtc(input.startUtcMs + durationMinutes * 60 * 1000);
  const cleanUid = input.uid.replace(/[^a-zA-Z0-9._@-]/g, '-');

  const rawLines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Go2China//Ticket Release Calculator//EN',
    'CALSCALE:GREGORIAN',
    'METHOD:PUBLISH',
    'BEGIN:VEVENT',
    `UID:${cleanUid}`,
    `DTSTAMP:${dtStamp}`,
    `DTSTART:${dtStart}`,
    `DTEND:${dtEnd}`,
    `SUMMARY:${escapeIcsText(input.summary)}`,
    `DESCRIPTION:${escapeIcsText(input.description)}`,
  ];

  if (input.url && /^https?:\/\//i.test(input.url)) {
    rawLines.push(`URL:${input.url.replace(/[\r\n]/g, '')}`);
  }

  if (alarmMinutesBefore > 0) {
    rawLines.push(
      'BEGIN:VALARM',
      'ACTION:DISPLAY',
      `DESCRIPTION:${escapeIcsText(input.summary)}`,
      `TRIGGER:-PT${Math.round(alarmMinutesBefore)}M`,
      'END:VALARM',
    );
  }

  rawLines.push('END:VEVENT', 'END:VCALENDAR');
  return rawLines.map(foldIcsLine).join('\r\n') + '\r\n';
}
