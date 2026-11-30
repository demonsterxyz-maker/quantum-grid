'use client'

import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { KeyRound } from 'lucide-react'
import { AppShell } from './app-shell'
import { QuantumGridMark, buttonStyles } from './primitives'

type SessionState = 'checking' | 'signed-in' | 'signed-out' | 'unavailable'

export function AccessGate({ children }: { children: React.ReactNode }) {
  const [sessionState, setSessionState] = useState<SessionState>('checking')
  const [token, setToken] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const checkSession = useCallback(async () => {
    try {
      const response = await fetch('/api/auth/session', { cache: 'no-store' })
      if (response.status === 503) {
        setSessionState('unavailable')
        setError('API access is not configured for this deployment.')
        return
      }
      if (!response.ok) throw new Error('Session check failed.')

      const payload: unknown = await response.json()
      if (
        typeof payload !== 'object' ||
        payload === null ||
        !('authenticated' in payload) ||
        typeof payload.authenticated !== 'boolean'
      ) {
        throw new Error('Unexpected session response.')
      }

      setSessionState(payload.authenticated ? 'signed-in' : 'signed-out')
      setError('')
    } catch {
      setSessionState('unavailable')
      setError('Unable to verify access. Try again.')
    }
  }, [])

  useEffect(() => {
    void checkSession()
  }, [checkSession])

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitting(true)
    setError('')

    try {
      const response = await fetch('/api/auth/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token }),
      })
      if (response.status === 401) {
        setError('The access token is invalid.')
        return
      }
      if (response.status === 503) {
        setSessionState('unavailable')
        setError('API access is not configured for this deployment.')
        return
      }
      if (!response.ok) throw new Error('Sign-in failed.')

      setSessionState('signed-in')
    } catch {
      setError('Sign-in could not be completed. Try again.')
    } finally {
      setToken('')
      setSubmitting(false)
    }
  }

  async function signOut() {
    try {
      const response = await fetch('/api/auth/session', { method: 'DELETE' })
      if (!response.ok) throw new Error('Sign-out failed.')
      setSessionState('signed-out')
    } catch {
      setError('Sign-out could not be completed. Try again.')
    }
  }

  if (sessionState === 'signed-in') {
    return (
      <AppShell onSignOut={signOut}>
        {children}
        {error ? (
          <p role="alert" className="fixed bottom-4 right-4 z-50 rounded-md border border-critical/30 bg-panel px-4 py-3 text-sm text-critical">
            {error}
          </p>
        ) : null}
      </AppShell>
    )
  }

  return (
    <main className="grid min-h-dvh place-items-center bg-background px-4 py-10">
      <section className="panel grid-backdrop w-full max-w-md p-6 sm:p-8">
        <div className="flex items-center gap-3">
          <QuantumGridMark className="size-9" />
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-cyan">
              Quantum Grid
            </p>
            <h1 className="mt-1 text-lg font-semibold tracking-tight text-foreground">
              Secure access
            </h1>
          </div>
        </div>

        {sessionState === 'checking' ? (
          <p role="status" className="mt-8 text-sm text-muted-foreground">
            Checking access…
          </p>
        ) : (
          <form onSubmit={signIn} className="mt-8 space-y-4">
            <div className="space-y-2">
              <label htmlFor="access-token" className="text-sm font-medium text-foreground">
                Access token
              </label>
              <input
                id="access-token"
                type="password"
                autoComplete="current-password"
                required
                value={token}
                onChange={(event) => setToken(event.target.value)}
                className="h-10 w-full rounded-md border border-hairline bg-background px-3 text-sm text-foreground outline-none focus-visible:ring-2 focus-visible:ring-cyan"
              />
            </div>
            {error ? (
              <p role="alert" className="text-sm text-critical">
                {error}
              </p>
            ) : null}
            <button
              type="submit"
              disabled={submitting || sessionState === 'unavailable'}
              className={buttonStyles({
                variant: 'primary',
                size: 'md',
                className: 'w-full',
              })}
            >
              <KeyRound className="size-4" aria-hidden="true" />
              {submitting ? 'Verifying…' : 'Continue'}
            </button>
            {sessionState === 'unavailable' ? (
              <button
                type="button"
                onClick={() => void checkSession()}
                className={buttonStyles({ variant: 'ghost', size: 'md', className: 'w-full' })}
              >
                Retry
              </button>
            ) : null}
          </form>
        )}
      </section>
    </main>
  )
}
