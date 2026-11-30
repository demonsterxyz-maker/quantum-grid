import { cn } from '@/lib/utils'

export function QuantumGridMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" aria-hidden="true" className={className}>
      <rect x="0.5" y="0.5" width="31" height="31" rx="7.5" fill="#0B1424" stroke="#1E3354" />
      <path d="M9 9h14M9 16h14M9 23h14M9 9v14M16 9v14M23 9v14" stroke="#22D3EE" strokeOpacity="0.22" />
      <path d="M9 23 16 16 23 9" stroke="#22D3EE" strokeWidth="1.5" strokeLinecap="round" />
      <circle cx="9" cy="23" r="2" fill="#3B82F6" />
      <circle cx="16" cy="16" r="2.25" fill="#22D3EE" />
      <circle cx="23" cy="9" r="2" fill="#E6EDF7" />
    </svg>
  )
}

type ButtonVariant = 'primary' | 'ghost' | 'danger'
type ButtonSize = 'sm' | 'md'

const buttonBase =
  'inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium select-none transition-[background-color,border-color,color,box-shadow,transform] duration-150 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan focus-visible:ring-offset-2 focus-visible:ring-offset-background active:translate-y-px disabled:pointer-events-none disabled:opacity-50'

const buttonVariants: Record<ButtonVariant, string> = {
  primary:
    'bg-cyan font-semibold text-primary-foreground shadow-[0_0_0_1px_rgba(34,211,238,0.4),0_8px_24px_-10px_rgba(34,211,238,0.6)] hover:bg-[#4ADDF2] hover:shadow-[0_0_0_1px_rgba(34,211,238,0.6),0_10px_28px_-8px_rgba(34,211,238,0.75)] active:bg-[#19B9D3] active:shadow-[0_0_0_1px_rgba(34,211,238,0.5)]',
  ghost:
    'border border-hairline bg-background/40 text-muted-foreground hover:border-cyan/40 hover:bg-cyan/[0.05] hover:text-foreground active:border-cyan/50 active:bg-cyan/[0.1]',
  danger:
    'border border-hairline bg-background/40 text-muted-foreground hover:border-critical/40 hover:bg-critical/[0.06] hover:text-critical active:bg-critical/[0.12]',
}

const buttonSizes: Record<ButtonSize, string> = {
  sm: 'h-7 px-2.5 text-xs',
  md: 'h-9 px-4 text-[13px]',
}

export function buttonStyles({
  variant = 'ghost',
  size = 'sm',
  className,
}: { variant?: ButtonVariant; size?: ButtonSize; className?: string } = {}) {
  return cn(buttonBase, buttonVariants[variant], buttonSizes[size], className)
}

export function Button({
  variant,
  size,
  className,
  ...props
}: React.ComponentProps<'button'> & { variant?: ButtonVariant; size?: ButtonSize }) {
  return <button type="button" className={buttonStyles({ variant, size, className })} {...props} />
}

export function GhostButton(props: React.ComponentProps<'button'>) {
  return <Button variant="ghost" size="sm" {...props} />
}

export function PanelHeader({
  eyebrow,
  title,
  action,
  className,
}: {
  eyebrow?: string
  title: string
  action?: React.ReactNode
  className?: string
}) {
  return (
    <div
      className={cn(
        'flex flex-wrap items-start justify-between gap-x-4 gap-y-3 border-b border-hairline px-5 py-4',
        className,
      )}
    >
      <div className="min-w-0">
        {eyebrow ? (
          <p className="font-mono text-[10px] font-medium uppercase tracking-[0.16em] text-subtle">{eyebrow}</p>
        ) : null}
        <h2 className="mt-1 text-sm font-semibold tracking-tight text-foreground">{title}</h2>
      </div>
      {action ? <div className="flex flex-wrap items-center gap-2">{action}</div> : null}
    </div>
  )
}

export function PageIntro({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow: string
  title: string
  description: string
  action?: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-4 @3xl:flex-row @3xl:items-end @3xl:justify-between">
      <div className="min-w-0 max-w-2xl">
        <p className="font-mono text-[10px] font-medium uppercase tracking-[0.16em] text-cyan">{eyebrow}</p>
        <h2 className="mt-2 text-balance text-2xl font-semibold tracking-tight text-foreground">{title}</h2>
        <p className="mt-2 text-pretty text-sm leading-relaxed text-muted-foreground">{description}</p>
      </div>
      {action ? <div className="flex flex-wrap gap-2">{action}</div> : null}
    </div>
  )
}

export type Stat = { label: string; value: string; tone?: string; caption?: string }

export function StatStrip({ stats, className }: { stats: Stat[]; className?: string }) {
  return (
    <dl
      className={cn(
        'grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-hairline bg-hairline @md:grid-cols-2 @4xl:grid-cols-4',
        className,
      )}
    >
      {stats.map((stat) => (
        <div key={stat.label} className="min-w-0 bg-panel/90 px-5 py-4">
          <dt className="font-mono text-[10px] uppercase tracking-[0.14em] text-subtle">{stat.label}</dt>
          <dd className={cn('mt-1.5 text-xl font-semibold tabular-nums tracking-tight', stat.tone ?? 'text-foreground')}>
            {stat.value}
          </dd>
          {stat.caption ? <dd className="mt-1 text-[11px] leading-snug text-subtle">{stat.caption}</dd> : null}
        </div>
      ))}
    </dl>
  )
}

export function StatusDot({ color, pulse = false }: { color: string; pulse?: boolean }) {
  return (
    <span className="relative inline-flex size-1.5 shrink-0" aria-hidden="true">
      {pulse ? (
        <span className="absolute inset-0 animate-ping rounded-full opacity-60" style={{ backgroundColor: color }} />
      ) : null}
      <span className="relative size-1.5 rounded-full" style={{ backgroundColor: color }} />
    </span>
  )
}
