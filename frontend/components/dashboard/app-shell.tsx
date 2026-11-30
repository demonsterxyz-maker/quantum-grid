import { Info } from 'lucide-react'
import { Sidebar } from './sidebar'
import { TopHeader } from './top-header'
import { MobileNav } from './mobile-nav'

export function AppShell({
  children,
  onSignOut,
}: {
  children: React.ReactNode
  onSignOut: () => void
}) {
  return (
    <div className="flex min-h-dvh">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopHeader onSignOut={onSignOut} />
        <MobileNav />
        <main className="@container mx-auto flex w-full min-w-0 max-w-[1600px] flex-col gap-6 p-4 sm:p-6 lg:p-8">
          <p role="note" className="flex items-center gap-2 text-[11px] text-subtle">
            <Info className="size-3.5 shrink-0" aria-hidden="true" />
            Supplier, inventory, and order records may be seeded by the backend at startup.
          </p>
          {children}
        </main>
      </div>
    </div>
  )
}
