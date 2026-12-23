// Serializes a verified Go2China guide into a clean, zero-noise plain-text Markdown mirror.
import type { GuideEntry, GuideUiStrings } from '../data/guides-types';
import { SITE_URL } from '../data/seo';

export function guidePath(locale: 'en' | 'ja' | 'ko', slug: string): string {
  return locale === 'en' ? `/guides/${slug}` : `/${locale}/guides/${slug}`;
}

export function renderGuideMarkdown(params: {
  guide: GuideEntry;
  locale: 'en' | 'ja' | 'ko';
  ui: GuideUiStrings;
  lastVerified: string;
  reviewNote?: string;
}): string {
  const { guide, locale, ui, lastVerified, reviewNote } = params;
  const canonical = `${SITE_URL}${guidePath(locale, guide.slug)}`;
  const lines: string[] = [];

  lines.push(`# ${guide.title}`, '');
  lines.push(`> ${guide.summary}`, '');
  lines.push(`- Canonical HTML: ${canonical}`);
  lines.push(`- ${ui.lastVerifiedLabel}: ${lastVerified}`);
  lines.push(`- Brand: Go2China (${SITE_URL}/) — Travel companion app & Lio AI travel adviser`);
  lines.push(`- Methodology: ${SITE_URL}/methodology`);

  if (reviewNote) {
    lines.push('', `> Note: ${reviewNote}`);
  }

  lines.push('', `## ${ui.verifiedSummaryHeading}`, '');
  lines.push(guide.verifiedAnswer, '');
  lines.push(`**${ui.appliesToLabel}:** ${guide.appliesTo}`);

  if (guide.sources.length) {
    lines.push('', `### ${ui.officialSourcesLabel}`);
    for (const s of guide.sources) {
      lines.push(`- [${s.label}](${s.url})`);
    }
  }

  for (const section of guide.sections) {
    lines.push('', `## ${section.heading}`);
    for (const p of section.paragraphs) {
      lines.push('', p);
    }
    if (section.bullets && section.bullets.length) {
      lines.push('');
      for (const b of section.bullets) {
        lines.push(`- ${b}`);
      }
    }
    if (section.table) {
      lines.push('');
      lines.push(`| ${section.table.headers.join(' | ')} |`);
      lines.push(`| ${section.table.headers.map(() => '---').join(' | ')} |`);
      for (const row of section.table.rows) {
        lines.push(`| ${row.map((c) => c.replace(/\|/g, '\\|')).join(' | ')} |`);
      }
      if (section.table.caption) {
        lines.push('', `_${section.table.caption}_`);
      }
    }
    if (section.subsections) {
      for (const sub of section.subsections) {
        lines.push('', `### ${sub.heading}`);
        for (const p of sub.paragraphs) {
          lines.push('', p);
        }
        if (sub.bullets && sub.bullets.length) {
          lines.push('');
          for (const b of sub.bullets) {
            lines.push(`- ${b}`);
          }
        }
      }
    }
  }

  if (guide.relatedTool) {
    lines.push('', `## ${ui.relatedToolLabel}`);
    lines.push('', `- [${guide.relatedTool.label}](${SITE_URL}${guide.relatedTool.href}): ${guide.relatedTool.desc}`);
  }

  if (guide.faqs.length) {
    lines.push('', `## ${ui.faqHeading}`);
    for (const item of guide.faqs) {
      lines.push('', `### ${item.q}`, '', item.a);
    }
  }

  lines.push('', '---', '');
  lines.push(`- ${ui.earlyAccessCta}: ${SITE_URL}${locale === 'en' ? '/#early-access' : `/${locale}#early-access`}`);
  lines.push(`- All guides: ${SITE_URL}${locale === 'en' ? '/guides' : `/${locale}/guides`}`);
  lines.push('');

  return lines.join('\n');
}
