import { PersonaWorkspace } from '@/components/persona-workspace';
import { loadPersona } from '@/lib/api';

export default async function PersonaPage() {
  return <PersonaWorkspace result={await loadPersona()} />;
}
