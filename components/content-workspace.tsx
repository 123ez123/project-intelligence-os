'use client';

import {
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  FileText,
  ShieldCheck,
} from 'lucide-react';
import { useRef, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import type { ContentData, ContentDraftDetail, ContentDraftItem, DataResult } from '@/lib/api';

const channelLabels = { X: 'X', XIAOHONGSHU: '小红书' } as const;
const statusLabels: Record<string, string> = {
  QUEUED: '等待生成',
  RUNNING: '生成中',
  WAITING_APPROVAL: '等待预算批准',
  FAILED: '生成失败',
  DRAFT: '待审核',
  READY: '可发布',
  PUBLISHED: '已发布',
};

function qualityClass(status: string) {
  return status === 'PASSED'
    ? 'border-emerald-400/20 bg-emerald-400/8 text-emerald-300'
    : 'border-amber-400/20 bg-amber-400/8 text-amber-300';
}

function evidenceSummary(value: unknown) {
  if (!value || typeof value !== 'object') return '证据详情不可用';
  const item = value as Record<string, unknown>;
  const summary = item.statement ?? item.conclusion ?? item.title ?? item.claim;
  return typeof summary === 'string' ? summary : '已保存证据';
}

export function ContentWorkspace({ result }: { result: DataResult<ContentData> }) {
  const [data, setData] = useState(result.data);
  const [projectId, setProjectId] = useState(data?.available_projects[0]?.id ?? '');
  const [channel, setChannel] = useState<'X' | 'XIAOHONGSHU'>('XIAOHONGSHU');
  const [selected, setSelected] = useState<ContentDraftItem | null>(null);
  const [detail, setDetail] = useState<ContentDraftDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const detailRequest = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  async function queueDraft() {
    if (!result.apiBaseUrl || !projectId) return;
    setBusy(true);
    setNotice(null);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/projects/${projectId}/content-drafts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ channel }),
      });
      const payload = await response.json() as {
        created?: boolean;
        job?: {
          id: string;
          status: 'QUEUED' | 'RUNNING' | 'WAITING_APPROVAL' | 'FAILED';
          created_at: string;
        };
        detail?: string;
      };
      if (!response.ok || !payload.job) {
        setNotice(payload.detail || '生成条件不完整，任务没有提交。');
        return;
      }
      const project = data?.available_projects.find((item) => item.id === projectId);
      if (!data?.queue.some((item) => item.job_id === payload.job?.id)) {
        setData((current) => current ? {
          ...current,
          queue: [{
            job_id: payload.job!.id,
            project_id: projectId,
            project_title: project?.title ?? '项目',
            channel,
            status: payload.job!.status,
            error_code: null,
            error_message: null,
            estimated_cost_cny: '0',
            actual_cost_cny: null,
            evidence_saved: false,
            created_at: payload.job!.created_at,
          }, ...current.queue],
        } : current);
      }
      setNotice(payload.created ? '草稿已进入证据约束生成队列。' : '相同输入已有任务，没有重复付费。');
    } catch {
      setNotice('无法连接后端，任务没有提交。');
    } finally {
      setBusy(false);
    }
  }

  async function openDraft(item: ContentDraftItem) {
    detailRequest.current?.abort();
    const controller = new AbortController();
    detailRequest.current = controller;
    setSelected(item);
    setDetail(null);
    setDetailError(null);
    setDetailLoading(true);
    if (!result.apiBaseUrl) {
      setDetailLoading(false);
      setDetailError('后端尚未连接。');
      return;
    }
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/content/drafts/${item.id}`, {
        signal: controller.signal,
      });
      if (!response.ok) throw new Error('草稿详情暂时无法读取。');
      const payload = await response.json() as ContentDraftDetail;
      if (!controller.signal.aborted) setDetail(payload);
    } catch (error) {
      if (!controller.signal.aborted) {
        setDetailError(error instanceof Error ? error.message : '草稿详情暂时无法读取。');
      }
    } finally {
      if (!controller.signal.aborted) setDetailLoading(false);
    }
  }

  async function markReady() {
    if (!result.apiBaseUrl || !selected) return;
    setBusy(true);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/content/drafts/${selected.id}/ready`, {
        method: 'PATCH',
      });
      if (!response.ok) throw new Error();
      const updated = await response.json() as ContentDraftItem;
      setData((current) => current ? {
        ...current,
        drafts: current.drafts.map((item) => item.id === updated.id ? updated : item),
      } : current);
      setSelected(updated);
      setDetail((current) => current ? { ...current, ...updated } : current);
      setNotice('草稿已标记为 Ready；系统仍不会自动发布。');
    } catch {
      setNotice('质量门未通过或后端不可用，状态没有改变。');
    } finally {
      setBusy(false);
    }
  }

  if (result.state === 'unconfigured' || result.state === 'error') {
    return (
      <main className="mx-auto max-w-[1180px] px-4 py-8 sm:px-6 lg:px-8">
        <p className="mb-2 text-xs font-medium text-primary">CONTENT · 只进审核箱</p>
        <h1 className="text-2xl font-semibold tracking-tight">先处理待审核草稿</h1>
        <section className="mt-6 rounded-lg border border-amber-400/20 bg-amber-400/[0.04] px-5 py-9 text-center">
          <CircleAlert className="mx-auto mb-3 size-5 text-amber-300" aria-hidden="true" />
          <h2 className="text-sm font-medium">Content 后端暂未连接</h2>
          <p className="mt-1 text-xs text-muted-foreground">连接后才会显示真实草稿、质量门和证据。</p>
        </section>
      </main>
    );
  }

  return (
    <>
      <main className="mx-auto flex max-w-[1180px] flex-col px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <div className="order-0 mb-6">
          <p className="mb-2 text-xs font-medium text-primary">CONTENT · 只进审核箱</p>
          <h1 className="text-2xl font-semibold tracking-tight">先处理待审核草稿</h1>
          <p className="mt-1 text-sm text-muted-foreground">生成、事实检查、一次返修；最终决定留给你。</p>
        </div>

        <details className={`${data?.drafts.length ? 'order-2 mt-6' : 'order-1 mb-6'} rounded-lg border border-border bg-card`} open={data?.drafts.length ? undefined : true}>
          <summary className="cursor-pointer px-4 py-3 text-sm font-medium sm:px-5">{data?.drafts.length ? '生成新草稿' : '生成第一份审核草稿'}</summary>
          <div className="grid gap-3 border-t border-border p-4 sm:p-5 lg:grid-cols-[minmax(0,1fr)_160px_180px] lg:items-end">
            <label>
              <span className="mb-2 block text-xs text-muted-foreground">已完成研究与测试的项目</span>
              <select value={projectId} onChange={(event) => setProjectId(event.target.value)} className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm">
                {data?.available_projects.length ? data.available_projects.map((item) => (
                  <option key={item.id} value={item.id}>{item.title} · 测试层级 {item.test_level} · 可信度 {item.test_confidence}</option>
                )) : <option value="">暂无符合条件的项目</option>}
              </select>
            </label>
            <label>
              <span className="mb-2 block text-xs text-muted-foreground">渠道</span>
              <select value={channel} onChange={(event) => setChannel(event.target.value as 'X' | 'XIAOHONGSHU')} className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm">
                <option value="XIAOHONGSHU">小红书</option>
                <option value="X">X</option>
              </select>
            </label>
            <Button onClick={queueDraft} disabled={busy || !projectId || !result.apiBaseUrl}>
              <FileText data-icon="inline-start" />{busy ? '提交中' : '生成审核草稿'}
            </Button>
            {notice ? <output className="lg:col-span-3 text-xs text-muted-foreground">{notice}</output> : null}
          </div>
        </details>

        {data?.queue.length ? (
          <section className="order-3 mt-6">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold">最近任务</h2>
              <span className="font-mono text-xs text-muted-foreground">{data.queue.length}</span>
            </div>
            <div className="divide-y divide-border overflow-hidden rounded-lg border border-border bg-card">
              {data.queue.map((item) => (
                <div key={item.job_id} className="flex items-center gap-3 px-4 py-3.5">
                  {item.status === 'FAILED' ? <CircleAlert className="size-4 text-amber-300" aria-hidden="true" /> : <Clock3 className="size-4 text-primary" aria-hidden="true" />}
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{item.project_title}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">{channelLabels[item.channel]} · {statusLabels[item.status] ?? item.status}</p>
                    {item.status === 'FAILED' ? (
                      <p className="mt-1 text-xs text-amber-200/80">
                        {item.error_message || '生成未完成'} · {item.evidence_saved ? '证据已保存' : '未生成草稿'} · 费用 {item.actual_cost_cny ?? item.estimated_cost_cny} 元
                      </p>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          </section>
        ) : null}

        <section className={data?.drafts.length ? 'order-1' : 'order-2'}>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Review Inbox</h2>
            <span className="text-xs text-muted-foreground">不会自动发布</span>
          </div>
          {data?.drafts.length ? (
            <div className="divide-y divide-border overflow-hidden rounded-lg border border-border bg-card">
              {data.drafts.map((draft) => (
                <button key={draft.id} type="button" onClick={() => openDraft(draft)} className="flex w-full items-center gap-3 px-4 py-3.5 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40">
                  {draft.quality_status === 'PASSED' ? <ShieldCheck className="size-4 shrink-0 text-emerald-300" aria-hidden="true" /> : <CircleAlert className="size-4 shrink-0 text-amber-300" aria-hidden="true" />}
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{draft.title}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">{draft.project_title} · {channelLabels[draft.channel]} · {statusLabels[draft.status]}</p>
                  </div>
                  <Badge variant="outline" className={qualityClass(draft.quality_status)}>{draft.quality_status === 'PASSED' ? '质量门通过' : '需要修改'}</Badge>
                  <ChevronRight className="size-4 text-muted-foreground" aria-hidden="true" />
                </button>
              ))}
            </div>
          ) : (
            <div className="rounded-lg border border-border bg-card px-5 py-8 text-center">
              <p className="text-sm font-medium">还没有真实草稿</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {!data?.persona_initialized
                  ? '先到 Persona 完成初始化，再回来生成。'
                  : data.available_projects.length === 0
                    ? '先为项目完成 Research 和 Test。'
                    : '上方已准备好可生成的项目。'}
              </p>
            </div>
          )}
        </section>
      </main>

      <Sheet open={selected !== null} onOpenChange={(open) => !open && setSelected(null)}>
        <SheetContent className="flex w-full flex-col sm:max-w-2xl">
          <SheetHeader>
            <SheetTitle>{selected?.title ?? '草稿详情'}</SheetTitle>
            <SheetDescription>{selected ? `${channelLabels[selected.channel]} · 测试层级 ${selected.test_level} · 可信度 ${selected.test_confidence} · Persona v${selected.persona_version}` : ''}</SheetDescription>
          </SheetHeader>
          <div className="flex-1 overflow-y-auto px-4 pb-5">
            {detail ? (
              <div className="space-y-5">
                <div className="flex items-center gap-2">
                  <Badge variant="outline" className={qualityClass(detail.quality_status)}>{detail.quality_status === 'PASSED' ? '质量门通过' : '质量门未通过'}</Badge>
                  <span className="text-xs text-muted-foreground">自动返修 {detail.revision_count}/1</span>
                </div>
                <article className="whitespace-pre-wrap text-sm leading-7">{detail.body}</article>
                <details className="border-t border-border pt-4">
                  <summary className="cursor-pointer text-sm font-medium">质量检查</summary>
                  <div className="mt-3 space-y-2 text-xs text-muted-foreground">
                    {detail.quality_report.issues?.length ? detail.quality_report.issues.map((issue, index) => (
                      <p key={`${issue.issue_type}-${index}`}>{issue.detail || '发现一项需要修改的问题'}</p>
                    )) : <p>没有发现需要处理的问题。</p>}
                  </div>
                </details>
                <details className="border-t border-border pt-4">
                  <summary className="cursor-pointer text-sm font-medium">证据快照 · {Object.keys(detail.evidence_snapshot).length}</summary>
                  <div className="mt-3 space-y-2 text-xs text-muted-foreground">
                    {Object.entries(detail.evidence_snapshot).map(([key, value]) => <p key={key}><span className="font-mono text-foreground">{key}</span> · {evidenceSummary(value)}</p>)}
                  </div>
                </details>
                <details className="border-t border-border pt-4">
                  <summary className="cursor-pointer text-xs text-muted-foreground">技术详情</summary>
                  <pre className="mt-3 overflow-x-auto whitespace-pre-wrap text-xs leading-5 text-muted-foreground">{JSON.stringify({ quality: detail.quality_report, evidence: detail.evidence_snapshot }, null, 2)}</pre>
                </details>
              </div>
            ) : detailError ? (
              <div className="space-y-3">
                <p className="text-sm text-amber-200">{detailError}</p>
                {selected ? <Button variant="outline" onClick={() => openDraft(selected)}>重新读取</Button> : null}
              </div>
            ) : <p className="text-sm text-muted-foreground">{detailLoading ? '正在读取草稿证据…' : '请选择草稿。'}</p>}
          </div>
          {selected?.quality_status === 'PASSED' && selected.status === 'DRAFT' ? (
            <div className="border-t border-border p-4">
              <Button className="w-full" onClick={markReady} disabled={busy}><CheckCircle2 data-icon="inline-start" />{busy ? '处理中' : '标记为 Ready'}</Button>
            </div>
          ) : null}
        </SheetContent>
      </Sheet>
    </>
  );
}
