import { TestLabWorkspace } from '@/components/test-lab-workspace';
import { WorkspaceShell } from '@/components/workspace-shell';
import { loadTestLab } from '@/lib/api';

export default async function TestLabPage({
  searchParams,
}: {
  searchParams: Promise<{ project?: string | string[] }>;
}) {
  const result = await loadTestLab();
  const requestedProject = (await searchParams).project;
  return (
    <WorkspaceShell active="/test-lab">
      <TestLabWorkspace result={result} initialProjectId={typeof requestedProject === 'string' ? requestedProject : undefined} />
    </WorkspaceShell>
  );
}
