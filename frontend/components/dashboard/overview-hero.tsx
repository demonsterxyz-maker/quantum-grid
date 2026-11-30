import Link from 'next/link'
import { ArrowUpRight, ClipboardList, ScanSearch } from 'lucide-react'
import { buttonStyles } from './primitives'

export function OverviewHero() {
  return (
    <section aria-labelledby="overview-title" className="panel @container relative overflow-hidden">
      <div className="grid-backdrop pointer-events-none absolute inset-0 [mask-image:radial-gradient(ellipse_at_top_right,black,transparent_65%)]" aria-hidden="true" />
      <div className="pointer-events-none absolute -right-24 -top-32 size-96 rounded-full bg-cyan/10 blur-3xl" aria-hidden="true" />

      <div className="relative flex flex-col gap-6 p-5 sm:flex-row sm:items-end sm:justify-between sm:p-6 lg:p-8">
        <div className="min-w-0">
          <p className="font-mono text-[10px] font-medium uppercase tracking-[0.16em] text-cyan">Overview</p>
          <h2 id="overview-title" className="mt-2 text-balance text-2xl font-semibold leading-tight tracking-tight text-foreground @3xl:text-[28px]">
            Supply chain overview
          </h2>
          <p className="mt-2 text-sm text-muted-foreground">
            Supplier, order, inventory, and persisted recovery records.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          <Link href="/investigations" className={buttonStyles({ variant: 'primary', size: 'md' })}>
            <ScanSearch className="size-4" aria-hidden="true" />
            Investigations
            <ArrowUpRight className="size-3.5" aria-hidden="true" />
          </Link>
          <Link href="/recovery-plans" className={buttonStyles({ variant: 'ghost', size: 'md', className: 'text-foreground' })}>
            <ClipboardList className="size-4" aria-hidden="true" />
            Recovery plans
          </Link>
        </div>
      </div>
    </section>
  )
}
