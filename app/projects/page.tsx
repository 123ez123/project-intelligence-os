import { ProjectsWorkspace } from '@/components/projects-workspace';
import { WorkspaceShell } from '@/components/workspace-shell';
import { loadProjects } from '@/lib/api';

export default async function ProjectsPage({
  searchParams,
}: {
  searchParams: Promise<{ project?: string | string[] }>;
}) {
  const result = await loadProjects();
  const requestedProject = (await searchParams).project;
  return (
    <WorkspaceShell active="/projects">
      <ProjectsWorkspace result={result} initialProjectId={typeof requestedProject === 'string' ? requestedProject : undefined} />
    </WorkspaceShell>
  );
}
