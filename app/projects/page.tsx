import { ProjectsWorkspace } from '@/components/projects-workspace';
import { WorkspaceShell } from '@/components/workspace-shell';
import { loadProjects } from '@/lib/api';

export default async function ProjectsPage() {
  const result = await loadProjects();
  return (
    <WorkspaceShell active="/projects">
      <ProjectsWorkspace result={result} />
    </WorkspaceShell>
  );
}
