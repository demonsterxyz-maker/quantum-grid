'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { cn } from '@/lib/utils'
import { isActivePath, navItems } from '@/lib/navigation'
import { QuantumGridMark } from './primitives'

const focusRing =
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan focus-visible:ring-offset-2 focus-visible:ring-offset-[#0A1120]'

export function Sidebar() {
  const pathname = usePathname()

  return (
    <aside className="sticky top-0 hidden h-dvh w-[72px] shrink-0 flex-col border-r border-hairline bg-[#0A1120] md:flex xl:w-64">
      <Link
        href="/"
        className={cn('flex h-16 shrink-0 items-center justify-center gap-3 border-b border-hairline px-5 xl:justify-start', focusRing)}
        aria-label="Quantum Grid home"
      >
        <QuantumGridMark className="size-8 shrink-0" />
        <span className="hidden min-w-0 leading-none xl:block">
          <span className="block text-[13px] font-semibold tracking-[0.18em] text-foreground">QUANTUM GRID</span>
          <span className="mt-1 block font-mono text-[10px] tracking-wide text-subtle">Supply Intelligence</span>
        </span>
      </Link>

      <nav aria-label="Primary" className="flex-1 overflow-y-auto px-3 pt-5 xl:px-4">
        <p className="mb-2 hidden px-3 font-mono text-[10px] uppercase tracking-[0.16em] text-subtle xl:block">Operations</p>
        <ul className="flex flex-col gap-1">
          {navItems.map((item) => {
            const isActive = isActivePath(pathname, item.href)
            const Icon = item.icon
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  aria-current={isActive ? 'page' : undefined}
                  title={item.label}
                  className={cn(
                    'group relative flex h-9 w-full items-center justify-center gap-3 rounded-md px-3 text-[13px] font-medium transition-colors xl:justify-start',
                    focusRing,
                    isActive
                      ? 'bg-cyan/[0.08] text-foreground'
                      : 'text-muted-foreground hover:bg-white/[0.04] hover:text-foreground active:bg-white/[0.07]',
                  )}
                >
                  {isActive ? (
                    <span
                      aria-hidden="true"
                      className="absolute inset-y-1.5 -left-3 w-[2px] rounded-r bg-cyan shadow-[0_0_12px_rgba(34,211,238,0.7)] xl:-left-4"
                    />
                  ) : null}
                  <Icon
                    className={cn('size-4 shrink-0', isActive ? 'text-cyan' : 'text-subtle group-hover:text-muted-foreground')}
                    aria-hidden="true"
                  />
                  <span className="hidden min-w-0 flex-1 truncate text-left xl:block">{item.label}</span>
                </Link>
              </li>
            )
          })}
        </ul>
      </nav>

    </aside>
  )
}
