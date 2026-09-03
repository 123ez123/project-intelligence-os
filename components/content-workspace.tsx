'use client';

import {
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  FileText,
  ImageIcon,
  LoaderCircle,
  Pencil,
  ShieldCheck,
} from 'lucide-react';
import Image from 'next/image';
import { useRef, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { WorkspaceEmptyState } from '@/components/workspace-empty-state';
import { Input } from '@/components/ui/input';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { Textarea } from '@/components/ui/textarea';
import type {
  ContentData,
  ContentDraftDetail,
  ContentDraftItem,
  DataResult,
  GeneratedAsset,
} from '@/lib/api';

const channelLabels = { X: 'X', XIAOHONGSHU: '小红书' } as const;
const statusLabels: Record<string, string> = {
  QUEUED: '等待生成',
  RUNNING: '生成中',
  WAITING_APPROVAL: '等待预算批准',
  FAILED: '生成失败',
  DRAFT: '待审核',
  READY: '已审核 · 未发布',
  PUBLISHED: '已发布',
};

const assetStatusLabels: Record<GeneratedAsset['status'], string> = {
  REQUESTED: '待评估',
  WAITING_APPROVAL: '待批准',
  QUEUED: '已排队',
  SUBMITTING: '提交中',
  SUBMIT_UNKNOWN: '提交状态待核对',
  RUNNING: '生成中',
  CANCEL_REQUESTED: '取消核对中',
  SUCCEEDED: '已完成',
  FAILED: '生成失败',
  CANCELLED: '已取消',
};

const assetTypeLabels: Record<GeneratedAsset['asset_type'], string> = {
  SOCIAL_COVER: '社媒封面氛围图',
  PROJECT_HEADER: '项目内容头图',
};

function assetStatusClass(status: GeneratedAsset['status']) {
  if (status === 'SUCCEEDED') return 'border-emerald-400/20 bg-emerald-400/8 text-emerald-300';
  if (status === 'FAILED') return 'border-red-400/20 bg-red-400/8 text-red-300';
  if (status === 'SUBMIT_UNKNOWN') return 'border-amber-400/20 bg-amber-400/8 text-amber-300';
  if (status === 'CANCEL_REQUESTED') return 'border-amber-400/20 bg-amber-400/8 text-amber-300';
  if (status === 'WAITING_APPROVAL') return 'border-violet-400/20 bg-violet-400/8 text-violet-300';
  if (status === 'CANCELLED') return 'border-border bg-muted/40 text-muted-foreground';
  return 'border-primary/20 bg-primary/8 text-primary';
}

function assetErrorMessage(detail: string | undefined, fallback: string) {
  if (!detail) return fallback;
  const normalized = detail.toLowerCase();
  if (normalized.includes('not configured') || normalized.includes('configuration')) {
    return 'RunningHub 尚未配置，任务没有提交。';
  }
  if (normalized.includes('version')) return '草稿已有新版本，请重新打开后再申请图片。';
  if (normalized.includes('candidate') || normalized.includes('maximum') || normalized.includes('limit')) {
    return '当前内容版本已达 2 个 AI 图片候选上限。';
  }
  return detail;
}

function qualityClass(status: string) {
  return status === 'PASSED'
    ? 'border-emerald-400/20 bg-emerald-400/8 text-emerald-300'
    : 'border-amber-400/20 bg-amber-400/8 text-amber-300';
}

function qualityIsCurrent(draft: ContentDraftItem) {
  return draft.quality_status === 'PASSED'
    && draft.current_version_number === draft.quality_checked_version_number;
}

function evidenceSummary(value: unknown) {
  if (!value || typeof value !== 'object') return '证据详情不可用';
  const item = value as Record<string, unknown>;
  const summary = item.statement ?? item.conclusion ?? item.title ?? item.claim;
  return typeof summary === 'string' ? summary : '已保存证据';
}

function versionKindLabel(kind: ContentDraftDetail['versions'][number]['kind']) {
  return {
    AI_ORIGINAL: 'AI 原稿',
    AI_REVISED: 'AI 返修',
    USER_EDIT: '用户修改',
  }[kind];
}

function textPair(value: unknown): { before: string; after: string } | null {
  if (!value || typeof value !== 'object') return null;
  const pair = value as Record<string, unknown>;
  return typeof pair.before === 'string' && typeof pair.after === 'string'
    ? { before: pair.before, after: pair.after }
    : null;
}

function shortText(value: string, limit = 180) {
  const compact = value.replace(/\s+/g, ' ').trim();
  return compact.length > limit ? `${compact.slice(0, limit)}…` : compact;
}

function learningSummary(value: Record<string, unknown>) {
  if (typeof value.summary === 'string' && value.summary.trim()) return value.summary;
  const counts = value.counts;
  if (counts && typeof counts === 'object') {
    const entries = Object.entries(counts as Record<string, unknown>)
      .filter(([, count]) => typeof count === 'number')
      .map(([key, count]) => `${key.replaceAll('_', ' ')} ${String(count)}`);
    if (entries.length) return entries.join(' · ');
  }
  return '已记录一处修改';
}

function operationPreview(value: unknown): Array<{ removed: string; added: string }> {
  if (!value || typeof value !== 'object') return [];
  const operations = (value as Record<string, unknown>).operations;
  if (!Array.isArray(operations)) return [];
  return operations.slice(0, 4).flatMap((operation) => {
    if (!operation || typeof operation !== 'object') return [];
    const item = operation as Record<string, unknown>;
    return [{
      removed: typeof item.removed === 'string' ? item.removed : '',
      added: typeof item.added === 'string' ? item.added : '',
    }];
  });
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
  const [editing, setEditing] = useState(false);
  const [editTitle, setEditTitle] = useState('');
  const [editBody, setEditBody] = useState('');
  const [editRequestId, setEditRequestId] = useState<string | null>(null);
  const [detailNotice, setDetailNotice] = useState<string | null>(null);
  const [assetType, setAssetType] = useState<GeneratedAsset['asset_type']>('SOCIAL_COVER');
  const [assetPrompt, setAssetPrompt] = useState('');
  const [assetRequestId, setAssetRequestId] = useState<string | null>(null);
  const approvalRequestIds = useRef<Record<string, string>>({});
  const [assetBusy, setAssetBusy] = useState(false);
  const [assetNotice, setAssetNotice] = useState<string | null>(null);

  function syncDraft(updated: ContentDraftItem) {
    setData((current) => current ? {
      ...current,
      drafts: current.drafts.map((item) => item.id === updated.id ? updated : item),
    } : current);
    setSelected(updated);
  }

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

  async function loadDraft(item: ContentDraftItem, preserveNotice = false) {
    detailRequest.current?.abort();
    const controller = new AbortController();
    detailRequest.current = controller;
    setSelected(item);
    setDetail(null);
    setDetailError(null);
    if (!preserveNotice) setDetailNotice(null);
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
      if (!controller.signal.aborted) {
        setDetail(payload);
        syncDraft(payload);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        setDetailError(error instanceof Error ? error.message : '草稿详情暂时无法读取。');
      }
    } finally {
      if (!controller.signal.aborted) setDetailLoading(false);
    }
  }

  async function openDraft(item: ContentDraftItem) {
    setEditing(false);
    setEditRequestId(null);
    setAssetPrompt('');
    setAssetRequestId(null);
    setAssetNotice(null);
    await loadDraft(item);
  }

  function replaceAsset(updated: GeneratedAsset) {
    setDetail((current) => current ? {
      ...current,
      generated_assets: current.generated_assets.some((asset) => asset.id === updated.id)
        ? current.generated_assets.map((asset) => asset.id === updated.id ? updated : asset)
        : [updated, ...current.generated_assets],
    } : current);
  }

  async function requestAsset() {
    if (!result.apiBaseUrl || !selected || !detail || !assetPrompt.trim()) return;
    setAssetBusy(true);
    setAssetNotice(null);
    // 网络超时后重试必须沿用同一 request_id，避免丢响应时重复建候选。
    const requestId = assetRequestId
      ?? globalThis.crypto?.randomUUID?.()
      ?? `asset-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    if (!assetRequestId) setAssetRequestId(requestId);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/content/drafts/${selected.id}/assets`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          asset_type: assetType,
          prompt: assetPrompt.trim(),
          expected_version_number: detail.current_version_number,
          request_id: requestId,
        }),
      });
      const payload = await response.json().catch(() => null) as {
        created?: boolean;
        asset?: GeneratedAsset;
        detail?: string;
      } | null;
      if (!response.ok || !payload?.asset) {
        setAssetNotice(assetErrorMessage(payload?.detail, '图片请求没有保存。'));
        return;
      }
      replaceAsset(payload.asset);
      setAssetPrompt('');
      setAssetRequestId(null);
      setAssetNotice(payload.asset.status === 'WAITING_APPROVAL'
        ? '请求已保存。GPU 自动预算为 0，批准前不会提交给生图 Provider。'
        : (payload.created ? '图片任务已入队。' : '相同请求已存在，没有重复计费。'));
    } catch {
      setAssetNotice('无法连接后端，图片请求没有保存。');
    } finally {
      setAssetBusy(false);
    }
  }

  async function approveAsset(asset: GeneratedAsset) {
    if (!result.apiBaseUrl) return;
    setAssetBusy(true);
    setAssetNotice(null);
    const approvalRequestId = approvalRequestIds.current[asset.id]
      ?? globalThis.crypto?.randomUUID?.()
      ?? `approve-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    approvalRequestIds.current[asset.id] = approvalRequestId;
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/assets/${asset.id}/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          approval_request_id: approvalRequestId,
        }),
      });
      const payload = await response.json().catch(() => null) as (GeneratedAsset & { detail?: string }) | { asset?: GeneratedAsset; detail?: string } | null;
      const updated = payload && 'asset' in payload ? payload.asset : payload;
      if (!response.ok || !updated || !('id' in updated)) {
        setAssetNotice(assetErrorMessage(payload?.detail, '批准没有生效，任务未提交。'));
        return;
      }
      replaceAsset(updated as GeneratedAsset);
      delete approvalRequestIds.current[asset.id];
      setAssetNotice('已批准并入队；图片将异步生成，不会阻塞当前审核。');
    } catch {
      setAssetNotice('无法连接后端，批准没有生效。');
    } finally {
      setAssetBusy(false);
    }
  }

  async function cancelAsset(asset: GeneratedAsset) {
    if (!result.apiBaseUrl) return;
    setAssetBusy(true);
    setAssetNotice(null);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/assets/${asset.id}/cancel`, { method: 'POST' });
      const payload = await response.json().catch(() => null) as GeneratedAsset | { detail?: string } | null;
      if (!response.ok || !payload || !('id' in payload)) {
        setAssetNotice(assetErrorMessage(payload && 'detail' in payload ? payload.detail : undefined, '取消没有生效。'));
        return;
      }
      replaceAsset(payload as GeneratedAsset);
      setAssetNotice((payload as GeneratedAsset).status === 'CANCEL_REQUESTED'
        ? '已请求取消；Provider 确认前可能仍产生费用。'
        : '图片请求已取消。');
    } catch {
      setAssetNotice('无法连接后端，取消没有生效。');
    } finally {
      setAssetBusy(false);
    }
  }

  function beginEditing() {
    if (!detail) return;
    setEditTitle(detail.title);
    setEditBody(detail.body);
    setEditRequestId(globalThis.crypto?.randomUUID?.() ?? `edit-${Date.now()}-${Math.random().toString(36).slice(2)}`);
    setDetailNotice(null);
    setEditing(true);
  }

  async function saveEdit() {
    if (!result.apiBaseUrl || !selected || !detail || !editRequestId) return;
    if (!editTitle.trim() || !editBody.trim()) {
      setDetailNotice('标题和正文不能为空。');
      return;
    }
    setBusy(true);
    setDetailNotice(null);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/content/drafts/${selected.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: editTitle.trim(),
          body: editBody.trim(),
          base_version_number: detail.current_version_number,
          edit_request_id: editRequestId,
        }),
      });
      if (response.status === 409) {
        setEditing(false);
        setEditRequestId(null);
        setDetailNotice('已有新版本，请重新读取。');
        await loadDraft(selected, true);
        return;
      }
      if (!response.ok) {
        const payload = await response.json().catch(() => null) as { detail?: string } | null;
        setDetailNotice(payload?.detail || '修改没有保存，请稍后重试。');
        return;
      }
      const updated = await response.json() as ContentDraftDetail;
      setDetail(updated);
      syncDraft(updated);
      setEditing(false);
      setEditRequestId(null);
      setDetailNotice('修改已保存，并记录为新的内容版本。');
    } catch {
      setDetailNotice('无法连接后端，修改没有保存。');
    } finally {
      setBusy(false);
    }
  }

  async function markReady() {
    if (!result.apiBaseUrl || !selected || !detail) return;
    setBusy(true);
    setDetailNotice(null);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/content/drafts/${selected.id}/ready`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ expected_version_number: detail.current_version_number }),
      });
      if (response.status === 409) {
        setDetailNotice('已有新版本，请重新读取。');
        await loadDraft(selected, true);
        return;
      }
      if (!response.ok) {
        const payload = await response.json().catch(() => null) as { detail?: string } | null;
        setDetailNotice(payload?.detail || '质量门未通过，状态没有改变。');
        return;
      }
      const updated = await response.json() as ContentDraftItem;
      syncDraft(updated);
      setDetail((current) => current ? {
        ...current,
        ...updated,
        ready_version_number: current.current_version_number,
      } : current);
      setNotice('草稿已标记为 Ready；系统仍不会自动发布。');
      setDetailNotice('已标记为 Ready；系统仍不会自动发布。');
    } catch {
      setDetailNotice('无法连接后端，状态没有改变。');
    } finally {
      setBusy(false);
    }
  }

  const currentVersionNumber = detail?.current_version_number;
  const currentAssets = (detail?.generated_assets ?? []).filter(
    (asset) => asset.source_version_number === currentVersionNumber,
  );
  const historicalAssets = (detail?.generated_assets ?? []).filter(
    (asset) => asset.source_version_number !== currentVersionNumber,
  );
  const uncertainAsset = currentAssets.find((asset) => asset.status === 'SUBMIT_UNKNOWN');
  const cancelRequestedAsset = currentAssets.find((asset) => asset.status === 'CANCEL_REQUESTED');
  const waitingApprovalAsset = currentAssets.find((asset) => asset.status === 'WAITING_APPROVAL');
  const activeAsset = currentAssets.find((asset) =>
    ['REQUESTED', 'WAITING_APPROVAL', 'QUEUED', 'SUBMITTING', 'RUNNING', 'CANCEL_REQUESTED'].includes(asset.status),
  );

  if (result.state === 'unconfigured' || result.state === 'error') {
    return (
      <main className="workspace-page mx-auto max-w-[1180px] px-4 py-8 sm:px-6 lg:px-8">
        <p className="mb-2 text-xs font-medium text-primary">CONTENT · 只进审核箱</p>
        <h1 className="text-2xl font-semibold tracking-tight">先处理待审核草稿</h1>
        <div className="mt-6">
          <WorkspaceEmptyState
            icon={CircleAlert}
            variant={result.state === 'unconfigured' ? 'warning' : 'error'}
            title={result.state === 'unconfigured' ? 'Content 尚未配置后端' : 'Content 暂时无法读取'}
            description={result.state === 'unconfigured'
              ? '当前缺少 API 地址，无法读取真实草稿。'
              : '后端连接失败，草稿状态未知；恢复连接后再查看。'}
          />
        </div>
      </main>
    );
  }

  return (
    <>
      <main className="workspace-page mx-auto flex max-w-[1180px] flex-col px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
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
            <Button onClick={queueDraft} disabled={busy || !projectId || !result.apiBaseUrl || !data?.persona_initialized}>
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
                <button key={draft.id} type="button" onClick={() => openDraft(draft)} className="interactive-row flex w-full items-center gap-3 px-4 py-3.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40">
                  {draft.status === 'READY' || qualityIsCurrent(draft) ? <ShieldCheck className="size-4 shrink-0 text-emerald-300" aria-hidden="true" /> : <CircleAlert className="size-4 shrink-0 text-amber-300" aria-hidden="true" />}
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{draft.title}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">{draft.project_title} · {channelLabels[draft.channel]} · {statusLabels[draft.status]}</p>
                  </div>
                  <Badge variant="outline" className={qualityClass(draft.status === 'READY' || qualityIsCurrent(draft) ? 'PASSED' : 'FAILED')}>
                    {draft.status === 'READY'
                      ? '已审核 · 未发布'
                      : qualityIsCurrent(draft)
                        ? '质量门通过'
                        : draft.quality_status === 'PASSED'
                          ? '用户修改待审核'
                          : '需要修改'}
                  </Badge>
                  <ChevronRight className="size-4 text-muted-foreground" aria-hidden="true" />
                </button>
              ))}
            </div>
          ) : (
            <WorkspaceEmptyState
              icon={FileText}
              title="还没有审核草稿"
              description={!data?.persona_initialized
                ? '当前缺少 Persona 初始化；建立编辑档案后才能生成。'
                : data.available_projects.length === 0
                  ? '当前缺少已完成 Research 和 Test 的项目；先从 Projects 开始。'
                  : '已具备生成条件；从上方生成第一份审核草稿。'}
              action={!data?.persona_initialized
                ? { href: '/persona', label: '设置 Persona' }
                : data.available_projects.length === 0
                  ? { href: '/projects', label: '查看 Projects' }
                  : undefined}
            />
          )}
        </section>
      </main>

      <Sheet open={selected !== null} onOpenChange={(open) => {
        if (!open) {
          detailRequest.current?.abort();
          setSelected(null);
          setEditing(false);
          setEditRequestId(null);
          setDetailNotice(null);
          setAssetPrompt('');
          setAssetRequestId(null);
          setAssetNotice(null);
        }
      }}>
        <SheetContent className="flex flex-col data-[side=right]:w-full data-[side=right]:sm:max-w-2xl">
          <SheetHeader>
            <SheetTitle>{editing ? '修改草稿' : (selected?.title ?? '草稿详情')}</SheetTitle>
            <SheetDescription>{selected ? `${channelLabels[selected.channel]} · 测试层级 ${selected.test_level} · 可信度 ${selected.test_confidence} · Persona v${selected.persona_version}` : ''}</SheetDescription>
          </SheetHeader>
          <div className="flex-1 overflow-y-auto px-4 pb-5">
            {detail ? (
              <div className="space-y-5">
                <div className="flex items-center gap-2">
                  <Badge variant="outline" className={qualityClass(detail.status === 'READY' || qualityIsCurrent(detail) ? 'PASSED' : 'FAILED')}>
                    {detail.status === 'READY'
                      ? '已审核 · 未发布'
                      : qualityIsCurrent(detail)
                        ? '质量门通过'
                        : detail.quality_status === 'PASSED'
                          ? '用户修改待审核'
                          : '质量门未通过'}
                  </Badge>
                  <span className="text-xs text-muted-foreground">v{detail.current_version_number} · 自动返修 {detail.revision_count}/1</span>
                  {!editing && detail.status === 'DRAFT' && detail.quality_status === 'PASSED' ? (
                    <Button className="ml-auto" size="sm" variant="ghost" onClick={beginEditing}>
                      <Pencil data-icon="inline-start" />修改
                    </Button>
                  ) : null}
                </div>
                {detailNotice ? (
                  <output aria-live="polite" className="block rounded-md border border-primary/20 bg-primary/[0.04] px-3 py-2 text-xs text-muted-foreground">
                    {detailNotice}
                  </output>
                ) : null}
                {detail.current_version_number !== detail.quality_checked_version_number ? (
                  <p className="text-xs text-amber-200/80">AI 质量检查基于较早版本；当前为用户修改稿。</p>
                ) : null}
                {editing ? (
                  <div className="space-y-4">
                    <label className="block" htmlFor="content-edit-title">
                      <span className="mb-2 block text-xs text-muted-foreground">标题</span>
                      <Input id="content-edit-title" value={editTitle} onChange={(event) => setEditTitle(event.target.value)} maxLength={500} disabled={busy} />
                    </label>
                    <label className="block" htmlFor="content-edit-body">
                      <span className="mb-2 block text-xs text-muted-foreground">正文</span>
                      <Textarea id="content-edit-body" className="min-h-72 resize-y leading-7" value={editBody} onChange={(event) => setEditBody(event.target.value)} maxLength={50000} disabled={busy} />
                    </label>
                  </div>
                ) : (
                  <article className="whitespace-pre-wrap text-sm leading-7">{detail.body}</article>
                )}
                {!editing && detail.status === 'DRAFT' && detail.quality_status !== 'PASSED' ? (
                  <Button className="w-full" onClick={beginEditing}><Pencil data-icon="inline-start" />修改草稿</Button>
                ) : null}
                {!editing ? (
                  <details className="border-t border-border pt-4">
                    <summary className="cursor-pointer text-sm font-medium">
                      AI 图片候选 · {currentAssets.length}/2
                    </summary>
                    <div className="mt-3 space-y-3">
                      {assetNotice ? (
                        <output aria-live="polite" className="block rounded-md border border-primary/20 bg-primary/[0.04] px-3 py-2 text-xs text-muted-foreground">
                          {assetNotice}
                        </output>
                      ) : null}

                      {currentAssets.length ? (
                        <div className="divide-y divide-border overflow-hidden rounded-md border border-border">
                          {currentAssets.map((asset) => (
                            <section key={asset.id} className="p-3">
                              <div className="flex items-start gap-3">
                                {asset.status === 'SUCCEEDED' && asset.preview_available && result.apiBaseUrl ? (
                                  <Image
                                    src={`${result.apiBaseUrl}/api/v1/assets/${asset.id}/content`}
                                    alt={`${assetTypeLabels[asset.asset_type]} 候选`}
                                    width={64}
                                    height={64}
                                    unoptimized
                                    className="size-16 shrink-0 rounded-md border border-border object-cover"
                                  />
                                ) : asset.status === 'SUCCEEDED' ? (
                                  <ImageIcon className="mt-0.5 size-4 shrink-0 text-emerald-300" aria-hidden="true" />
                                ) : asset.status === 'FAILED' ? (
                                  <CircleAlert className="mt-0.5 size-4 shrink-0 text-red-300" aria-hidden="true" />
                                ) : asset.status === 'SUBMIT_UNKNOWN' ? (
                                  <CircleAlert className="mt-0.5 size-4 shrink-0 text-amber-300" aria-hidden="true" />
                                ) : ['QUEUED', 'SUBMITTING', 'RUNNING', 'CANCEL_REQUESTED'].includes(asset.status) ? (
                                  <LoaderCircle className="mt-0.5 size-4 shrink-0 animate-spin text-primary motion-reduce:animate-none" aria-hidden="true" />
                                ) : (
                                  <ImageIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                                )}
                                <div className="min-w-0 flex-1">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <p className="text-xs font-medium">{assetTypeLabels[asset.asset_type]}</p>
                                    <Badge variant="outline" className={assetStatusClass(asset.status)}>{assetStatusLabels[asset.status]}</Badge>
                                  </div>
                                  <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">{asset.prompt}</p>
                                  {asset.status === 'FAILED' ? (
                                    <p className="mt-1 text-xs text-red-200/80">{asset.error_message || '生成未完成，该候选没有可用图片。'}</p>
                                  ) : null}
                                  {asset.status === 'SUCCEEDED' ? (
                                    <p className="mt-1 text-xs text-muted-foreground">
                                      {asset.preview_available ? '已保存到本机永久目录。' : '图片已生成；供应商临时链接不会暴露到浏览器，等待本地归档。'}
                                    </p>
                                  ) : null}
                                  {asset.status === 'SUBMIT_UNKNOWN' ? (
                                    <p className="mt-1 text-xs text-amber-200/90">不要重试。Provider 可能已接单，需先人工核对任务与成本。</p>
                                  ) : null}
                                  <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                                    v{asset.source_version_number} · 预估 {asset.estimated_cost_cny} 元
                                    {asset.actual_cost_cny ? ` · 实际 ${asset.actual_cost_cny} 元` : ''}
                                  </p>
                                  {['WAITING_APPROVAL', 'QUEUED', 'RUNNING'].includes(asset.status) ? (
                                    <Button
                                      className="mt-2 h-7 px-2 text-[11px]"
                                      variant="ghost"
                                      size="sm"
                                      onClick={() => cancelAsset(asset)}
                                      disabled={assetBusy}
                                    >
                                      取消请求
                                    </Button>
                                  ) : null}
                                </div>
                              </div>
                            </section>
                          ))}
                        </div>
                      ) : (
                        <p className="text-xs text-muted-foreground">当前版本还没有图片候选。只生成氛围封面或项目头图。</p>
                      )}

                      {uncertainAsset ? (
                        <p className="rounded-md border border-amber-400/20 bg-amber-400/[0.04] px-3 py-2 text-xs text-amber-100/90">
                          先人工核对 Provider 任务与费用；状态确认前不要重试或创建新请求。
                        </p>
                      ) : cancelRequestedAsset ? (
                        <p className="rounded-md border border-amber-400/20 bg-amber-400/[0.04] px-3 py-2 text-xs text-amber-100/90">
                          Provider 已收到取消请求，但还没有确认终态。核对完成前不要重试或创建新请求。
                        </p>
                      ) : waitingApprovalAsset ? (
                        <div className="rounded-md border border-violet-400/20 bg-violet-400/[0.04] p-3">
                          <p className="text-xs font-medium">需要你批准这次 GPU 成本</p>
                          <p className="mt-1 text-xs text-muted-foreground">预估 {waitingApprovalAsset.estimated_cost_cny} 元；批准前不会向 RunningHub 提交。</p>
                          <Button className="mt-3 w-full" onClick={() => approveAsset(waitingApprovalAsset)} disabled={assetBusy}>
                            {assetBusy ? '批准中' : '批准并开始生成'}
                          </Button>
                        </div>
                      ) : activeAsset ? (
                        <p className="rounded-md border border-primary/20 bg-primary/[0.04] px-3 py-2 text-xs text-muted-foreground">
                          任务正在异步处理。稍后重新打开草稿即可查看最新状态。
                        </p>
                      ) : currentAssets.length < 2 ? (
                        <div className="space-y-3 rounded-md border border-border bg-muted/20 p-3">
                          <label className="block" htmlFor="asset-type">
                            <span className="mb-1.5 block text-xs text-muted-foreground">用途</span>
                            <select id="asset-type" value={assetType} onChange={(event) => {
                              setAssetType(event.target.value as GeneratedAsset['asset_type']);
                              setAssetRequestId(null);
                            }} className="h-9 w-full rounded-md border border-input bg-background px-3 text-xs">
                              <option value="SOCIAL_COVER">社媒封面氛围图</option>
                              <option value="PROJECT_HEADER">项目内容头图</option>
                            </select>
                          </label>
                          <label className="block" htmlFor="asset-prompt">
                            <span className="mb-1.5 block text-xs text-muted-foreground">画面要求</span>
                            <Textarea id="asset-prompt" value={assetPrompt} onChange={(event) => {
                              setAssetPrompt(event.target.value);
                              setAssetRequestId(null);
                            }} maxLength={4000} className="min-h-24 resize-y text-xs leading-5" placeholder="例如：深色科技氛围，突出项目的开源与自动化感，不要文字和数据图表。" disabled={assetBusy} />
                          </label>
                          <Button className="w-full" onClick={requestAsset} disabled={assetBusy || !assetPrompt.trim()}>
                            <ImageIcon data-icon="inline-start" />{assetBusy ? '保存中' : '申请生成图片'}
                          </Button>
                          <p className="text-[11px] text-muted-foreground">GPU 自动预算为 0，保存请求后还需要人工批准。</p>
                        </div>
                      ) : (
                        <p className="text-xs text-muted-foreground">当前内容版本已有 2 个 AI 图片候选。</p>
                      )}

                      {historicalAssets.length ? (
                        <details className="border-t border-border pt-3">
                          <summary className="cursor-pointer text-xs text-muted-foreground">较早内容版本的图片 · {historicalAssets.length}</summary>
                          <div className="mt-2 space-y-2">
                            {historicalAssets.map((asset) => (
                              <p key={asset.id} className="text-xs text-muted-foreground">
                                v{asset.source_version_number} · {assetTypeLabels[asset.asset_type]} · {assetStatusLabels[asset.status]}
                              </p>
                            ))}
                          </div>
                        </details>
                      ) : null}
                    </div>
                  </details>
                ) : null}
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
                  <summary className="cursor-pointer text-sm font-medium">版本历史 · {detail.versions.length}</summary>
                  <ol className="mt-3 space-y-3">
                    {[...detail.versions].reverse().map((version) => (
                      <li key={version.id} className="border-l border-border pl-3">
                        <p className="text-xs font-medium">v{version.version_number} · {versionKindLabel(version.kind)}</p>
                        <p className="mt-1 truncate text-xs text-muted-foreground">{version.title}</p>
                        <time className="mt-1 block font-mono text-[11px] text-muted-foreground" dateTime={version.created_at}>
                          {new Date(version.created_at).toLocaleString('zh-CN')}
                        </time>
                      </li>
                    ))}
                  </ol>
                </details>
                {detail.learning_events.length ? (
                  <details className="border-t border-border pt-4">
                    <summary className="cursor-pointer text-sm font-medium">修改记录 · {detail.learning_events.length}</summary>
                    <div className="mt-3 space-y-4">
                      {[...detail.learning_events].reverse().map((event) => {
                        const title = textPair(event.diff_data.title);
                        const body = textPair(event.diff_data.body);
                        const bodyOperations = operationPreview(event.diff_data.body);
                        return (
                          <section key={event.id} className="rounded-md border border-border bg-muted/20 p-3">
                            <div className="flex items-center justify-between gap-3">
                              <p className="text-xs font-medium">{learningSummary(event.diff_data)}</p>
                              <time className="shrink-0 font-mono text-[11px] text-muted-foreground" dateTime={event.created_at}>
                                {new Date(event.created_at).toLocaleDateString('zh-CN')}
                              </time>
                            </div>
                            {title ? (
                              <div className="mt-3 text-xs leading-5">
                                <p className="text-muted-foreground">标题</p>
                                <p className="line-through decoration-amber-300/60">{shortText(title.before)}</p>
                                <p className="text-emerald-200">{shortText(title.after)}</p>
                              </div>
                            ) : null}
                            {body ? (
                              <div className="mt-3 grid gap-2 text-xs leading-5 sm:grid-cols-2">
                                <div>
                                  <p className="mb-1 text-muted-foreground">修改前 · {body.before.length} 字</p>
                                  <p>{shortText(body.before)}</p>
                                </div>
                                <div>
                                  <p className="mb-1 text-muted-foreground">修改后 · {body.after.length} 字</p>
                                  <p>{shortText(body.after)}</p>
                                </div>
                              </div>
                            ) : null}
                            {!body && bodyOperations.length ? (
                              <div className="mt-3 space-y-2 text-xs leading-5">
                                {bodyOperations.map((operation, index) => (
                                  <div key={index} className="grid gap-2 sm:grid-cols-2">
                                    <p className="rounded bg-amber-400/[0.05] px-2 py-1 line-through decoration-amber-300/60">{operation.removed ? shortText(operation.removed) : '—'}</p>
                                    <p className="rounded bg-emerald-400/[0.05] px-2 py-1 text-emerald-200">{operation.added ? shortText(operation.added) : '—'}</p>
                                  </div>
                                ))}
                              </div>
                            ) : null}
                            {event.signal_keys.length ? (
                              <p className="mt-3 text-[11px] text-muted-foreground">近期偏好信号：{event.signal_keys.map((key) => key.replaceAll('_', ' ')).join(' · ')}</p>
                            ) : null}
                          </section>
                        );
                      })}
                    </div>
                  </details>
                ) : null}
              </div>
            ) : detailError ? (
              <div className="space-y-3">
                <p className="text-sm text-amber-200">{detailError}</p>
                {selected ? <Button variant="outline" onClick={() => openDraft(selected)}>重新读取</Button> : null}
              </div>
            ) : <p className="text-sm text-muted-foreground">{detailLoading ? '正在读取草稿证据…' : '请选择草稿。'}</p>}
          </div>
          {editing ? (
            <div className="border-t border-border p-4">
              <Button className="w-full" onClick={saveEdit} disabled={busy || !editTitle.trim() || !editBody.trim()}>
                {busy ? '保存中' : '保存修改'}
              </Button>
            </div>
          ) : selected?.quality_status === 'PASSED' && selected.status === 'DRAFT' && detail ? (
            <div className="border-t border-border p-4">
              <Button className="w-full" onClick={markReady} disabled={busy}><CheckCircle2 data-icon="inline-start" />{busy ? '处理中' : '标记为 Ready'}</Button>
            </div>
          ) : null}
        </SheetContent>
      </Sheet>
    </>
  );
}
