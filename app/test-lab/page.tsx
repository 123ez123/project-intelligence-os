import { TestLabWorkspace } from '@/components/test-lab-workspace';
import { WorkspaceShell } from '@/components/workspace-shell';
import { loadTestLab } from '@/lib/api';

export default async function TestLabPage() {
  const result = await loadTestLab();
  return (
    <WorkspaceShell active="/test-lab">
      <TestLabWorkspace result={result} />
    </WorkspaceShell>
  );
}
