import { WorkspaceShell } from '@/components/workspace-shell';

export default function Loading() {
  return (
    <WorkspaceShell active="">
      <main className="workspace-page mx-auto max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8" aria-busy="true" aria-label="正在加载工作台">
        <div className="mb-7 space-y-3">
          <div className="skeleton h-7 w-40" />
          <div className="skeleton h-4 w-72 max-w-full" />
        </div>
        <div className="mb-5 grid grid-cols-2 overflow-hidden rounded-lg border border-border lg:grid-cols-4">
          {[0, 1, 2, 3].map((item) => <div key={item} className="space-y-3 border-border p-4 odd:border-r lg:border-r lg:last:border-r-0"><div className="skeleton h-3 w-16" /><div className="skeleton h-6 w-12" /></div>)}
        </div>
        <div className="rounded-lg border border-border p-4">
          {[0, 1, 2].map((item) => <div key={item} className="flex items-center gap-4 border-b border-border py-4 last:border-0"><div className="skeleton size-8 rounded-full" /><div className="flex-1 space-y-2"><div className="skeleton h-4 w-2/5" /><div className="skeleton h-3 w-3/5" /></div></div>)}
        </div>
        <p className="sr-only">正在读取真实数据，请稍候。</p>
      </main>
    </WorkspaceShell>
  );
}
