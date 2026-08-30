import { ArrowLeft, CircleDashed, Radar } from 'lucide-react';
import Link from 'next/link';

import { Badge } from '@/components/ui/badge';
import { buttonVariants } from '@/components/ui/button';
import { cn } from '@/lib/utils';

type PhasePlaceholderProps = {
  title: string;
  phase: string;
  focus: string;
};

export function PhasePlaceholder({ title, phase, focus }: PhasePlaceholderProps) {
  return (
    <main className="grid min-h-svh place-items-center bg-background px-5 text-foreground">
      <section className="w-full max-w-xl rounded-lg border border-border bg-card p-6 sm:p-8">
        <div className="mb-8 flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2 text-sm font-semibold tracking-tight">
            <span className="grid size-8 place-items-center rounded-lg border border-primary/25 bg-primary/10 text-primary">
              <Radar className="size-4" aria-hidden="true" />
            </span>
            Project Intel
          </Link>
          <Badge variant="outline" className="border-white/10 bg-white/5 text-muted-foreground">
            {phase}
          </Badge>
        </div>

        <CircleDashed className="mb-4 size-5 text-primary" aria-hidden="true" />
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-2 text-sm leading-6 text-muted-foreground">{focus}</p>
        <p className="mt-4 text-xs text-muted-foreground">Phase 0 只建立页面入口；真实数据与操作会在对应阶段接入。</p>

        <Link href="/" className={cn(buttonVariants(), 'mt-8')}>
          <ArrowLeft data-icon="inline-start" />
          返回总览
        </Link>
      </section>
    </main>
  );
}
