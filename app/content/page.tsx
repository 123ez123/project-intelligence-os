import { ContentWorkspace } from '@/components/content-workspace';
import { WorkspaceShell } from '@/components/workspace-shell';
import { loadContent } from '@/lib/api';

export default async function ContentPage() {
  return (
    <WorkspaceShell active="/content">
      <ContentWorkspace result={await loadContent()} />
    </WorkspaceShell>
  );
}
