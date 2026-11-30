import type { Metadata } from 'next'
import { PageIntro } from '@/components/dashboard/primitives'
import { InvestigationWorkspace } from '@/components/dashboard/investigation-workspace'

export const metadata: Metadata = { title: 'Investigations' }

export default function InvestigationsPage() {
  return (
    <>
      <PageIntro
        eyebrow="Investigations"
        title="Investigations"
        description="Review saved supplier-disruption analyses or analyze a supplier."
      />
      <InvestigationWorkspace />
    </>
  )
}
