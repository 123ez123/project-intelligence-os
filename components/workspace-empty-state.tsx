import type { LucideIcon } from 'lucide-react';
import Link from 'next/link';

import { buttonVariants } from '@/components/ui/button';
import { cn } from '@/lib/utils';

type WorkspaceEmptyStateProps = {
  icon: LucideIcon;
  title: string;
  description: string;
  action?: {
    href: string;
    label: string;
  };
  variant?: 'neutral' | 'warning' | 'error';
};

const variantClasses = {
  neutral: {
    container: 'border-border bg-card',
    icon: 'text-muted-foreground',
  },
  warning: {
    container: 'border-amber-400/20 bg-amber-400/[0.04]',
    icon: 'text-amber-300',
  },
  error: {
    container: 'border-red-400/20 bg-red-400/[0.04]',
    icon: 'text-red-300',
  },
} as const;

/**
 * 工作台统一空状态：只说明当前缺的那一步，最多提供一个下一步入口。
 * 这里不放演示数据，避免用户把“没有真实结果”误解为系统已经完成了工作。
 */
export function WorkspaceEmptyState({
  icon: Icon,
  title,
  description,
  action,
  variant = 'neutral',
}: WorkspaceEmptyStateProps) {
  const styles = variantClasses[variant];
  return (
    <section
      className={cn('rounded-lg border px-5 py-9 text-center', styles.container)}
      role={variant === 'error' || variant === 'warning' ? 'alert' : undefined}
    >
      <Icon className={cn('mx-auto mb-3 size-5', styles.icon)} aria-hidden="true" />
      <h2 className="text-sm font-medium">{title}</h2>
      <p className="mx-auto mt-1 max-w-md text-xs leading-5 text-muted-foreground">{description}</p>
      {action ? (
        <Link href={action.href} className={cn(buttonVariants(), 'mt-5')}>
          {action.label}
        </Link>
      ) : null}
    </section>
  );
}
