import { loadV2Triage } from '@/lib/v2/repository';
import { TriageClient } from './triage-client';

export default async function V2TriagePage() {
  const data = await loadV2Triage();
  return (
    <TriageClient
      report={data.report}
      initialDecisions={data.decisions}
      initialPromoted={data.promotedCases}
      triageSource={data.triageSource}
      decisionsSource={data.decisionsSource}
      promotedSource={data.promotedSource}
      dbSchema={data.dbSchema}
    />
  );
}
