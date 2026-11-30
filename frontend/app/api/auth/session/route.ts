import { NextRequest, NextResponse } from 'next/server'
import {
  ACCESS_SESSION_COOKIE,
  matchesAccessToken,
} from '@/lib/server-access-auth'

export const dynamic = 'force-dynamic'

const cookieOptions = {
  httpOnly: true,
  secure: process.env.NODE_ENV === 'production',
  sameSite: 'strict' as const,
  path: '/',
  maxAge: 8 * 60 * 60,
}

function accessNotConfigured() {
  return NextResponse.json(
    { detail: 'API access is not configured.' },
    { status: 503, headers: { 'Cache-Control': 'no-store' } },
  )
}

export async function GET(request: NextRequest) {
  const expectedToken = process.env.API_ACCESS_TOKEN
  if (!expectedToken) return accessNotConfigured()

  return NextResponse.json(
    {
      authenticated: matchesAccessToken(
        request.cookies.get(ACCESS_SESSION_COOKIE)?.value,
        expectedToken,
      ),
    },
    { headers: { 'Cache-Control': 'no-store' } },
  )
}

export async function POST(request: NextRequest) {
  const expectedToken = process.env.API_ACCESS_TOKEN
  if (!expectedToken) return accessNotConfigured()

  let payload: unknown
  try {
    payload = await request.json()
  } catch {
    return NextResponse.json(
      { detail: 'Invalid access token.' },
      { status: 401, headers: { 'Cache-Control': 'no-store' } },
    )
  }

  const suppliedToken =
    typeof payload === 'object' &&
    payload !== null &&
    'token' in payload &&
    typeof payload.token === 'string'
      ? payload.token
      : undefined

  if (!matchesAccessToken(suppliedToken, expectedToken)) {
    return NextResponse.json(
      { detail: 'Invalid access token.' },
      { status: 401, headers: { 'Cache-Control': 'no-store' } },
    )
  }

  const response = new NextResponse(null, {
    status: 204,
    headers: { 'Cache-Control': 'no-store' },
  })
  response.cookies.set(ACCESS_SESSION_COOKIE, expectedToken, cookieOptions)
  return response
}

export async function DELETE() {
  const response = new NextResponse(null, {
    status: 204,
    headers: { 'Cache-Control': 'no-store' },
  })
  response.cookies.set(ACCESS_SESSION_COOKIE, '', {
    ...cookieOptions,
    maxAge: 0,
  })
  return response
}
