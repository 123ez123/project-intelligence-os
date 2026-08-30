import {
  ArrowRight,
  BookOpenText,
  Bot,
  Boxes,
  CheckCircle2,
  ChevronRight,
  CircleDollarSign,
  FileText,
  FlaskConical,
  LayoutDashboard,
  MoreHorizontal,
  Radar,
  Search,
  Settings2,
  Sparkles,
} from 'lucide-react';
import Link from 'next/link';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';

const navigation = [
  { label: '总览', icon: LayoutDashboard, href: '/', active: true },
  { label: '项目', icon: Boxes, href: '/projects' },
  { label: '测试实验室', icon: FlaskConical, href: '/test-lab' },
  { label: '内容', icon: FileText, href: '/content' },
  { label: 'Persona', icon: Bot, href: '/persona' },
];

const projects = [
  {
    name: 'OpenCanvas Agent',
    summary: '把分镜、镜头规划和素材管理放进同一条 AI 视频工作流。',
    source: 'GitHub · HN',
    relevance: 94,
    trend: '+38%',
    status: '研究完成',
    statusTone: 'success',
  },
  {
    name: 'Blender MCP Studio',
    summary: '让 Coding Agent 通过受控工具调用 Blender 场景能力。',
    source: 'GitHub · Reddit',
    relevance: 91,
    trend: '+24%',
    status: '待 L1 核验',
    statusTone: 'warning',
  },
  {
    name: 'Motion Memory',
    summary: '面向角色一致性的轻量视频参考记忆层。',
    source: 'GitHub',
    relevance: 87,
    trend: '+19%',
    status: '观察中',
    statusTone: 'neutral',
  },
];

const statusClasses: Record<string, string> = {
  success: 'border-emerald-400/20 bg-emerald-400/10 text-emerald-300',
  warning: 'border-amber-400/20 bg-amber-400/10 text-amber-200',
  neutral: 'border-white/10 bg-white/5 text-slate-300',
};

export default function Home() {
  return (
    <div className="min-h-svh bg-background text-foreground">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-[232px] border-r border-sidebar-border bg-sidebar md:flex md:flex-col">
        <div className="flex h-14 items-center gap-3 border-b border-sidebar-border px-4">
          <div className="grid size-8 place-items-center rounded-lg border border-primary/25 bg-primary/10 text-primary">
            <Radar className="size-[17px]" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold tracking-tight">Project Intel</p>
            <p className="text-[10px] text-muted-foreground">PRIVATE WORKSPACE</p>
          </div>
        </div>

        <nav aria-label="主导航" className="flex-1 space-y-1 p-3">
          {navigation.map((item) => (
            <Link
              key={item.label}
              href={item.href}
              aria-current={item.active ? 'page' : undefined}
              className={`group flex h-9 items-center gap-3 rounded-md px-3 text-[13px] transition-colors ${
                item.active
                  ? 'bg-sidebar-accent text-sidebar-accent-foreground'
                  : 'text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground'
              }`}
            >
              <item.icon className="size-4" aria-hidden="true" />
              <span>{item.label}</span>
              {item.active ? <span className="ml-auto size-1.5 rounded-full bg-primary" /> : null}
            </Link>
          ))}
        </nav>

        <div className="border-t border-sidebar-border p-3">
          <div className="mb-2 flex items-center justify-between px-2 text-[11px] text-muted-foreground">
            <span>今日 AI 预算</span>
            <span className="font-mono tabular-nums text-slate-300">¥2.18 / ¥10</span>
          </div>
          <div className="mx-2 mb-3 h-1 overflow-hidden rounded-full bg-white/8">
            <span className="block h-full w-[22%] rounded-full bg-primary" />
          </div>
          <Link
            href="/settings"
            className="flex h-9 items-center gap-3 rounded-md px-3 text-[13px] text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground"
          >
            <Settings2 className="size-4" aria-hidden="true" />
            设置
          </Link>
        </div>
      </aside>

      <div className="md:pl-[232px]">
        <header className="sticky top-0 z-10 flex h-14 items-center border-b border-border bg-background/90 px-4 backdrop-blur-md sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3 md:hidden">
            <div className="grid size-8 place-items-center rounded-lg bg-primary/10 text-primary">
              <Radar className="size-[17px]" aria-hidden="true" />
            </div>
            <span className="truncate text-sm font-semibold">Project Intel</span>
          </div>
          <div className="ml-auto flex items-center gap-2">
            <Button variant="ghost" size="icon" aria-label="搜索">
              <Search aria-hidden="true" />
            </Button>
            <Badge
              variant="outline"
              className="hidden border-emerald-400/20 bg-emerald-400/8 text-emerald-300 sm:inline-flex"
            >
              <span className="size-1.5 rounded-full bg-emerald-300" />
              系统正常
            </Badge>
          </div>
        </header>

        <main className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <div className="mb-6 flex items-start justify-between gap-4">
            <div>
              <div className="mb-2 flex items-center gap-2">
                <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">今天最值得看</h1>
                <Badge variant="outline" className="border-primary/20 bg-primary/8 text-primary">
                  3 个
                </Badge>
              </div>
              <p className="text-sm text-muted-foreground">已从 46 条发现中筛出。当前是 Phase 0 演示数据。</p>
            </div>
            <Button className="hidden sm:inline-flex">
              查看全部项目
              <ArrowRight data-icon="inline-end" />
            </Button>
          </div>

          <section aria-labelledby="top-projects" className="overflow-hidden rounded-lg border border-border bg-card">
            <h2 id="top-projects" className="sr-only">今日优先项目</h2>
            <div className="hidden grid-cols-[minmax(0,1fr)_100px_100px_132px_42px] border-b border-border px-4 py-2.5 text-[11px] font-medium text-muted-foreground lg:grid">
              <span>项目</span>
              <span>相关度</span>
              <span>趋势</span>
              <span>测试状态</span>
              <span />
            </div>
            <div className="divide-y divide-border">
              {projects.map((project, index) => (
                <article
                  key={project.name}
                  className="group grid gap-3 px-4 py-4 transition-colors hover:bg-white/[0.025] lg:grid-cols-[minmax(0,1fr)_100px_100px_132px_42px] lg:items-center lg:gap-0"
                >
                  <div className="min-w-0 pr-5">
                    <div className="mb-1 flex items-center gap-2">
                      <span className="font-mono text-[11px] text-muted-foreground">0{index + 1}</span>
                      <h3 className="truncate text-sm font-medium text-slate-100">{project.name}</h3>
                      <span className="hidden text-[11px] text-muted-foreground sm:inline">{project.source}</span>
                    </div>
                    <p className="truncate text-[13px] text-muted-foreground">{project.summary}</p>
                  </div>
                  <div className="flex items-center justify-between lg:block">
                    <span className="text-xs text-muted-foreground lg:hidden">相关度</span>
                    <span className="font-mono text-sm tabular-nums text-slate-200">{project.relevance}</span>
                  </div>
                  <div className="flex items-center justify-between lg:block">
                    <span className="text-xs text-muted-foreground lg:hidden">7 日趋势</span>
                    <span className="font-mono text-sm tabular-nums text-primary">{project.trend}</span>
                  </div>
                  <div>
                    <Badge variant="outline" className={statusClasses[project.statusTone]}>
                      {project.status}
                    </Badge>
                  </div>
                  <Button variant="ghost" size="icon" className="hidden lg:inline-flex" aria-label={`打开 ${project.name} 详情`}>
                    <ChevronRight aria-hidden="true" />
                  </Button>
                </article>
              ))}
            </div>
          </section>

          <div className="mt-6 grid gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(300px,.65fr)]">
            <section aria-labelledby="attention" className="rounded-lg border border-border bg-card">
              <div className="flex items-center justify-between border-b border-border px-4 py-3">
                <div>
                  <h2 id="attention" className="text-sm font-semibold">需要你处理</h2>
                  <p className="mt-0.5 text-xs text-muted-foreground">2 项决定会阻塞后续流程</p>
                </div>
                <Button variant="ghost" size="icon" aria-label="更多待处理操作">
                  <MoreHorizontal aria-hidden="true" />
                </Button>
              </div>
              <div className="divide-y divide-border">
                <div className="flex items-center gap-3 px-4 py-3.5">
                  <div className="grid size-8 shrink-0 place-items-center rounded-md bg-violet-400/10 text-violet-300">
                    <FlaskConical className="size-4" aria-hidden="true" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm text-slate-200">Blender MCP Studio 请求 L2 测试</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">CPU 沙箱 · 预计 8 分钟 · ¥0</p>
                  </div>
                  <Button variant="outline" size="sm">审核</Button>
                </div>
                <div className="flex items-center gap-3 px-4 py-3.5">
                  <div className="grid size-8 shrink-0 place-items-center rounded-md bg-cyan-400/10 text-cyan-300">
                    <BookOpenText className="size-4" aria-hidden="true" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm text-slate-200">1 篇小红书草稿等待最终确认</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">事实检查已通过 · 可信度 C</p>
                  </div>
                  <Button variant="outline" size="sm">审稿</Button>
                </div>
              </div>
            </section>

            <section aria-labelledby="latest" className="rounded-lg border border-border bg-card">
              <div className="border-b border-border px-4 py-3">
                <h2 id="latest" className="text-sm font-semibold">刚刚完成</h2>
                <p className="mt-0.5 text-xs text-muted-foreground">最新自动流程结果</p>
              </div>
              <div className="space-y-4 p-4">
                <div className="flex items-start gap-3">
                  <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-300" aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="text-sm text-slate-200">OpenCanvas Agent 研究完成</p>
                    <p className="mt-1 text-xs leading-5 text-muted-foreground">已整理 6 条官方声明和 4 条外部证据，建议进入 L1。</p>
                  </div>
                </div>
                <div className="flex items-center justify-between border-t border-border pt-3 text-xs text-muted-foreground">
                  <span className="flex items-center gap-1.5"><CircleDollarSign className="size-3.5" />本次成本</span>
                  <span className="font-mono tabular-nums text-slate-300">¥0.34</span>
                </div>
              </div>
            </section>
          </div>

          <footer className="mt-6 flex items-center gap-2 text-[11px] text-muted-foreground">
            <Sparkles className="size-3.5 text-primary" aria-hidden="true" />
            <span>Complex system, simple surface · 先给结论，再按需展开细节</span>
          </footer>
        </main>
      </div>
    </div>
  );
}
