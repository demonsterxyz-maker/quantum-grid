import { OverviewHero } from '@/components/dashboard/overview-hero'
import { MetricCards } from '@/components/dashboard/metric-cards'
import { LiveOverviewRecords } from '@/components/dashboard/live-overview-records'

export default function OverviewPage() {
  return (
    <>
      <OverviewHero />
      <MetricCards />
      <LiveOverviewRecords />
    </>
  )
}
