import { NextRequest, NextResponse } from 'next/server'
import {
  ACCESS_SESSION_COOKIE,
  matchesAccessToken,
} from '@/lib/server-access-auth'

export const dynamic = 'force-dynamic'

const backendApiUrl = (
  process.env.BACKEND_API_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

function accessNotConfigured() {
  return NextResponse.json(
    { detail: 'API access is not configured.' },
    { status: 503, headers: { 'Cache-Control': 'no-store' } },
  )
}

function unauthorized() {
  return NextResponse.json(
    { detail: 'Authentication required.' },
    {
      status: 401,
      headers: {
        'Cache-Control': 'no-store',
        'WWW-Authenticate': 'Bearer',
      },
    },
  )
}

async function proxyApiRequest(request: NextRequest) {
  const accessToken = process.env.API_ACCESS_TOKEN
  if (!accessToken) return accessNotConfigured()

  const sessionToken = request.cookies.get(ACCESS_SESSION_COOKIE)?.value
  if (!matchesAccessToken(sessionToken, accessToken)) return unauthorized()

  const origin = request.headers.get('origin')
  if (origin && origin !== request.nextUrl.origin) {
    return NextResponse.json(
      { detail: 'Cross-origin requests are not allowed.' },
      { status: 403, headers: { 'Cache-Control': 'no-store' } },
    )
  }

  const upstreamHeaders = new Headers()
  for (const headerName of ['accept', 'content-type']) {
    const value = request.headers.get(headerName)
    if (value) upstreamHeaders.set(headerName, value)
  }
  upstreamHeaders.set('authorization', `Bearer ${accessToken}`)

  const target = new URL(
    `${request.nextUrl.pathname}${request.nextUrl.search}`,
    backendApiUrl,
  )
  const hasBody = request.method !== 'GET' && request.method !== 'HEAD'
  const upstream = await fetch(target, {
    method: request.method,
    headers: upstreamHeaders,
    body: hasBody ? await request.arrayBuffer() : undefined,
    cache: 'no-store',
    redirect: 'manual',
  })

  const responseHeaders = new Headers()
  for (const headerName of [
    'cache-control',
    'content-type',
    'retry-after',
    'www-authenticate',
  ]) {
    const value = upstream.headers.get(headerName)
    if (value) responseHeaders.set(headerName, value)
  }

  return new NextResponse(
    upstream.status === 204 || upstream.status === 304 ? null : upstream.body,
    {
      status: upstream.status,
      headers: responseHeaders,
    },
  )
}

export const GET = proxyApiRequest
export const POST = proxyApiRequest
export const PATCH = proxyApiRequest
export const DELETE = proxyApiRequest
