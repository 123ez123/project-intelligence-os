import { PersonaWorkspace } from '@/components/persona-workspace';
import { WorkspaceShell } from '@/components/workspace-shell';
import { loadPersona } from '@/lib/api';

export default async function PersonaPage() {
  return (
    <WorkspaceShell active="/persona">
      <PersonaWorkspace result={await loadPersona()} />
    </WorkspaceShell>
  );
}
