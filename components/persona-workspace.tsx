'use client';

import {
  BookOpen,
  Check,
  ChevronRight,
  CircleAlert,
  Clock3,
  Plus,
  Sparkles,
  X,
} from 'lucide-react';
import { useMemo, useState } from 'react';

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
import type { DataResult, PersonaData, PersonaSuggestion } from '@/lib/api';

const exampleLabels: Record<string, string> = {
  SATISFIED: '满意内容',
  USER_FINAL: '最终修改版',
  PERFORMING: '表现良好',
  AI_ORIGINAL: 'AI 原稿',
  NEGATIVE: '反例',
};

const targetLabels: Record<string, string> = {
  PERSONA: '长期 Persona',
  VOICE: '表达偏好',
  CONTENT_RULE: '内容规则',
};

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function statementOf(suggestion: PersonaSuggestion): string {
  const statement = suggestion.proposed_value.statement;
  return typeof statement === 'string' ? statement : '查看建议内容';
}

export function PersonaWorkspace({ result }: { result: DataResult<PersonaData> }) {
  const [data, setData] = useState(result.data);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [selectedSuggestion, setSelectedSuggestion] = useState<PersonaSuggestion | null>(null);
  const [suggestionStatement, setSuggestionStatement] = useState('');
  const [exampleOpen, setExampleOpen] = useState(false);
  const [exampleTitle, setExampleTitle] = useState('');
  const [exampleContent, setExampleContent] = useState('');
  const [exampleType, setExampleType] = useState('USER_FINAL');

  const pending = useMemo(
    () => data?.suggestions.filter((item) => item.status === 'PENDING') ?? [],
    [data],
  );
  const confirmed = stringList(data?.profile?.long_term_persona.confirmed);
  const unknown = stringList(data?.profile?.long_term_persona.unknown);
  const styleEvidence = Number(data?.profile?.style_memory.evidence_count ?? 0);
  const recentEventCount = data?.learning_events.length ?? 0;

  async function reload() {
    if (!result.apiBaseUrl) return;
    const response = await fetch(`${result.apiBaseUrl}/api/v1/persona`);
    if (response.ok) setData(await response.json() as PersonaData);
  }

  async function initialize() {
    if (!result.apiBaseUrl) return;
    setBusy(true);
    setNotice(null);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/persona/initialize`, { method: 'POST' });
      if (!response.ok) throw new Error();
      setData(await response.json() as PersonaData);
      setNotice('个人编辑档案已建立；未知信息仍保持空白。');
    } catch {
      setNotice('初始化失败，长期 Persona 没有发生变化。');
    } finally {
      setBusy(false);
    }
  }

  async function decide(decision: 'ACCEPTED' | 'REJECTED') {
    if (!result.apiBaseUrl || !selectedSuggestion) return;
    setBusy(true);
    setNotice(null);
    try {
      const response = await fetch(
        `${result.apiBaseUrl}/api/v1/persona/suggestions/${selectedSuggestion.id}`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            decision,
            edited_value: decision === 'ACCEPTED'
              ? { ...selectedSuggestion.proposed_value, statement: suggestionStatement.trim() }
              : null,
          }),
        },
      );
      if (!response.ok) throw new Error();
      await reload();
      setSelectedSuggestion(null);
      setNotice(decision === 'ACCEPTED' ? '建议已写入稳定规则。' : '建议已拒绝，长期规则未改变。');
    } catch {
      setNotice('处理失败，长期规则没有发生变化。');
    } finally {
      setBusy(false);
    }
  }

  async function saveExample() {
    if (!result.apiBaseUrl || !exampleTitle.trim() || !exampleContent.trim()) return;
    setBusy(true);
    setNotice(null);
    try {
      const response = await fetch(`${result.apiBaseUrl}/api/v1/persona/examples`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          example_type: exampleType,
          title: exampleTitle.trim(),
          content: exampleContent.trim(),
          topics: [],
        }),
      });
      if (!response.ok) throw new Error();
      await reload();
      setExampleOpen(false);
      setExampleTitle('');
      setExampleContent('');
      setNotice('样本已保存，后续内容生成可按主题召回。');
    } catch {
      setNotice('样本保存失败。');
    } finally {
      setBusy(false);
    }
  }

  if (result.state === 'unconfigured' || result.state === 'error') {
    return (
      <main className="workspace-page mx-auto max-w-[1180px] px-4 py-8 sm:px-6 lg:px-8">
        <p className="mb-2 text-xs font-medium text-primary">PERSONA · 需你确认才改变</p>
        <h1 className="text-2xl font-semibold tracking-tight">先确认新的偏好</h1>
        <div className="mt-6">
          <WorkspaceEmptyState
            icon={CircleAlert}
            variant={result.state === 'unconfigured' ? 'warning' : 'error'}
            title={result.state === 'unconfigured' ? 'Persona 尚未配置后端' : 'Persona 暂时无法读取'}
            description={result.state === 'unconfigured'
              ? '当前缺少 API 地址，无法读取真实档案。'
              : '后端连接失败，Persona 状态未知；恢复连接后再查看。'}
          />
        </div>
      </main>
    );
  }

  if (!data?.initialized) {
    return (
      <main className="workspace-page mx-auto max-w-[900px] px-4 py-8 sm:px-6 lg:px-8">
        <p className="mb-2 text-xs font-medium text-primary">PERSONA · 需你确认才改变</p>
        <h1 className="text-2xl font-semibold tracking-tight">建立个人编辑档案</h1>
        <p className="mt-1 text-sm text-muted-foreground">只写入已确认的规则；职业经历等未知信息保持空白。</p>
        <section className="mt-6 rounded-lg border border-border bg-card p-5">
          <h2 className="text-sm font-semibold">从已确认内容开始</h2>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">建立三层记忆、默认 Voice 和内容底线。以后长期规则只能通过建议并由你接受。</p>
          <Button className="mt-5" onClick={initialize} disabled={busy || !result.apiBaseUrl}>
            <Sparkles data-icon="inline-start" />{busy ? '建立中' : '建立编辑档案'}
          </Button>
          {notice ? <output className="mt-3 block text-xs text-muted-foreground">{notice}</output> : null}
        </section>
      </main>
    );
  }

  return (
    <>
      <main className="workspace-page mx-auto max-w-[1180px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <div className="mb-6">
          <p className="mb-2 text-xs font-medium text-primary">PERSONA · 需你确认才改变</p>
          <h1 className="text-2xl font-semibold tracking-tight">先确认新的偏好</h1>
          <p className="mt-1 text-sm text-muted-foreground">系统可以发现模式，但长期规则不会自己改。</p>
          {notice ? <output className="mt-3 block text-xs text-primary">{notice}</output> : null}
        </div>

        <section className="mb-6 grid gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-3" aria-label="三层记忆">
          <div className="bg-card p-4">
            <p className="text-xs text-muted-foreground">Long-Term Persona</p>
            <p className="mt-2 text-lg font-semibold">v{data.profile?.version ?? 1}</p>
            <p className="mt-1 text-xs text-muted-foreground">仅批准后更新</p>
          </div>
          <div className="bg-card p-4">
            <p className="text-xs text-muted-foreground">Style Memory</p>
            <p className="mt-2 text-lg font-semibold">{styleEvidence} 条证据</p>
            <p className="mt-1 text-xs text-muted-foreground">缓慢学习</p>
          </div>
          <div className="bg-card p-4">
            <p className="text-xs text-muted-foreground">Recent Taste</p>
            <p className="mt-2 text-lg font-semibold">{recentEventCount} 次修改</p>
            <p className="mt-1 text-xs text-muted-foreground">可衰减</p>
          </div>
        </section>

        <section className="mb-7">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">待你确认</h2>
            <Badge variant="outline" className="border-violet-400/20 bg-violet-400/8 text-violet-300">{pending.length}</Badge>
          </div>
          {pending.length ? (
            <div className="divide-y divide-border overflow-hidden rounded-lg border border-border bg-card">
              {pending.map((suggestion) => (
                <button
                  key={suggestion.id}
                  type="button"
                  onClick={() => {
                    setSelectedSuggestion(suggestion);
                    setSuggestionStatement(statementOf(suggestion));
                  }}
                  className="flex w-full items-center gap-3 px-4 py-3.5 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
                >
                  <Clock3 className="size-4 shrink-0 text-violet-300" aria-hidden="true" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{statementOf(suggestion)}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">{targetLabels[suggestion.target]} · {suggestion.evidence_count} 条证据</p>
                  </div>
                  <ChevronRight className="size-4 text-muted-foreground" aria-hidden="true" />
                </button>
              ))}
            </div>
          ) : (
            <WorkspaceEmptyState
              icon={Clock3}
              title="当前没有待确认建议"
              description="还缺少至少两条不同草稿的真实修改证据；系统不会用单次修改改写长期 Persona。"
            />
          )}
        </section>

        <details className="mb-7 rounded-lg border border-border bg-card p-4">
          <summary className="cursor-pointer text-sm font-semibold">近期修改 · {data.learning_events.length}</summary>
          {data.learning_events.length ? (
            <div className="mt-4 divide-y divide-border">
              {data.learning_events.slice(0, 10).map((event) => (
                <div key={event.id} className="py-3 first:pt-0 last:pb-0">
                  <p className="text-sm">已记录一次真实内容修改</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {event.signal_keys.length
                      ? event.signal_keys.map((item) => item.replaceAll('_', ' ')).join(' · ')
                      : '暂未形成可重复偏好信号'}
                  </p>
                </div>
              ))}
            </div>
          ) : <p className="mt-3 text-sm text-muted-foreground">还没有用户最终稿修改记录。</p>}
        </details>

        <div className="grid gap-6 lg:grid-cols-[1.05fr_.95fr]">
          <section>
            <h2 className="mb-3 text-sm font-semibold">稳定档案</h2>
            <div className="rounded-lg border border-border bg-card p-4">
              <p className="text-xs font-medium text-muted-foreground">已确认</p>
              <ul className="mt-3 space-y-2 text-sm leading-6">
                {confirmed.map((item) => <li key={item}>· {item}</li>)}
              </ul>
              <details className="mt-4 border-t border-border pt-3">
                <summary className="cursor-pointer text-xs text-muted-foreground">仍缺少证据的信息（{unknown.length}）</summary>
                <ul className="mt-3 space-y-2 text-xs text-muted-foreground">
                  {unknown.map((item) => <li key={item}>· {item}</li>)}
                </ul>
              </details>
            </div>
          </section>

          <section>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold">样本库</h2>
              <Button size="sm" onClick={() => setExampleOpen(true)}><Plus data-icon="inline-start" />添加样本</Button>
            </div>
            <div className="overflow-hidden rounded-lg border border-border bg-card">
              {data.examples.length ? data.examples.slice(0, 5).map((example) => (
                <div key={example.id} className="border-b border-border px-4 py-3 last:border-0">
                  <div className="flex items-center gap-2">
                    <BookOpen className="size-4 text-primary" aria-hidden="true" />
                    <p className="min-w-0 flex-1 truncate text-sm font-medium">{example.title}</p>
                    <span className="text-[11px] text-muted-foreground">{exampleLabels[example.example_type]}</span>
                  </div>
                </div>
              )) : <p className="px-4 py-5 text-sm text-muted-foreground">还没有真实样本；添加你的最终稿后，系统才有可学习证据。</p>}
            </div>
          </section>
        </div>

        <section className="mt-7 grid gap-4 sm:grid-cols-2">
          <details className="rounded-lg border border-border bg-card p-4">
            <summary className="cursor-pointer text-sm font-semibold">Voice · {data.voice_preferences.length} 条稳定偏好</summary>
            {data.voice_preferences.length ? (
              <ul className="mt-4 space-y-2 text-xs leading-5 text-muted-foreground">
                {data.voice_preferences.map((item) => <li key={item.id}>· {item.statement}</li>)}
              </ul>
            ) : <p className="mt-3 text-xs text-muted-foreground">当前缺少稳定表达偏好；积累真实修改后再形成。</p>}
          </details>
          <details className="rounded-lg border border-border bg-card p-4">
            <summary className="cursor-pointer text-sm font-semibold">Content Rules · {data.content_rules.length} 条</summary>
            {data.content_rules.length ? (
              <ul className="mt-4 space-y-2 text-xs leading-5 text-muted-foreground">
                {data.content_rules.map((item) => <li key={item.id}>· {item.statement}</li>)}
              </ul>
            ) : <p className="mt-3 text-xs text-muted-foreground">当前缺少内容规则；初始化档案后才会建立默认底线。</p>}
          </details>
        </section>
      </main>

      <Sheet open={selectedSuggestion !== null} onOpenChange={(open) => !open && setSelectedSuggestion(null)}>
        <SheetContent className="flex flex-col data-[side=right]:w-full data-[side=right]:sm:max-w-xl">
          <SheetHeader>
            <SheetTitle>确认偏好建议</SheetTitle>
            <SheetDescription>接受后才会写入稳定规则。</SheetDescription>
          </SheetHeader>
          {selectedSuggestion ? (
            <div className="flex-1 space-y-5 overflow-y-auto px-4 pb-5">
              <div>
                <Badge variant="outline">{targetLabels[selectedSuggestion.target]}</Badge>
                <label className="mt-4 block" htmlFor="suggestion-statement">
                  <span className="mb-2 block text-xs font-medium text-muted-foreground">接受前可修改建议文案</span>
                  <Textarea id="suggestion-statement" value={suggestionStatement} onChange={(event) => setSuggestionStatement(event.target.value)} maxLength={2000} />
                </label>
              </div>
              <div>
                <p className="text-xs font-medium text-muted-foreground">为什么提出</p>
                <p className="mt-2 text-sm leading-6">{selectedSuggestion.reason}</p>
              </div>
              <div>
                <p className="text-xs font-medium text-muted-foreground">证据</p>
                <ul className="mt-2 space-y-2 text-sm text-muted-foreground">
                  {selectedSuggestion.evidence_refs.map((item) => <li key={item}>· {item}</li>)}
                </ul>
              </div>
            </div>
          ) : null}
          <div className="flex items-center justify-end gap-2 border-t border-border p-4">
            <Button variant="ghost" onClick={() => decide('REJECTED')} disabled={busy}><X data-icon="inline-start" />拒绝</Button>
            <Button onClick={() => decide('ACCEPTED')} disabled={busy || !suggestionStatement.trim()}><Check data-icon="inline-start" />{busy ? '处理中' : '接受建议'}</Button>
          </div>
        </SheetContent>
      </Sheet>

      <Sheet open={exampleOpen} onOpenChange={setExampleOpen}>
        <SheetContent className="flex flex-col data-[side=right]:w-full data-[side=right]:sm:max-w-xl">
          <SheetHeader>
            <SheetTitle>添加真实样本</SheetTitle>
            <SheetDescription>保存你认可的最终稿或需要避免的反例。</SheetDescription>
          </SheetHeader>
          <div className="flex-1 space-y-4 overflow-y-auto px-4">
            <label className="block">
              <span className="mb-2 block text-xs text-muted-foreground">类型</span>
              <select value={exampleType} onChange={(event) => setExampleType(event.target.value)} className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm">
                {Object.entries(exampleLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label className="block" htmlFor="persona-example-title">
              <span className="mb-2 block text-xs text-muted-foreground">标题</span>
              <Input id="persona-example-title" value={exampleTitle} onChange={(event) => setExampleTitle(event.target.value)} maxLength={300} />
            </label>
            <label className="block" htmlFor="persona-example-content">
              <span className="mb-2 block text-xs text-muted-foreground">内容</span>
              <Textarea id="persona-example-content" value={exampleContent} onChange={(event) => setExampleContent(event.target.value)} className="min-h-64" maxLength={50000} />
            </label>
          </div>
          <div className="border-t border-border p-4">
            <Button className="w-full" onClick={saveExample} disabled={busy || !exampleTitle.trim() || !exampleContent.trim()}>{busy ? '保存中' : '保存样本'}</Button>
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
}
