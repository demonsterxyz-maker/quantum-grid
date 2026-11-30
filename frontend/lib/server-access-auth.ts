import 'server-only'

import { timingSafeEqual } from 'node:crypto'

export const ACCESS_SESSION_COOKIE = 'quantum_grid_access'

export function matchesAccessToken(
  candidate: string | undefined,
  expected: string | undefined,
): boolean {
  if (!candidate || !expected) return false

  const candidateBytes = Buffer.from(candidate, 'utf8')
  const expectedBytes = Buffer.from(expected, 'utf8')
  return (
    candidateBytes.length === expectedBytes.length &&
    timingSafeEqual(candidateBytes, expectedBytes)
  )
}
