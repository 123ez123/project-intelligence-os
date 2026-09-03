'use client';

import { ArrowUpRight, Bookmark, Check, ChevronRight, CircleAlert, Search } from 'lucide-react';
import Link from 'next/link';
import { useEffect, useMemo, useRef, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { WorkspaceEmptyState } from '@/components/workspace-empty-state';
import { Input } from '@/components/ui/input';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import type { DataResult, ProjectDetail, ProjectItem, ProjectListResponse } from '@/lib/api';

const filters = [
  { key: 'all', label: '全部' },
  { key: 'saved', label: '收藏' },
  { key: 'researched', label: '已研究' },
  { key: 'ignored', label: '忽略' },
] as const;

const statusLabels: Record<string, string> = {
  NEW: '新发现',
  WATCHING: '观察中',
  SAVED: '已收藏',
  IGNORED: '已忽略',
  REJECTED: '已拒绝',
};

const evidenceLabels: Record<string, string> = {
  OFFICIAL_CLAIM: '官方声明',
  EXTERNAL_EVIDENCE: '外部证据',
  SYSTEM_INFERENCE: '系统推断',
  TEST_EVIDENCE: '实测证据',
};

const testLabels: Record<string, string> = {
  ELIGIBLE_FOR_L2: 'L1 可继续评估',
  APPROVAL_REQUIRED: 'L1 待批准',
  BLOCKED: 'L1 已阻止',
  INSUFFICIENT_EVIDENCE: 'L1 证据不足',
};

function latestTestLabel(test: ProjectItem['test']): string {
  if (!test) return '';
  if (test.test_level === 'L2') {
    if (test.status === 'FAILED') return 'L2 失败';
    if (test.status === 'RUNNING') return 'L2 进行中';
    return 'L2 实测完成';
  }
  return testLabels[test.security_decision ?? ''] ?? 'L1 核验中';
}

const reportFields = [
  ['what_it_is', '它是什么'],
  ['problem_solved', '解决什么问题'],
  ['maturity', '成熟度'],
  ['install_and_use', '安装与使用'],
  ['deployment_and_hardware', '部署与硬件'],
  ['pricing_and_license', '价格与许可'],
] as const;

function scoreLabel(project: ProjectItem) {
  return project.screening ? String(project.screening.personal_relevance_score) : '待初筛';
}

export function ProjectsWorkspace({
  result,
  initialProjectId,
}: {
  result: DataResult<ProjectListResponse>;
  initialProjectId?: string;
}) {
  const initialProject = result.data?.items.find((item) => item.id === initialProjectId) ?? null;
  const [activeFilter, setActiveFilter] = useState<(typeof filters)[number]['key']>('all');
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState<ProjectItem | null>(initialProject);
  const [detail, setDetail] = useState<ProjectDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(Boolean(initialProject && result.apiBaseUrl));
  const [detailError, setDetailError] = useState<string | null>(null);
  const [items, setItems] = useState(result.data?.items ?? []);
  const [saving, setSaving] = useState(false);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const detailRequestId = useRef(0);
  const initialProjectHandled = useRef(false);

  const visibleItems = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return items.filter((project) => {
      const matchesSearch = !needle
        || project.title.toLowerCase().includes(needle)
        || (project.description ?? '').toLowerCase().includes(needle);
      const matchesFilter = activeFilter === 'all'
        || (activeFilter === 'saved' && project.favorite)
        || (activeFilter === 'researched' && project.research)
        || (activeFilter === 'ignored' && project.status === 'IGNORED');
      return matchesSearch && matchesFilter;
    });
  }, [activeFilter, items, search]);

  async function openProject(project: ProjectItem) {
    const requestId = ++detailRequestId.current;
    setSelected(project);
    setDetail(null);
    setDetailError(null);
    setActionNotice(null);
    const url = new URL(window.location.href);
    url.searchParams.set('project', project.id);
    window.history.replaceState(window.history.state, '', url);
    if (!result.apiBaseUrl) return;
    setDetailLoading(true);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/projects/${project.id}`);
      if (!response.ok) throw new Error('项目详情暂时无法读取。');
      if (requestId === detailRequestId.current) {
        setDetail((await response.json()) as ProjectDetail);
      }
    } catch (error) {
      // 详情失败时保留列表摘要，同时给出可理解的反馈，不用假数据填补。
      if (requestId === detailRequestId.current) {
        setDetailError(error instanceof Error ? error.message : '项目详情暂时无法读取。');
      }
    } finally {
      if (requestId === detailRequestId.current) setDetailLoading(false);
    }
  }

  function closeProject() {
    detailRequestId.current += 1;
    setSelected(null);
    setDetail(null);
    setDetailError(null);
    setDetailLoading(false);
    setActionNotice(null);
    const url = new URL(window.location.href);
    url.searchParams.delete('project');
    window.history.replaceState(window.history.state, '', url);
  }

  useEffect(() => {
    if (initialProjectHandled.current || !initialProjectId) return;
    initialProjectHandled.current = true;
    const project = items.find((item) => item.id === initialProjectId);
    if (!project || !result.apiBaseUrl) return;
    const requestId = ++detailRequestId.current;
    void (async () => {
      try {
        const response = await fetch(`${result.apiBaseUrl}/api/v1/projects/${project.id}`);
        if (!response.ok) throw new Error('项目详情暂时无法读取。');
        if (requestId === detailRequestId.current) setDetail((await response.json()) as ProjectDetail);
      } catch (error) {
        if (requestId === detailRequestId.current) setDetailError(error instanceof Error ? error.message : '项目详情暂时无法读取。');
      } finally {
        if (requestId === detailRequestId.current) setDetailLoading(false);
      }
    })();
  }, [initialProjectId, items, result.apiBaseUrl]);

  async function saveProject() {
    if (!selected || !result.apiBaseUrl || selected.favorite) return;
    setSaving(true);
    setActionNotice(null);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/projects/${selected.id}/actions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'SAVE' }),
      });
      if (!response.ok) {
        setActionNotice('收藏没有保存，项目状态保持不变。');
        return;
      }
      const updated = (await response.json()) as ProjectItem;
      setItems((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      setSelected(updated);
      setDetail((current) => (current ? { ...current, ...updated } : current));
      setActionNotice('已收藏，可在“收藏”筛选中找到。');
    } catch {
      setActionNotice('暂时无法连接后端，项目状态保持不变。');
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <main className="workspace-page mx-auto max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <p className="mb-2 text-xs font-medium text-primary">PROJECTS</p>
            <h1 className="text-2xl font-semibold tracking-tight">项目</h1>
            <p className="mt-1 text-sm text-muted-foreground">只看判断真正需要的信息，详情按需展开。</p>
          </div>
          <label htmlFor="project-search" className="relative block w-full lg:w-72">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <span className="sr-only">搜索项目</span>
            <Input id="project-search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索项目" className="pl-9" />
          </label>
        </div>

        <div className="mb-3 flex items-center gap-1 overflow-x-auto" aria-label="项目筛选">
          {filters.map((filter) => (
            <button
              key={filter.key}
              type="button"
              onClick={() => setActiveFilter(filter.key)}
              className={`h-8 shrink-0 rounded-md px-3 text-xs transition-colors ${
                activeFilter === filter.key
                  ? 'bg-primary/12 text-primary'
                  : 'text-muted-foreground hover:bg-muted hover:text-foreground'
              }`}
            >
              {filter.label}
            </button>
          ))}
          <span className="ml-auto hidden text-xs text-muted-foreground sm:block">{visibleItems.length} 个项目</span>
        </div>

        {result.state === 'error' || result.state === 'unconfigured' ? (
          <WorkspaceEmptyState
            icon={CircleAlert}
            variant={result.state === 'unconfigured' ? 'warning' : 'error'}
            title={result.state === 'unconfigured' ? 'Projects 尚未配置后端' : 'Projects 暂时无法读取'}
            description={result.state === 'unconfigured'
              ? '当前缺少 API 地址，无法读取真实采集结果。'
              : '后端连接失败，项目状态未知；恢复连接后再查看。'}
          />
        ) : visibleItems.length === 0 ? (
          <WorkspaceEmptyState
            icon={Search}
            title={items.length ? '当前筛选下没有项目' : '还没有真实项目'}
            description={items.length
              ? '当前缺少符合条件的项目；清除搜索或切换筛选条件。'
              : '当前缺少发现结果；运行发现任务后，这里会显示真实项目。'}
          />
        ) : (
          <section className="overflow-hidden rounded-lg border border-border bg-card" aria-label="项目列表">
            <div className="hidden grid-cols-[minmax(0,1fr)_110px_100px_118px_44px] border-b border-border px-4 py-2.5 text-[11px] font-medium text-muted-foreground lg:grid">
              <span>项目</span><span>相关度</span><span>趋势</span><span>状态</span><span />
            </div>
            <div className="divide-y divide-border">
              {visibleItems.map((project) => (
                <button
                  key={project.id}
                  type="button"
                  onClick={() => openProject(project)}
                  className="interactive-row group grid w-full gap-3 px-4 py-4 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 lg:grid-cols-[minmax(0,1fr)_110px_100px_118px_44px] lg:items-center lg:gap-0"
                >
                  <div className="min-w-0 pr-6">
                    <div className="flex items-center gap-2">
                      <h2 className="truncate text-sm font-medium text-slate-100">{project.title}</h2>
                      {project.favorite ? <Bookmark className="size-3.5 fill-primary/30 text-primary" aria-label="已收藏" /> : null}
                    </div>
                    <p className="mt-1 truncate text-[13px] text-muted-foreground">{project.description || '暂无项目说明'}</p>
                  </div>
                  <div className="flex items-center justify-between lg:block">
                    <span className="text-xs text-muted-foreground lg:hidden">相关度</span>
                    <span className={`font-mono text-sm ${project.screening ? 'text-slate-100' : 'text-muted-foreground'}`}>{scoreLabel(project)}</span>
                  </div>
                  <div className="flex items-center justify-between lg:block">
                    <span className="text-xs text-muted-foreground lg:hidden">趋势</span>
                    <span className="font-mono text-sm text-primary">{project.trend_percent == null ? '—' : `${project.trend_percent > 0 ? '+' : ''}${project.trend_percent}%`}</span>
                  </div>
                  <Badge variant="outline" className="w-fit border-white/10 bg-white/5 text-slate-300">
                    {project.test
                      ? latestTestLabel(project.test)
                      : project.research ? '研究完成' : statusLabels[project.status] ?? project.status}
                  </Badge>
                  <ChevronRight className="hidden size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5 lg:block" aria-hidden="true" />
                </button>
              ))}
            </div>
          </section>
        )}
      </main>

      <Sheet open={selected !== null} onOpenChange={(open) => !open && closeProject()}>
        <SheetContent className="gap-0 data-[side=right]:w-full data-[side=right]:sm:max-w-xl">
          {selected ? (
            <>
              <SheetHeader className="border-b border-border px-5 py-5 pr-14">
                <div className="mb-2 flex items-center gap-2">
                  <Badge variant="outline" className="border-primary/20 bg-primary/8 text-primary">{scoreLabel(selected)}</Badge>
                  <span className="text-xs text-muted-foreground">{selected.source_names.join(' · ')}</span>
                </div>
                <SheetTitle>{selected.title}</SheetTitle>
                <SheetDescription>{selected.description || '暂无项目说明'}</SheetDescription>
              </SheetHeader>
              <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5">
                <section>
                  <h3 className="text-xs font-semibold text-muted-foreground">初筛结论</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-200">{selected.screening?.reason || '尚未运行 AI 初筛。'}</p>
                </section>
                <section className="grid grid-cols-3 gap-3 border-y border-border py-4">
                  <div><p className="text-[11px] text-muted-foreground">Stars</p><p className="mt-1 font-mono text-sm">{selected.stars ?? '—'}</p></div>
                  <div><p className="text-[11px] text-muted-foreground">趋势</p><p className="mt-1 font-mono text-sm">{selected.trend_percent == null ? '—' : `${selected.trend_percent}%`}</p></div>
                  <div><p className="text-[11px] text-muted-foreground">测试价值</p><p className="mt-1 font-mono text-sm">{selected.screening?.test_worthiness_score ?? '—'}</p></div>
                </section>
                <section>
                  <h3 className="text-xs font-semibold text-muted-foreground">研究摘要</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-200">{selected.research?.executive_summary || '研究报告尚未生成。'}</p>
                </section>
                {selected.test ? (
                  <section className="rounded-md border border-border px-4 py-3">
                    <h3 className="text-xs font-semibold text-muted-foreground">L1 静态核验</h3>
                    <p className="mt-2 text-sm text-slate-200">{latestTestLabel(selected.test)}</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      可信度 {selected.test.confidence} · {selected.test.test_level === 'L2' ? `测试分 ${selected.test.score ?? '—'}` : `安全分 ${selected.test.safety_score ?? '—'} · 未运行项目代码`}
                    </p>
                  </section>
                ) : null}
                {detailLoading ? (
                  <p className="text-xs text-muted-foreground">正在读取详细证据…</p>
                ) : detailError ? (
                  <p className="rounded-md border border-amber-400/20 bg-amber-400/[0.04] px-3 py-2 text-xs text-amber-100/90">{detailError} 列表摘要仍可查看。</p>
                ) : detail ? (
                  <>
                    {detail.research_report?.analysis ? (
                      <details className="group rounded-md border border-border bg-white/[0.02] px-4 py-3">
                        <summary className="cursor-pointer list-none text-xs font-semibold text-slate-200">
                          展开完整研究要点
                        </summary>
                        <div className="mt-4 space-y-4 border-t border-border pt-4">
                          {reportFields.map(([key, label]) => {
                            const value = detail.research_report?.analysis?.[key];
                            return typeof value === 'string' ? (
                              <div key={key}>
                                <h4 className="text-[11px] font-medium text-muted-foreground">{label}</h4>
                                <p className="mt-1 text-sm leading-6 text-slate-300">{value}</p>
                              </div>
                            ) : null;
                          })}
                        </div>
                      </details>
                    ) : null}
                    {detail.evidence.length ? (
                      <section>
                        <h3 className="text-xs font-semibold text-muted-foreground">证据边界</h3>
                        <div className="mt-3 space-y-3">
                          {detail.evidence.map((item, index) => (
                            <div key={`${item.evidence_type}-${index}`} className="rounded-md border border-border px-3 py-3">
                              <Badge variant="outline" className="mb-2 border-white/10 text-[10px] text-muted-foreground">
                                {evidenceLabels[item.evidence_type] ?? item.evidence_type}
                              </Badge>
                              <p className="text-sm leading-6 text-slate-300">{item.statement}</p>
                              {item.source_url ? (
                                <a href={item.source_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex text-[11px] text-primary hover:underline">
                                  {item.source_title || '查看来源'}
                                </a>
                              ) : null}
                            </div>
                          ))}
                        </div>
                      </section>
                    ) : null}
                  </>
                ) : null}
                <a href={selected.canonical_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-xs text-primary hover:underline">
                  打开官方仓库 <ArrowUpRight className="size-3.5" aria-hidden="true" />
                </a>
              </div>
              <SheetFooter className="border-t border-border p-4">
                {actionNotice ? <output aria-live="polite" className="mr-auto text-xs text-muted-foreground">{actionNotice}</output> : null}
                <Link href={`/test-lab?project=${encodeURIComponent(selected.id)}`} className="text-xs text-muted-foreground transition-colors hover:text-primary">
                  在 Test Lab 查看
                </Link>
                <Button onClick={saveProject} disabled={!result.apiBaseUrl || saving || selected.favorite}>
                  {selected.favorite ? <Check data-icon="inline-start" /> : <Bookmark data-icon="inline-start" />}
                  {selected.favorite ? '已收藏' : saving ? '保存中' : '收藏项目'}
                </Button>
              </SheetFooter>
            </>
          ) : null}
        </SheetContent>
      </Sheet>
    </>
  );
}
