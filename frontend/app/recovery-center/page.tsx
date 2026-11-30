import type { Metadata } from 'next'
import { PageIntro } from '@/components/dashboard/primitives'
import { LiveRecoveryCenter } from '@/components/dashboard/live-recovery-center'

export const metadata: Metadata = { title: 'Recovery Center' }

export default function RecoveryCenterPage() {
  return (
    <>
      <PageIntro
        eyebrow="Recovery"
        title="Recovery Center"
        description="Run advisory analysis and review persisted recommendations, risks, and feasibility evidence."
      />
      <LiveRecoveryCenter />
    </>
  )
}
