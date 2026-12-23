import { loadV2Gepa } from '@/lib/v2/repository';
import { GepaClient } from './gepa-client';

export default async function V2GepaPage() {
  const data = await loadV2Gepa();
  return (
    <GepaClient
      proposalsSource={data.proposalsSource}
      trajectoriesSource={data.trajectoriesSource}
      evolutionSource={data.evolutionSource}
      dbSchema={data.dbSchema}
      allowedSlots={data.allowedSlots}
      forbiddenSlots={data.forbiddenSlots}
      evolution={data.evolution}
      proposals={data.proposals}
      trajectoryExports={data.trajectoryExports}
      trajectoryPreview={data.trajectoryPreview}
    />
  );
}
