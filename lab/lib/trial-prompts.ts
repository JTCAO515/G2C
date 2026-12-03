// The format-trial prompts: the flat baseline with its FORMAT / LENGTH blocks replaced. Pure (no imports), so
// tests can build them from the snapshots and check what each variant forbids.
export type PromptSet = Record<string, string>;
export type PromptBlock = { name: string; text: string };

export function buildFormatVariants(prompts: PromptSet, blocks: PromptBlock[]) {
  const block = (name: string) => {
    const found = blocks.find((b) => b.name === name);
    if (!found) throw new Error(`harness snapshot has no block ${name}`);
    return found.text;
  };
  /** The flat baseline prompt with its FORMAT and LENGTH blocks replaced; throws if a block is not found as is. */
  function withBlocks(format: string | null, length: string | null): { zh: string; en: string } {
    const swap = (text: string) => {
      let out = text;
      for (const [name, next] of [['FORMAT.flat', format], ['LENGTH.flat', length]] as const) {
        if (next === null) continue;
        const old = block(name);
        if (!out.includes(old)) throw new Error(`baseline prompt does not contain ${name}`);
        out = out.replace(old, next);
      }
      return out;
    };
    return { zh: swap(prompts.zh_flat), en: swap(prompts.en_flat) };
  }

  const v = (promptId: string, label: string, note: string, text: { zh: string; en: string }): FormatVariant =>
    ({ promptId, contestantId: `trial-${promptId.slice(2)}`, label, note, ...text });
  return [
    v('p-fmt-onescreen', '一屏版', '现役另一套版式：第一段只写一句直接答案，再列至多三点，正文 80–200 字。',
      { zh: prompts['zh_one-screen'], en: prompts['en_one-screen'] }),
    v('p-fmt-headings', '小标题版', '两部分以上的回答用 ## 小标题分节（App 显示为加大加粗）；一两句的回答不加标题。',
      withBlocks('Use short sentences. When the answer has two or more parts (days, options, or steps and tips), start each part with a short ## heading of at most 12 Chinese characters or 6 English words; use numbered steps for procedures and bullet lists for options; bold only place names and key numbers. A reply of one or two sentences gets no heading. Never tables, code blocks, quotes, underlines or links.', null)),
    v('p-fmt-links', '官方链接版', '允许给官方网站链接（只限确定存在的官网，至多两个），测试链接的用处和编造风险。',
      withBlocks('Use short sentences. Use numbered steps, bullet lists and bold short labels when they make the answer easier to scan; never tables or # headings. When an official website is the place to book, buy or check (for example the Palace Museum, China Railway 12306 or a city metro), give it as a Markdown link [name](https://…). Use at most two links, and only for sites you are certain exist; do not guess an address.', null)),
    v('p-fmt-split', '分条消息版', '像朋友发消息一样拆成 2–3 条短消息（单独一行 --- 分隔）：第一条直接答案，第二条细节，可选第三条提示或追问。',
      withBlocks('Reply as two or three short chat messages, the way a local friend texts. Put a line containing only --- between messages. Message 1 is the direct answer in one or two sentences. Message 2 holds the details: numbered steps, options or the day plan; bold only place names and key numbers. An optional message 3 is one practical tip or the follow-up question. A greeting, thanks or one-line fact is a single message. Never tables, # headings or links.', null)),
    v('p-fmt-brief', '简短聊天版', '像聊天：两到四个短段落，不用列表和标题，篇幅约为现役的一半。',
      withBlocks('Write like a chat message from a local friend: two to four short paragraphs, no lists and no headings; bold only the one or two names that matter most. Never tables or links.',
        'Keep it short: most answers 60–150 Chinese characters or 40–90 English words; comparisons up to 220 characters or 130 words; a day-by-day plan up to 300 characters or 180 words, one line per day. In an emergency keep every life-saving step.')),
    v('p-fmt-detailed', '详细版', '版式同现役，篇幅放宽到约 1.5–2 倍，测试“更详细”是否更好。',
      withBlocks(null, 'Be thorough. Practical questions such as transport, payment, internet, visas, food and etiquette: 250–450 Chinese characters or 150–270 English words, with 4–8 numbered steps when there is a procedure and the common pitfalls. Recommendations and comparisons: up to 700 characters or 420 words, with the reason for each option. A day-by-day plan: one section per day with morning, afternoon and evening, up to 1400 characters or 850 words in total. Name metro lines and stations, rough walking or ride times, and practical tips such as passport reservations, a cash backup or busy hours.')),
  ];
}

export type FormatVariant = { promptId: string; contestantId: string; label: string; note: string; zh: string; en: string };
