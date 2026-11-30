import type { Metadata } from 'next'
import { PageIntro } from '@/components/dashboard/primitives'
import { LiveNetwork } from '@/components/dashboard/live-network'

export const metadata: Metadata = { title: 'Supply Chain Network' }

export default function NetworkPage() {
  return (
    <>
      <PageIntro
        eyebrow="Operations"
        title="Supply Chain Network"
        description="Explore recorded supplier, product, order, and inventory relationships."
      />
      <LiveNetwork />
    </>
  )
}
