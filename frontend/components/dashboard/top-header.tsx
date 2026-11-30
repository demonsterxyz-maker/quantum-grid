'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useEffect, useState } from 'react'
import { LogOut } from 'lucide-react'
import { cn } from '@/lib/utils'
import { titleForPath } from '@/lib/navigation'
import { buttonStyles, QuantumGridMark, StatusDot } from './primitives'

type HealthStatus = 'checking' | 'connected' | 'disconnected'

function isHealthyResponse(value: unknown): value is { status: 'healthy' } {
  return typeof value === 'object' && value !== null && 'status' in value && value.status === 'healthy'
}

export function TopHeader({ onSignOut }: { onSignOut: () => void }) {
  const pathname = usePathname()
  const title = titleForPath(pathname)
  const [healthStatus, setHealthStatus] = useState<HealthStatus>('checking')
  const connected = healthStatus === 'connected'
  const checking = healthStatus === 'checking'

  useEffect(() => {
    let active = true
    let timer: number | undefined
    let controller: AbortController | undefined

    const checkHealth = async () => {
      setHealthStatus('checking')
      const requestController = new AbortController()
      controller = requestController

      try {
        const response = await fetch('/health', {
          cache: 'no-store',
          signal: requestController.signal,
        })
        if (!response.ok) {
          if (active) setHealthStatus('disconnected')
          return
        }

        const payload: unknown = await response.json()
        if (active) {
          setHealthStatus(isHealthyResponse(payload) ? 'connected' : 'disconnected')
        }
      } catch {
        if (active) setHealthStatus('disconnected')
      } finally {
        if (active) timer = window.setTimeout(checkHealth, 30_000)
      }
    }

    void checkHealth()
    return () => {
      active = false
      if (timer !== undefined) window.clearTimeout(timer)
      controller?.abort()
    }
  }, [])

  return (
    <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-hairline bg-background/85 px-4 backdrop-blur-md sm:px-6 lg:gap-4 lg:px-8">
      <Link href="/" aria-label="Quantum Grid home" className="shrink-0 md:hidden">
        <QuantumGridMark className="size-7" />
      </Link>
      <div className="min-w-0 flex-1">
        <nav aria-label="Breadcrumb" className="hidden truncate font-mono text-[10px] uppercase tracking-[0.16em] text-subtle sm:block">
          Operations <span className="px-1 text-hairline">/</span> {title}
        </nav>
        <h1 className="truncate text-[15px] font-semibold tracking-tight text-foreground">{title}</h1>
      </div>

      <div
        role="status"
        aria-label="Backend status"
        className={cn(
          'flex shrink-0 items-center gap-2 rounded-md border px-2.5 py-1.5',
          connected ? 'border-success/20 bg-success/[0.06]' : 'border-hairline bg-panel/60',
        )}
        title={
          connected
            ? 'Backend connected'
            : checking
              ? 'Checking backend health'
              : 'Backend not connected'
        }
      >
        <StatusDot color={connected ? 'var(--success)' : 'var(--warning)'} pulse={connected || checking} />
        <span className={cn('whitespace-nowrap text-[11px] font-medium', connected ? 'text-success' : 'text-muted-foreground')}>
          {connected ? 'Connected' : checking ? 'Checking' : 'Disconnected'}
        </span>
      </div>
      <button
        type="button"
        onClick={onSignOut}
        aria-label="Sign out"
        title="Sign out"
        className={buttonStyles({ variant: 'ghost', size: 'sm', className: 'h-8 px-2' })}
      >
        <LogOut className="size-4" aria-hidden="true" />
      </button>
    </header>
  )
}
