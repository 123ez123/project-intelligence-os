'use client';

import {
  Bot,
  Boxes,
  FileText,
  FlaskConical,
  LayoutDashboard,
  Menu,
  Radar,
  Settings2,
} from 'lucide-react';
import Link from 'next/link';
import type { ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet';

const navigation = [
  { label: '总览', mobileLabel: '总览', icon: LayoutDashboard, href: '/' },
  { label: '项目', mobileLabel: '项目', icon: Boxes, href: '/projects' },
  { label: '测试实验室', mobileLabel: '测试', icon: FlaskConical, href: '/test-lab' },
  { label: '内容', mobileLabel: '内容', icon: FileText, href: '/content' },
  { label: 'Persona', mobileLabel: 'Persona', icon: Bot, href: '/persona' },
];

function Navigation({ active }: { active: string }) {
  return (
    <>
      <nav aria-label="主导航" className="flex-1 space-y-1 p-3">
        {navigation.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active === item.href ? 'page' : undefined}
            className={`flex h-9 items-center gap-3 rounded-md px-3 text-[13px] transition-colors ${
              active === item.href
                ? 'bg-sidebar-accent text-sidebar-accent-foreground'
                : 'text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground'
            }`}
          >
            <item.icon className="size-4" aria-hidden="true" />
            <span>{item.label}</span>
            {active === item.href ? <span className="ml-auto size-1.5 rounded-full bg-primary" /> : null}
          </Link>
        ))}
      </nav>
      <div className="border-t border-sidebar-border p-3">
        <Link
          href="/settings"
          className={`flex h-9 items-center gap-3 rounded-md px-3 text-[13px] transition-colors ${
            active === '/settings'
              ? 'bg-sidebar-accent text-sidebar-accent-foreground'
              : 'text-muted-foreground hover:bg-sidebar-accent hover:text-foreground'
          }`}
        >
          <Settings2 className="size-4" aria-hidden="true" />
          设置
        </Link>
      </div>
    </>
  );
}

function MobileNavigation({ active }: { active: string }) {
  return (
    <nav
      aria-label="手机主导航"
      className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-border bg-background/95 px-1 pb-[max(env(safe-area-inset-bottom),0.25rem)] pt-1 backdrop-blur-xl md:hidden"
    >
      {navigation.map((item) => {
        const isActive = active === item.href;
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={isActive ? 'page' : undefined}
            className={`relative flex min-h-12 flex-col items-center justify-center gap-1 rounded-md text-[10px] transition-[color,background-color,transform] duration-150 active:scale-[0.97] ${
              isActive ? 'text-primary' : 'text-muted-foreground hover:bg-muted/50 hover:text-foreground'
            }`}
          >
            <item.icon className="size-4" aria-hidden="true" />
            <span>{item.mobileLabel}</span>
            {isActive ? <span className="absolute top-0 h-0.5 w-5 rounded-full bg-primary" aria-hidden="true" /> : null}
          </Link>
        );
      })}
    </nav>
  );
}

export function WorkspaceShell({
  active,
  children,
}: {
  active: string;
  children: ReactNode;
}) {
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
        <Navigation active={active} />
      </aside>

      <div className="md:pl-[232px]">
        <header className="sticky top-0 z-10 flex h-14 items-center border-b border-border bg-background/90 px-4 backdrop-blur-md sm:px-6 lg:px-8">
          <Sheet>
            <SheetTrigger render={<Button variant="ghost" size="icon" className="md:hidden" aria-label="打开导航" />}>
              <Menu aria-hidden="true" />
            </SheetTrigger>
            <SheetContent side="left" className="w-[280px] p-0">
              <SheetHeader className="border-b border-border px-4 py-4 text-left">
                <SheetTitle>Project Intel</SheetTitle>
                <SheetDescription>私人 AI 项目情报工作台</SheetDescription>
              </SheetHeader>
              <Navigation active={active} />
            </SheetContent>
          </Sheet>
          <div className="ml-3 flex items-center gap-2 md:hidden">
            <Radar className="size-4 text-primary" aria-hidden="true" />
            <span className="text-sm font-semibold">Project Intel</span>
          </div>
          <div className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
            <span className="size-1.5 rounded-full bg-muted-foreground/60" aria-hidden="true" />
            私人工作台
          </div>
        </header>
        <div className="pb-16 md:pb-0">{children}</div>
      </div>
      <MobileNavigation active={active} />
    </div>
  );
}
