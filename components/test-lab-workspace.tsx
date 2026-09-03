'use client';

import {
  ArrowUpRight,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  FileSearch,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { WorkspaceEmptyState } from '@/components/workspace-empty-state';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import type { DataResult, TestLabData, TestRunDetail, TestRunItem } from '@/lib/api';

const decisionLabels: Record<string, string> = {
  ELIGIBLE_FOR_L2: '可进入沙箱评估',
  APPROVAL_REQUIRED: '需要人工批准',
  BLOCKED: '已阻止',
  INSUFFICIENT_EVIDENCE: '证据不足',
};

const statusLabels: Record<string, string> = {
  QUEUED: '等待核验',
  RUNNING: '核验中',
  WAITING_APPROVAL: '待批准',
  SUCCEEDED: '已完成',
  FAILED: '失败',
  CANCELLED: '已取消',
};

function decisionClass(decision: string | null) {
  if (decision === 'ELIGIBLE_FOR_L2') return 'border-emerald-400/20 bg-emerald-400/8 text-emerald-300';
  if (decision === 'APPROVAL_REQUIRED') return 'border-violet-400/20 bg-violet-400/8 text-violet-300';
  if (decision === 'BLOCKED') return 'border-red-400/20 bg-red-400/8 text-red-300';
  return 'border-amber-400/20 bg-amber-400/8 text-amber-300';
}

function runConclusionLabel(run: TestRunItem): string {
  if (run.test_level === 'L2') {
    if (run.status === 'FAILED') return 'L2 失败';
    if (run.status === 'RUNNING') return 'L2 运行中';
    if (run.official_test_result === 'FAILED') return 'L2 已执行 · 官方测试失败';
    if (run.official_test_result === 'PASSED') return 'L2 已执行 · 官方测试通过';
    return 'L2 实测完成';
  }
  return decisionLabels[run.security_decision ?? ''] ?? '待判断';
}

function reportObject(detail: TestRunDetail | null, key: string): Record<string, unknown> {
  const value = detail?.static_report?.[key];
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function reportScalar(value: unknown): string {
  return typeof value === 'string' || typeof value === 'number' ? String(value) : '—';
}

function groupFindings(findings: TestRunDetail['findings']) {
  const groups = new Map<string, TestRunDetail['findings']>();
  for (const finding of findings) {
    groups.set(finding.code, [...(groups.get(finding.code) ?? []), finding]);
  }
  return [...groups.values()];
}

export function TestLabWorkspace({ result, initialProjectId }: { result: DataResult<TestLabData>; initialProjectId?: string }) {
  const data = result.data;
  const initialProject = data?.available_projects.find((item) => item.id === initialProjectId);
  const [selectedProjectId, setSelectedProjectId] = useState(initialProject?.id ?? data?.available_projects[0]?.id ?? '');
  const [queue, setQueue] = useState(data?.queue ?? []);
  const [selectedRun, setSelectedRun] = useState<TestRunItem | null>(null);
  const [detail, setDetail] = useState<TestRunDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submittingL2, setSubmittingL2] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [l2Notice, setL2Notice] = useState<string | null>(null);

  async function submitL1() {
    if (!selectedProjectId || !result.apiBaseUrl) return;
    setSubmitting(true);
    setNotice(null);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/projects/${selectedProjectId}/l1-verification`, {
        method: 'POST',
      });
      if (!response.ok) {
        setNotice('提交失败，请检查后端状态。');
        return;
      }
      const payload = await response.json() as {
        created: boolean;
        job: { id: string; status: string; created_at: string; error_message: string | null };
      };
      const project = data?.available_projects.find((item) => item.id === selectedProjectId);
      if (!queue.some((item) => item.job_id === payload.job.id)) {
        setQueue((current) => [{
          job_id: payload.job.id,
          project_id: selectedProjectId,
          project_title: project?.title ?? '项目',
          test_level: 'L1',
          status: payload.job.status,
          created_at: payload.job.created_at,
          error_message: payload.job.error_message,
        }, ...current]);
      }
      setNotice(payload.created ? '已进入 L1 静态核验队列，不会运行项目代码。' : '该版本已存在核验任务，没有重复创建。');
    } catch {
      setNotice('无法连接后端，任务没有提交。');
    } finally {
      setSubmitting(false);
    }
  }

  async function openRun(run: TestRunItem) {
    setSelectedRun(run);
    setDetail(null);
    setDetailError(false);
    setL2Notice(null);
    if (!result.apiBaseUrl) return;
    setDetailLoading(true);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/test-lab/${run.id}`);
      if (response.ok) setDetail(await response.json() as TestRunDetail);
      else setDetailError(true);
    } catch {
      setDetailError(true);
    } finally {
      setDetailLoading(false);
    }
  }

  async function submitL2(run: TestRunItem) {
    if (!result.apiBaseUrl || run.test_level !== 'L1') return;
    setSubmittingL2(true);
    setL2Notice(null);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/test-lab/${run.id}/l2-verification`, {
        method: 'POST',
      });
      const payload = await response.json() as {
        created?: boolean;
        job?: { id: string; status: string; created_at: string; error_message: string | null };
        detail?: { message?: string } | string;
      };
      if (!response.ok || !payload.job) {
        const message = typeof payload.detail === 'object' ? payload.detail.message : payload.detail;
        setL2Notice(message || 'L2 安全闸门未通过，任务没有执行。');
        return;
      }
      if (!queue.some((item) => item.job_id === payload.job?.id)) {
        setQueue((current) => [{
          job_id: payload.job!.id,
          project_id: run.project_id,
          project_title: run.project_title,
          test_level: 'L2',
          status: payload.job!.status,
          created_at: payload.job!.created_at,
          error_message: payload.job!.error_message,
        }, ...current]);
      }
      setNotice(payload.created ? '已进入 L2 沙箱队列。' : '该 commit 已有 L2 任务，没有重复创建。');
      setSelectedRun(null);
    } catch {
      setL2Notice('无法连接后端，L2 任务没有提交。');
    } finally {
      setSubmittingL2(false);
    }
  }

  const coverage = reportObject(detail, 'coverage');
  const repository = reportObject(detail, 'repository');
  const runtime = detail?.runtime_report ?? {};
  const sandbox = runtime.sandbox && typeof runtime.sandbox === 'object'
    ? runtime.sandbox as Record<string, unknown>
    : {};
  const findingGroups = groupFindings(detail?.findings ?? []);

  if (result.state === 'unconfigured' || result.state === 'error') {
    return (
      <main className="workspace-page mx-auto max-w-[1320px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <div className="mb-6">
          <p className="mb-2 text-xs font-medium text-primary">TEST LAB · 安全优先</p>
          <h1 className="text-2xl font-semibold tracking-tight">先判断能不能测</h1>
          <p className="mt-1 text-sm text-muted-foreground">默认只做 L1；只有通过三道闸门的小项目才能进入 L2 沙箱。</p>
        </div>
        <WorkspaceEmptyState
          icon={CircleAlert}
          variant={result.state === 'unconfigured' ? 'warning' : 'error'}
          title={result.state === 'unconfigured' ? 'Test Lab 尚未配置后端' : 'Test Lab 暂时无法读取'}
          description={result.state === 'unconfigured'
            ? '当前缺少 API 地址，无法读取真实核验任务。'
            : '后端连接失败，已有任务状态未知；恢复连接后再查看。'}
        />
      </main>
    );
  }

  return (
    <>
      <main className="workspace-page mx-auto max-w-[1320px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <div className="mb-6">
          <p className="mb-2 text-xs font-medium text-primary">TEST LAB · 安全优先</p>
          <h1 className="text-2xl font-semibold tracking-tight">先判断能不能测</h1>
          <p className="mt-1 text-sm text-muted-foreground">默认只做 L1；只有通过三道闸门的小项目才能进入 L2 沙箱。</p>
        </div>

        <section className="mb-6 rounded-lg border border-border bg-card p-4 sm:p-5" aria-label="创建静态核验">
          <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
            <label className="min-w-0 flex-1">
              <span className="mb-2 block text-xs font-medium text-muted-foreground">选择项目</span>
              <select
                value={selectedProjectId}
                onChange={(event) => setSelectedProjectId(event.target.value)}
                className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm outline-none focus:border-primary/60 focus:ring-2 focus:ring-primary/20"
              >
                {data?.available_projects.length ? data.available_projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.title}{project.priority_score == null ? '' : ` · 优先度 ${project.priority_score}`}
                  </option>
                )) : <option value="">暂无可核验项目</option>}
              </select>
            </label>
            <Button onClick={submitL1} disabled={!result.apiBaseUrl || !selectedProjectId || submitting} className="lg:w-44">
              <FileSearch data-icon="inline-start" />
              {submitting ? '提交中' : '开始 L1 核验'}
            </Button>
          </div>
          {notice ? <output className="mt-3 block text-xs text-muted-foreground">{notice}</output> : null}
        </section>

        <div className="space-y-6">
            {queue.length ? (
              <section>
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-sm font-semibold">等待处理</h2>
                  <span className="font-mono text-xs text-muted-foreground">{queue.length}</span>
                </div>
                <div className="divide-y divide-border overflow-hidden rounded-lg border border-border bg-card">
                  {queue.map((item) => (
                    <div key={item.job_id} className="flex items-center gap-3 px-4 py-3.5">
                      <Clock3 className="size-4 shrink-0 text-primary" aria-hidden="true" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">{item.project_title}</p>
                        <p className="mt-0.5 text-xs text-muted-foreground">
                          {statusLabels[item.status] ?? item.status} · {item.test_level} · {item.test_level === 'L1' ? '静态核验' : '最小权限沙箱'}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            ) : null}

            <section>
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-semibold">最近核验</h2>
                <span className="text-xs text-muted-foreground">可信度与测试层级分开记录</span>
              </div>
              {data?.runs.length ? (
                <div className="overflow-hidden rounded-lg border border-border bg-card">
                  <div className="hidden grid-cols-[minmax(0,1fr)_180px_92px_90px_36px] border-b border-border px-4 py-2.5 text-[11px] text-muted-foreground md:grid">
                    <span>项目</span><span>安全结论</span><span>可信度</span><span>安全分</span><span />
                  </div>
                  <div className="divide-y divide-border">
                    {data.runs.map((run) => (
                      <button
                        key={run.id}
                        type="button"
                        onClick={() => openRun(run)}
                        className="interactive-row group grid w-full gap-3 px-4 py-4 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 md:grid-cols-[minmax(0,1fr)_180px_92px_90px_36px] md:items-center md:gap-0"
                      >
                        <div className="min-w-0 pr-4">
                          <p className="truncate text-sm font-medium">{run.project_title}</p>
                          <p className="mt-1 text-xs text-muted-foreground">
                            {run.test_level === 'L1' ? 'L1 静态核验 · 未运行' : `L2 沙箱 · ${run.score ?? '—'} 分`}
                          </p>
                        </div>
                        <Badge variant="outline" className={`w-fit ${decisionClass(run.security_decision)}`}>
                          {runConclusionLabel(run)}
                        </Badge>
                        <span className="font-mono text-sm text-slate-200">{run.confidence} 级</span>
                        <span className="font-mono text-sm text-slate-200">{run.safety_score ?? '—'}</span>
                        <ChevronRight className="hidden size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5 md:block" aria-hidden="true" />
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <WorkspaceEmptyState
                  icon={ShieldCheck}
                  title="还没有核验记录"
                  description={data?.available_projects.length
                    ? '当前缺少 L1 静态核验；从上方选择项目开始。'
                    : '当前缺少可核验项目；先从 Projects 选择一个真实项目。'}
                  action={!data?.available_projects.length ? { href: '/projects', label: '查看 Projects' } : undefined}
                />
              )}
            </section>
          </div>
      </main>

      <Sheet open={selectedRun !== null} onOpenChange={(open) => !open && setSelectedRun(null)}>
        <SheetContent className="gap-0 data-[side=right]:w-full data-[side=right]:sm:max-w-xl">
          {selectedRun ? (
            <>
              <SheetHeader className="border-b border-border px-5 py-5 pr-14">
                <div className="mb-2 flex items-center gap-2">
                  <Badge variant="outline" className={decisionClass(selectedRun.security_decision)}>
                    {runConclusionLabel(selectedRun)}
                  </Badge>
                  <span className="text-xs text-muted-foreground">{selectedRun.test_level} · {selectedRun.confidence} 级证据</span>
                </div>
                <SheetTitle>{selectedRun.project_title}</SheetTitle>
                <SheetDescription>{selectedRun.conclusion ?? '报告尚未完成。'}</SheetDescription>
              </SheetHeader>
              <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5">
                {detailLoading ? <p className="text-xs text-muted-foreground">正在读取报告…</p> : null}
                {detailError ? (
                  <p className="rounded-md border border-amber-400/20 bg-amber-400/[0.04] px-3 py-2 text-xs text-amber-200">
                    报告详情暂时无法读取，列表结论仍保留。
                  </p>
                ) : null}
                <section className="rounded-md border border-primary/15 bg-primary/[0.035] px-4 py-3">
                  <div className="flex items-start gap-3">
                    <ShieldAlert className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
                    <div>
                      <h3 className="text-xs font-semibold">UNTRUSTED CODE</h3>
                      <p className="mt-1 text-xs leading-5 text-muted-foreground">
                        {selectedRun.test_level === 'L1'
                          ? '本报告只读取仓库结构和有限文本；没有 clone、安装、构建、测试或 Demo 运行。'
                          : '代码只在无网络、只读、非 root、限资源的临时容器中运行；宿主凭据和目录不进入容器。'}
                      </p>
                    </div>
                  </div>
                </section>
                <section className="grid grid-cols-3 gap-3 border-y border-border py-4">
                  {selectedRun.test_level === 'L1' ? (
                    <>
                      <div><p className="text-[11px] text-muted-foreground">安全分</p><p className="mt-1 font-mono text-sm">{selectedRun.safety_score ?? '—'}</p></div>
                      <div><p className="text-[11px] text-muted-foreground">文件总数</p><p className="mt-1 font-mono text-sm">{reportScalar(repository.total_entries)}</p></div>
                      <div><p className="text-[11px] text-muted-foreground">已读文本</p><p className="mt-1 font-mono text-sm">{reportScalar(repository.inspected_files)}</p></div>
                    </>
                  ) : (
                    <>
                      <div><p className="text-[11px] text-muted-foreground">官方测试</p><p className="mt-1 font-mono text-sm">{reportScalar(runtime.official_test_result)}</p></div>
                      <div><p className="text-[11px] text-muted-foreground">耗时</p><p className="mt-1 font-mono text-sm">{reportScalar(sandbox.duration_seconds)}s</p></div>
                      <div><p className="text-[11px] text-muted-foreground">得分</p><p className="mt-1 font-mono text-sm">{selectedRun.score ?? '—'}</p></div>
                    </>
                  )}
                </section>
                {selectedRun.test_level === 'L1' && findingGroups.length ? (
                  <section>
                    <h3 className="text-xs font-semibold text-muted-foreground">安全发现</h3>
                    <div className="mt-3 space-y-3">
                      {findingGroups.map((group) => {
                        const finding = group[0];
                        return (
                        <div key={finding.code} className="rounded-md border border-border px-3 py-3">
                          <div className="flex items-center justify-between gap-3">
                            <p className="text-sm font-medium">{finding.title}</p>
                            <Badge variant="outline" className="border-white/10 text-[10px] text-muted-foreground">{finding.severity} · {group.length}</Badge>
                          </div>
                          <p className="mt-1.5 text-xs leading-5 text-muted-foreground">{finding.detail}</p>
                          <a href={finding.source_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-[11px] text-primary hover:underline">
                            {finding.source_path}{finding.line_number ? `:${finding.line_number}` : ''} <ArrowUpRight className="size-3" aria-hidden="true" />
                          </a>
                          {group.length > 1 ? (
                            <details className="mt-2 border-t border-border pt-2">
                              <summary className="cursor-pointer text-[11px] text-muted-foreground">展开其余 {group.length - 1} 条证据</summary>
                              <div className="mt-2 space-y-1.5">
                                {group.slice(1).map((item) => (
                                  <a key={`${item.source_path}-${item.line_number}`} href={item.source_url} target="_blank" rel="noreferrer" className="block truncate text-[11px] text-muted-foreground hover:text-primary">
                                    {item.source_path}{item.line_number ? `:${item.line_number}` : ''}
                                  </a>
                                ))}
                              </div>
                            </details>
                          ) : null}
                        </div>
                        );
                      })}
                    </div>
                  </section>
                ) : selectedRun.test_level === 'L1' && detail ? (
                  <section className="flex items-start gap-3 rounded-md border border-emerald-400/15 px-4 py-3">
                    <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-300" aria-hidden="true" />
                    <p className="text-xs leading-5 text-muted-foreground">当前策略未命中禁止项；这只代表可进入下一道评估，不代表代码安全。</p>
                  </section>
                ) : null}
                {detail && selectedRun.test_level === 'L1' ? (
                  <details className="rounded-md border border-border px-4 py-3">
                    <summary className="cursor-pointer text-xs font-semibold">查看覆盖范围与文件证据</summary>
                    <div className="mt-4 space-y-4 border-t border-border pt-4">
                      <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                        {Object.entries(coverage).map(([key, value]) => (
                          <div key={key} className="flex items-center justify-between gap-2">
                            <span className="truncate text-muted-foreground">{key}</span>
                            <span>{value ? '有' : '未发现'}</span>
                          </div>
                        ))}
                      </div>
                      <div className="space-y-2">
                        {detail.artifacts.slice(0, 30).map((artifact) => (
                          <a key={artifact.path} href={artifact.source_url} target="_blank" rel="noreferrer" className="flex items-center justify-between gap-3 text-xs text-muted-foreground hover:text-primary">
                            <span className="truncate">{artifact.path}</span>
                            <span className="shrink-0">{artifact.inspected ? '已读' : '仅路径'}</span>
                          </a>
                        ))}
                      </div>
                    </div>
                  </details>
                ) : null}
                {detail && selectedRun.test_level === 'L2' ? (
                  <>
                    <details className="rounded-md border border-border px-4 py-3">
                      <summary className="cursor-pointer text-xs font-semibold">查看运行日志</summary>
                      <div className="mt-3 space-y-3 border-t border-border pt-3">
                        {detail.evidence.filter((item) => item.evidence_type === 'LOG').map((item) => (
                          <div key={item.evidence_key}>
                            <p className="text-[11px] text-muted-foreground">{item.title}</p>
                            <pre className="mt-1 max-h-56 overflow-auto whitespace-pre-wrap rounded bg-black/20 p-3 font-mono text-[11px] leading-5 text-slate-300">{item.content_text || '无输出'}</pre>
                          </div>
                        ))}
                      </div>
                    </details>
                    <details className="rounded-md border border-border px-4 py-3">
                      <summary className="cursor-pointer text-xs font-semibold">查看 Claim 核对</summary>
                      <div className="mt-3 space-y-3 border-t border-border pt-3">
                        {detail.claim_verifications.length ? detail.claim_verifications.map((claim) => (
                          <div key={claim.claim}>
                            <div className="flex items-center justify-between gap-3">
                              <p className="text-xs text-slate-200">{claim.claim}</p>
                              <Badge variant="outline" className="shrink-0 border-white/10 text-[10px]">{claim.status}</Badge>
                            </div>
                            <p className="mt-1 text-[11px] leading-5 text-muted-foreground">{claim.result}</p>
                          </div>
                        )) : <p className="text-xs text-muted-foreground">没有可核对的官方 Claim。</p>}
                      </div>
                    </details>
                  </>
                ) : null}
              </div>
              {selectedRun.test_level === 'L1' && selectedRun.security_decision === 'ELIGIBLE_FOR_L2' ? (
                <div className="border-t border-border px-5 py-4">
                  {l2Notice ? <p className="mb-3 text-xs leading-5 text-amber-200">{l2Notice}</p> : null}
                  <Button className="w-full" disabled={submittingL2 || !detail} onClick={() => submitL2(selectedRun)}>
                    {submittingL2 ? '检查安全闸门中' : '进入 L2 沙箱'}
                  </Button>
                </div>
              ) : null}
            </>
          ) : null}
        </SheetContent>
      </Sheet>
    </>
  );
}
