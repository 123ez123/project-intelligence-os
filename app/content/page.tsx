import { ContentWorkspace } from '@/components/content-workspace';
import { loadContent } from '@/lib/api';

export default async function ContentPage() {
  return <ContentWorkspace result={await loadContent()} />;
}
