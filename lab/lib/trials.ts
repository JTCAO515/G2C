// Format and thinking-depth trials. Each trial contestant differs from its baseline in exactly one thing (the
// format/length blocks of the prompt, or the thinking depth), plays in the same rounds as that baseline and is
// scored by the same blind jury, so the difference between the two is the effect of that one thing.
import repo from '../data/repo-snapshot.json';
import map from '../data/harness-snapshot.json';
import { thinkingMode, type Depth } from './providers';
import { buildFormatVariants, type FormatVariant } from './trial-prompts';
import { DEFAULT_CONTESTANTS, LIVE_ID, PRODUCTION_DEPTH, PRODUCTION_MODEL } from './config';

export type { FormatVariant };
export { TRIAL_RULES } from './trial-stats';

export type TrialKind = 'format' | 'depth';

export type TrialSeed = {
  id: string;
  label: string;
  model: string;
  thinking: boolean;
  depth: Depth | null;
  promptId: string;
  trial: TrialKind;
  baseline: string; // contestant the trial is compared with, pulled into every round the trial plays
  note: string;
};

export function formatVariants(): FormatVariant[] {
  return buildFormatVariants(repo.prompts as Record<string, string>, map.prompt_blocks as { name: string; text: string }[]);
}

// 2026-12-03 (JT): the live Lio is DeepSeek Flash at thinking "low", and only domestic models answer. The earlier
// trials reached their conclusions and are switched off (their answers stay on the trials page):
// - format variants on Qwen 4 Max: the one-screen version lost about 8 points, the others showed no clear difference;
// - thinking depth on Qwen 4 Max, Qwen 3.8 Flash, DeepSeek V4 Pro, Doubao, GLM, Gemini and GPT: a little thinking
//   (low) carried almost all of the gain, more only cost time.
// What is left is the live model's own ladder: every other thinking level of DeepSeek Flash, paired with the live
// Lio, so each level's score, time and cost difference is measured on the same questions.
const LIVE_LADDER: [Depth, string][] = [
  ['off', '不思考：最快最省，看丢多少分。'],
  ['medium', 'DeepSeek 默认档（effort high）：看比 low 多花的时间换不换得来分。'],
  ['high', '最深档（effort max）：上限参考。'],
];

export function trialSeeds(): TrialSeed[] {
  const live: TrialSeed[] = LIVE_LADDER.filter(([d]) => d !== PRODUCTION_DEPTH).map(([d, note]) => {
    const mode = thinkingMode(PRODUCTION_MODEL, d !== 'off', d);
    return {
      id: `trial-live-${d}`, label: `思考·现役 DeepSeek Flash ${mode}`, model: PRODUCTION_MODEL, thinking: d !== 'off', depth: d,
      promptId: 'p-baseline', trial: 'depth', baseline: LIVE_ID, note: `${note}基线为现役（${thinkingMode(PRODUCTION_MODEL, true, PRODUCTION_DEPTH)}）。`,
    };
  });
  const referenceLevels: Record<string, Depth[]> = {
    'ref-qwen-max': ['low', 'medium', 'high'],
    'ref-doubao-pro': ['low', 'medium', 'high'],
    'ref-hunyuan-hy4-flash': ['high'],
    'ref-kimi-k26': ['high'],
  };
  const references = DEFAULT_CONTESTANTS.flatMap((base) =>
    (referenceLevels[base.id] ?? []).map((depth): TrialSeed => ({
      id: `trial-depth-v2-${base.id}-${depth}`,
      label: `思考·${base.label} ${thinkingMode(base.model, true, depth)}`,
      model: base.model, thinking: true, depth, promptId: 'p-baseline', trial: 'depth', baseline: base.id,
      note: `同一模型、同一提示词，对照 ${thinkingMode(base.model, base.thinking, base.depth ?? null)}。`,
    })));
  return [...live, ...references];
}
