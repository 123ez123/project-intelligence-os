import {
  Archive,
  CheckCircle2,
  CircleAlert,
  CircleDashed,
  CircleStop,
  Database,
  HardDrive,
  LockKeyhole,
  RotateCcw,
  TriangleAlert,
} from 'lucide-react';

import type { AssetArchiveStatus, DataResult, SettingsData } from '@/lib/api';

type ArchiveView = {
  tone: 'success' | 'warning' | 'error' | 'neutral';
  label: string;
  description: string;
  Icon: typeof CheckCircle2;
};

const statusLabels: Record<string, string> = {
  READY: '运行正常',
  HEALTHY: '运行正常',
  OK: '运行正常',
  ATTENTION: '需要留意',
  ERROR: '读取异常',
  FAILED: '归档异常',
  NOT_CONFIGURED: '尚未配置',
  UNCONFIGURED: '尚未配置',
  DISABLED: '未启用',
  CONFIGURED_UNVERIFIED: '已配置 · 待验证',
};

function count(value: number | null | undefined): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null;
}

function archiveView(archive: AssetArchiveStatus): ArchiveView {
  const normalized = archive.status?.trim().toUpperCase() ?? (
    archive.storage_configured === false ? 'NOT_CONFIGURED' : 'READY'
  );
  if (normalized === 'NOT_CONFIGURED' || normalized === 'UNCONFIGURED' || normalized === 'DISABLED') {
    return {
      tone: 'warning',
      label: statusLabels[normalized] ?? '尚未配置',
      description: archive.message || '对象存储尚未配置；生成图片仍只保留临时供应商链接。',
      Icon: HardDrive,
    };
  }
  if (normalized === 'ERROR' || normalized === 'FAILED') {
    return {
      tone: 'error',
      label: statusLabels[normalized] ?? '归档异常',
      description: archive.message || '归档状态读取异常，请查看服务日志。',
      Icon: CircleAlert,
    };
  }
  if (normalized === 'CONFIGURED_UNVERIFIED') {
    return {
      tone: 'neutral',
      label: statusLabels[normalized],
      description: archive.message || '对象存储已配置，但尚未完成真实上传与读取回验。',
      Icon: HardDrive,
    };
  }
  if (normalized === 'ATTENTION') {
    return {
      tone: 'warning',
      label: statusLabels[normalized],
      description: archive.message || '有图片归档需要关注。',
      Icon: TriangleAlert,
    };
  }
  return {
    tone: 'success',
    label: statusLabels[normalized] ?? '状态已读取',
    description: archive.message || '归档队列已连接，以下是当前真实数量。',
    Icon: CheckCircle2,
  };
}

const toneClasses = {
  success: {
    border: 'border-emerald-400/20 bg-emerald-400/[0.04]',
    icon: 'text-emerald-300',
    label: 'text-emerald-200',
  },
  warning: {
    border: 'border-amber-400/20 bg-amber-400/[0.04]',
    icon: 'text-amber-300',
    label: 'text-amber-200',
  },
  error: {
    border: 'border-red-400/20 bg-red-400/[0.04]',
    icon: 'text-red-300',
    label: 'text-red-200',
  },
  neutral: {
    border: 'border-border bg-card',
    icon: 'text-muted-foreground',
    label: 'text-muted-foreground',
  },
} as const;

function Metric({ label, value, icon: Icon }: { label: string; value: number | null; icon: typeof Archive }) {
  return (
    <div className="min-w-0 border-t border-border px-3 py-3 first:border-t-0 sm:border-l sm:border-t-0 sm:first:border-l-0">
      <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
        <Icon className="size-3.5" aria-hidden="true" />
        <span>{label}</span>
      </div>
      <p className="mt-1.5 font-mono text-base tabular-nums text-slate-100">
        {value === null ? '—' : value}
      </p>
    </div>
  );
}

function ConnectedArchive({ archive }: { archive: AssetArchiveStatus }) {
  const view = archiveView(archive);
  const colors = toneClasses[view.tone];
  const pending = count(archive.pending);
  const retryable = count(archive.failed_retryable);
  const exhausted = count(archive.exhausted);
  const archived = count(archive.archived);
  const activeLease = count(archive.active_lease);
  const needsAttention = (retryable ?? 0) + (exhausted ?? 0) > 0;

  return (
    <section className={`overflow-hidden rounded-lg border ${colors.border}`} aria-labelledby="asset-archive-title">
      <div className="flex items-start gap-3 px-4 py-4">
        <view.Icon className={`mt-0.5 size-4 shrink-0 ${colors.icon}`} aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h2 id="asset-archive-title" className="text-sm font-semibold">图片永久归档</h2>
            <span className={`text-xs ${colors.label}`}>{view.label}</span>
          </div>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">{view.description}</p>
        </div>
      </div>

      <div className="grid grid-cols-2 border-t border-border sm:grid-cols-4" aria-label="图片归档数量">
        <Metric label="待归档" value={pending} icon={Archive} />
        <Metric label="归档成功" value={archived} icon={Database} />
        <Metric label="可重试" value={retryable} icon={RotateCcw} />
        <Metric label="已停止重试" value={exhausted} icon={TriangleAlert} />
      </div>

      <details className="border-t border-border px-4 py-3">
        <summary className="cursor-pointer text-xs text-muted-foreground outline-none hover:text-slate-200 focus-visible:ring-2 focus-visible:ring-primary/40">
          查看归档细节
        </summary>
        <div className="mt-3 grid gap-2 text-xs text-muted-foreground sm:grid-cols-2">
          <p className="flex items-center justify-between gap-3"><span className="inline-flex items-center gap-1.5"><LockKeyhole className="size-3.5" aria-hidden="true" />处理中租约</span><span className="font-mono text-slate-200">{activeLease === null ? '—' : activeLease}</span></p>
          <p className="flex items-center justify-between gap-3"><span className="inline-flex items-center gap-1.5"><TriangleAlert className="size-3.5" aria-hidden="true" />需要关注</span><span className={needsAttention ? 'font-mono text-amber-200' : 'font-mono text-slate-200'}>{needsAttention ? '是' : '否'}</span></p>
        </div>
      </details>
    </section>
  );
}

function healthPresentation(status: SettingsData['system_health']['status']) {
  if (status === 'HEALTHY') return { label: '运行正常', Icon: CheckCircle2, color: 'text-emerald-300', border: 'border-emerald-400/20 bg-emerald-400/[0.04]' };
  if (status === 'STOPPED') return { label: '已停止', Icon: CircleStop, color: 'text-slate-300', border: 'border-border bg-card' };
  if (status === 'NOT_STARTED') return { label: '尚未启动', Icon: CircleDashed, color: 'text-amber-300', border: 'border-amber-400/20 bg-amber-400/[0.04]' };
  return { label: '需要关注', Icon: TriangleAlert, color: 'text-amber-300', border: 'border-amber-400/20 bg-amber-400/[0.04]' };
}

function formatActivity(value: string | null) {
  if (!value) return '暂无活动';
  return new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value));
}

const sourceLabels: Record<string, string> = {
  GITHUB: 'GitHub',
  HACKER_NEWS: 'Hacker News',
  REDDIT: 'Reddit',
};

export function SettingsWorkspace({ result }: { result: DataResult<SettingsData> }) {
  const archive = result.data?.asset_archive;
  const telegram = result.data?.telegram;
  const health = result.data?.system_health;

  return (
    <main className="workspace-page mx-auto max-w-[1180px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
      <div className="mb-6">
        <p className="mb-2 text-xs font-medium text-primary">SETTINGS · 系统边界与状态</p>
        <h1 className="text-2xl font-semibold tracking-tight">设置</h1>
        <p className="mt-1 text-sm text-muted-foreground">先看会影响证据可靠性的配置状态；低频细节按需展开。</p>
      </div>

      {result.state === 'unconfigured' ? (
        <section className="rounded-lg border border-amber-400/20 bg-amber-400/[0.04] px-4 py-5" aria-live="polite">
          <div className="flex items-start gap-3">
            <CircleDashed className="mt-0.5 size-4 shrink-0 text-amber-300" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold">设置后端尚未连接</h2>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">当前没有 API 地址，无法读取真实的 Provider、预算或图片归档状态。</p>
            </div>
          </div>
        </section>
      ) : result.state === 'error' ? (
        <section className="rounded-lg border border-red-400/20 bg-red-400/[0.04] px-4 py-5" role="alert">
          <div className="flex items-start gap-3">
            <CircleAlert className="mt-0.5 size-4 shrink-0 text-red-300" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold">设置状态暂时无法读取</h2>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">后端连接失败；页面不会用 0 代替未知的归档状态。</p>
            </div>
          </div>
        </section>
      ) : archive ? (
        <div className="space-y-4">
          {health ? (() => { const view = healthPresentation(health.status); return <section className={`rounded-lg border px-4 py-4 ${view.border}`} aria-labelledby="system-health-title">
            <div className="flex items-start gap-3"><view.Icon className={`mt-0.5 size-4 shrink-0 ${view.color}`} aria-hidden="true" /><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h2 id="system-health-title" className="text-sm font-semibold">系统运行状态</h2><span className={`text-xs ${view.color}`}>{view.label}</span></div><p className="mt-1 text-xs text-muted-foreground">{health.reason} · 最近活动：{formatActivity(health.last_activity_at)}</p></div></div>
            <details className="mt-3 border-t border-border pt-3"><summary className="cursor-pointer text-xs text-muted-foreground">查看运行详情</summary><div className="mt-3 grid gap-2 text-xs text-muted-foreground sm:grid-cols-2"><p>卡住 Job：<span className="font-mono text-slate-200">{health.stuck_jobs}</span></p><p>近 7 天失败 Job：<span className="font-mono text-slate-200">{health.failed_jobs}</span></p><p>待批准：<span className="font-mono text-slate-200">{health.waiting_approval}</span></p><p>待审核：<span className="font-mono text-slate-200">{health.pending_review}</span></p><p>今日 AI 成本：<span className="font-mono text-slate-200">¥{health.today_ai_cost_cny}</span></p><p>Telegram：<span className="text-slate-200">{health.telegram_status === 'HEALTHY' ? '正常' : health.telegram_status === 'ATTENTION' ? '需要关注' : health.telegram_status === 'NOT_CONFIGURED' ? '未配置' : '暂无数据'}</span></p></div><div className="mt-3 space-y-1">{health.sources.map((source) => <p key={source.source} className="flex justify-between"><span>{sourceLabels[source.source] ?? source.source}</span><span className={source.status === 'FAILED' ? 'text-red-200' : 'text-slate-200'}>{source.status === 'HEALTHY' ? '正常' : source.status === 'FAILED' ? '失败' : '暂无数据'}</span></p>)}</div></details>
          </section>; })() : null}
          <ConnectedArchive archive={archive} />
          {telegram ? <section className="rounded-lg border border-border bg-card"><div className="px-4 py-4"><p className="text-xs font-medium text-primary">TELEGRAM · 只读连接状态</p><h2 className="mt-1 text-sm font-semibold">{telegram.status === 'POLLING_VERIFIED' ? '本地轮询已验证' : telegram.status === 'NEEDS_ATTENTION' ? 'Telegram 需要配置' : 'Telegram 尚待验证'}</h2><p className="mt-1 text-xs text-muted-foreground">{telegram.message}</p>{telegram.next_step ? <p className="mt-2 text-xs text-amber-200">下一步：{telegram.next_step}</p> : null}</div><details className="border-t border-border px-4 py-3"><summary className="cursor-pointer text-xs text-muted-foreground">查看连接细节</summary><p className="mt-2 text-xs text-muted-foreground">传输：{telegram.transport_mode === 'LOCAL_POLLING' ? '本地轮询' : telegram.transport_mode === 'WEBHOOK' ? 'Webhook' : '未选择'} · Webhook 已验证：{telegram.webhook_verified ? '是' : '否'}</p><p className="mt-2 text-xs text-muted-foreground">自动日报：{telegram.daily_digest_message}</p></details></section> : null}
        </div>
      ) : (
        <section className="rounded-lg border border-border bg-card px-4 py-5" aria-live="polite">
          <div className="flex items-start gap-3">
            <CircleAlert className="mt-0.5 size-4 shrink-0 text-amber-300" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold">归档状态暂不可用</h2>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">接口已连接，但没有返回图片归档摘要。</p>
            </div>
          </div>
        </section>
      )}
    </main>
  );
}
