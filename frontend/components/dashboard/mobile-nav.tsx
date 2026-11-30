'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { cn } from '@/lib/utils'
import { isActivePath, navItems } from '@/lib/navigation'

export function MobileNav() {
  const pathname = usePathname()

  return (
    <nav aria-label="Primary" className="sticky top-16 z-10 border-b border-hairline bg-background/85 backdrop-blur-md md:hidden">
      <ul className="flex gap-1 overflow-x-auto px-4 py-2 [scrollbar-width:none] sm:px-6">
        {navItems.map((item) => {
          const isActive = isActivePath(pathname, item.href)
          const Icon = item.icon
          return (
            <li key={item.href} className="shrink-0">
              <Link
                href={item.href}
                aria-current={isActive ? 'page' : undefined}
                className={cn(
                  'flex h-8 items-center gap-2 rounded-md px-3 text-xs font-medium whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan',
                  isActive
                    ? 'bg-cyan/[0.1] text-foreground'
                    : 'text-muted-foreground hover:bg-white/[0.04] hover:text-foreground active:bg-white/[0.07]',
                )}
              >
                <Icon className={cn('size-3.5', isActive ? 'text-cyan' : 'text-subtle')} aria-hidden="true" />
                {item.label}
              </Link>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
