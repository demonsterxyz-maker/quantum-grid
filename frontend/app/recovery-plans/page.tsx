import type { Metadata } from 'next'
import { PageIntro } from '@/components/dashboard/primitives'
import { LiveRecoveryPlans } from '@/components/dashboard/live-recovery-plans'

export const metadata: Metadata = { title: 'Recovery Plans' }

export default function RecoveryPlansPage() {
  return (
    <>
      <PageIntro
        eyebrow="Recovery"
        title="Recovery Plans"
        description="Review saved recommendations, allocations, and delivery feasibility. Plans are advisory only."
      />
      <LiveRecoveryPlans />
    </>
  )
}
