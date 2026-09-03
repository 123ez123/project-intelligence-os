import {
  ArrowRight,
  CheckCircle2,
  CircleAlert,
  CircleDollarSign,
  Clock3,
  DatabaseZap,
  Sparkles,
  type LucideIcon,
} from 'lucide-react';
import Link from 'next/link';

import { Badge } from '@/components/ui/badge';
import { buttonVariants } from '@/components/ui/button';
import type { DashboardData, DataResult } from '@/lib/api';
import { cn } from '@/lib/utils';

export function DashboardWorkspace({ result }: { result: DataResult<DashboardData> }) {
  const data = result.data;
  const hasScreenedProjects = data?.top_projects.some((project) => project.screening) ?? false;
  const budget = Number(data?.daily_budget_cny ?? 10);
  const cost = Number(data?.daily_cost_cny ?? 0);
  const budgetPercent = budget > 0 ? Math.min(100, Math.round((cost / budget) * 100)) : 0;
  const pendingActions = (data?.waiting_approval ?? 0) + (data?.pending_content_review ?? 0);
  const summaryItems: Array<{ label: string; value: string | number; icon: LucideIcon }> = [
    { label: '今日发现', value: data?.discovered_today ?? 0, icon: DatabaseZap },
    { label: '待处理', value: pendingActions, icon: CircleAlert },
    { label: '今日完成', value: data?.completed_today ?? 0, icon: CheckCircle2 },
    { label: 'AI 成本', value: `¥${cost.toFixed(2)}`, icon: CircleDollarSign },
  ];
  const automation = data?.automation;
  const automationRunning = automation?.runner_state === 'RUNNING';

  return (
    <main className="workspace-page mx-auto max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
      <div className="mb-6 flex items-start justify-between gap-4">
        <div>
          <div className="mb-2 flex items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">
              {hasScreenedProjects ? '今天最值得看' : '最新发现'}
            </h1>
            {data?.top_projects.length ? (
              <Badge variant="outline" className="border-primary/20 bg-primary/8 text-primary">
                {data.top_projects.length} 个
              </Badge>
            ) : null}
          </div>
          <p className="text-sm text-muted-foreground">
            {hasScreenedProjects ? '按个人相关度排序，只保留最值得判断的项目。' : '真实采集结果；完成 AI 初筛后会按相关度排序。'}
          </p>
        </div>
        <Link href="/projects" className={cn(buttonVariants(), 'hidden sm:inline-flex')}>
          查看全部项目 <ArrowRight data-icon="inline-end" />
        </Link>
      </div>

      {data ? (
        <section className="mb-4 grid grid-cols-2 overflow-hidden rounded-lg border border-border bg-card lg:grid-cols-4" aria-label="今日状态">
          {summaryItems.map(({ label, value, icon: Icon }, index) => (
            <div key={label} className={`workspace-reveal px-4 py-4 ${index > 0 ? 'border-l border-border' : ''} ${index > 1 ? 'border-t lg:border-t-0' : ''}`} style={{ animationDelay: `${index * 35}ms` }}>
              <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                <Icon className="size-3.5" aria-hidden="true" /> {label}
              </div>
              <p className="mt-2 font-mono text-lg tabular-nums text-slate-100">{String(value)}</p>
            </div>
          ))}
        </section>
      ) : null}

      {result.state === 'error' || result.state === 'unconfigured' ? (
        <section className="rounded-lg border border-amber-400/20 bg-amber-400/[0.04] px-5 py-10 text-center">
          <CircleAlert className="mx-auto mb-3 size-5 text-amber-300" aria-hidden="true" />
          <h2 className="text-sm font-medium">真实数据暂未连接</h2>
          <p className="mt-1 text-xs text-muted-foreground">连接后端后，这里只展示真实发现、研究与 Job 状态。</p>
        </section>
      ) : !data?.top_projects.length ? (
        <section className="rounded-lg border border-border bg-card px-5 py-10 text-center">
          <DatabaseZap className="mx-auto mb-3 size-5 text-primary" aria-hidden="true" />
          <h2 className="text-sm font-medium">尚未发现项目</h2>
          <p className="mt-1 text-xs text-muted-foreground">{automation?.message || '运行 Discovery 后，值得判断的结果会出现在这里。'}</p>
          <Link href="/settings" className={cn(buttonVariants({ variant: 'outline' }), 'mt-5')}>检查采集状态</Link>
        </section>
      ) : (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1.45fr)_minmax(300px,.55fr)]">
          <section className="overflow-hidden rounded-lg border border-border bg-card" aria-label="优先项目">
            <div className="hidden grid-cols-[minmax(0,1fr)_100px_100px_44px] border-b border-border px-4 py-2.5 text-[11px] font-medium text-muted-foreground lg:grid">
              <span>项目</span><span>相关度</span><span>趋势</span><span />
            </div>
            <div className="divide-y divide-border">
              {data.top_projects.map((project, index) => (
                <Link
                  key={project.id}
                  href={`/projects?project=${encodeURIComponent(project.id)}`}
                  className="interactive-row group grid gap-3 px-4 py-4 lg:grid-cols-[minmax(0,1fr)_100px_100px_44px] lg:items-center lg:gap-0"
                >
                  <div className="min-w-0 pr-5">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] text-muted-foreground">{String(index + 1).padStart(2, '0')}</span>
                      <h2 className="truncate text-sm font-medium text-slate-100">{project.title}</h2>
                    </div>
                    <p className="mt-1 truncate text-[13px] text-muted-foreground">{project.screening?.reason || project.description || '暂无说明'}</p>
                  </div>
                  <div className="flex items-center justify-between lg:block">
                    <span className="text-xs text-muted-foreground lg:hidden">相关度</span>
                    <span className="font-mono text-sm">{project.screening?.personal_relevance_score ?? '待初筛'}</span>
                  </div>
                  <div className="flex items-center justify-between lg:block">
                    <span className="text-xs text-muted-foreground lg:hidden">趋势</span>
                    <span className="font-mono text-sm text-primary">{project.trend_percent == null ? '—' : `${project.trend_percent > 0 ? '+' : ''}${project.trend_percent}%`}</span>
                  </div>
                  <ArrowRight className="hidden size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5 lg:block" aria-hidden="true" />
                </Link>
              ))}
            </div>
          </section>

          <div className="space-y-4">
            <section className="rounded-lg border border-border bg-card p-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold">需要你处理</h2>
                  <p className="mt-1 text-xs text-muted-foreground">只显示会阻塞流程的事项</p>
                </div>
                <Badge variant="outline" className={pendingActions ? 'border-violet-400/20 bg-violet-400/8 text-violet-300' : 'border-white/10 text-muted-foreground'}>
                  {pendingActions}
                </Badge>
              </div>
              <div className="mt-4 space-y-2 text-sm text-slate-200">
                {data.pending_content_review ? <Link href="/content" className="flex items-center justify-between hover:text-primary"><span>待审核内容</span><span className="font-mono">{data.pending_content_review}</span></Link> : null}
                {data.waiting_approval ? <p className="flex items-center justify-between"><span>等待预算或风险批准</span><span className="font-mono">{data.waiting_approval}</span></p> : null}
                {!pendingActions ? <p>当前没有需要你处理的事项。</p> : null}
              </div>
            </section>

            <section className="rounded-lg border border-border bg-card p-4">
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <CircleDollarSign className="size-3.5" aria-hidden="true" /> 今日 AI 预算
              </div>
              <div className="mt-3 flex items-end justify-between">
                <span className="font-mono text-lg">¥{cost.toFixed(2)}</span>
                <span className="font-mono text-xs text-muted-foreground">/ ¥{budget.toFixed(2)}</span>
              </div>
              <div className="mt-3 h-1 overflow-hidden rounded-full bg-white/8">
                <span className="block h-full rounded-full bg-primary transition-[width] duration-500 ease-out" style={{ width: `${budgetPercent}%` }} />
              </div>
              {!data.provider_configured ? <p className="mt-3 text-xs text-amber-200">LLM Provider 尚未配置</p> : null}
            </section>

            <section className="rounded-lg border border-border bg-card p-4">
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Clock3 className="size-3.5" aria-hidden="true" /> 最近完成
              </div>
              <p className="mt-3 text-sm text-slate-200">{data.latest_job ? `${data.latest_job.job_type} Job 已完成` : '暂无已完成 Job'}</p>
              {automation ? (
                <div className="mt-3 flex items-center justify-between gap-3 border-t border-border pt-3 text-xs" aria-live="polite">
                  <span className={`flex min-w-0 items-center gap-2 ${automation.status === 'ATTENTION' ? 'text-amber-200' : 'text-muted-foreground'}`}>
                    <span className={`status-dot ${automationRunning ? 'status-dot-running' : automation.status === 'ATTENTION' ? 'bg-amber-300' : 'bg-muted-foreground/60'}`} aria-hidden="true" />
                    <span>{automation.message}</span>
                  </span>
                  <span className="font-mono text-muted-foreground">{automation.source_count} 源</span>
                </div>
              ) : null}
            </section>
          </div>
        </div>
      )}

      <footer className="mt-6 flex items-center gap-2 text-[11px] text-muted-foreground">
        <Sparkles className="size-3.5 text-primary" aria-hidden="true" />
        <span>Complex system, simple surface · 先给结论，再按需展开细节</span>
      </footer>
    </main>
  );
}
