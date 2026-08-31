import { SettingsWorkspace } from '@/components/settings-workspace';
import { WorkspaceShell } from '@/components/workspace-shell';
import { loadSettings } from '@/lib/api';

export default async function SettingsPage() {
  return (
    <WorkspaceShell active="/settings">
      <SettingsWorkspace result={await loadSettings()} />
    </WorkspaceShell>
  );
}
