import { DashboardWorkspace } from '@/components/dashboard-workspace';
import { WorkspaceShell } from '@/components/workspace-shell';
import { loadDashboard } from '@/lib/api';

export default async function Home() {
  const result = await loadDashboard();
  return (
    <WorkspaceShell active="/">
      <DashboardWorkspace result={result} />
    </WorkspaceShell>
  );
}
