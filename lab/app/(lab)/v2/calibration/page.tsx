import { loadV2Calibration, loadV2Overview } from '@/lib/v2/repository';
import { CalibrationClient } from './calibration-client';

export default async function V2CalibrationPage() {
  const [cal, overview] = await Promise.all([loadV2Calibration(), loadV2Overview()]);
  const seen = new Set<string>();
  const availableCases: { case_id: string; split: 'dev' | 'val'; title: string }[] = [];
  for (const run of overview.snapshot.runs) {
    if (run.split === 'sealed_holdout') continue;
    for (const c of run.cases ?? []) {
      if (seen.has(c.case_id)) continue;
      seen.add(c.case_id);
      availableCases.push({ case_id: c.case_id, split: run.split, title: c.title });
    }
  }
  return (
    <CalibrationClient
      initialMeta={cal.meta}
      initialLabels={cal.labels}
      initialSnapshots={cal.snapshots}
      initialSource={cal.source}
      dbSchema={cal.dbSchema}
      availableCases={availableCases}
    />
  );
}
