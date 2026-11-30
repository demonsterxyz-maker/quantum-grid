/** @type {import('next').NextConfig} */
const backendApiUrl = (
  process.env.BACKEND_API_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

const nextConfig = {
  async rewrites() {
    return [
      {
        source: '/health',
        destination: `${backendApiUrl}/health`,
      },
    ]
  },
  images: {
    unoptimized: true,
  },
}

export default nextConfig
