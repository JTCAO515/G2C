// Turns of one Lab answer as (traveler message, reply) pairs, for the read-only live-answers export.
export type Message = { role: string; content: string };

export function pairTurns(transcript: Message[] | null): { user: string; reply: string }[] {
  const turns: { user: string; reply: string }[] = [];
  let user: string | null = null;
  for (const message of transcript ?? []) {
    if (message.role === 'user') user = message.content;
    else if (message.role === 'assistant' && user !== null) {
      turns.push({ user, reply: message.content ?? '' });
      user = null;
    }
  }
  return turns;
}
