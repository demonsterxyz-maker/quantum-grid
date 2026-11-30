import type { Metadata } from 'next'
import { PageIntro } from '@/components/dashboard/primitives'
import { LiveManagement } from '@/components/dashboard/live-management'

export const metadata: Metadata = { title: 'Management' }

export default function ManagementPage() {
  return (
    <>
      <PageIntro
        eyebrow="Management"
        title="Management"
        description="Manage supplier, inventory, and order records."
      />
      <LiveManagement />
    </>
  )
}
