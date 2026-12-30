/** @type {import('next').NextConfig} */
const nextConfig = {
  output: process.env.DISABLE_STANDALONE ? undefined : 'standalone',
  reactStrictMode: true,
  poweredByHeader: false,
  allowedDevOrigins: ['127.0.0.1', 'localhost'],
  typescript: {
    ignoreBuildErrors: false,
  },
  async redirects() {
    return [
      {
        source: '/substitute',
        destination: '/agent?tab=substitute',
        permanent: false,
      },
    ];
  },
  async rewrites() {
    const rawBackend = (process.env.BACKEND_INTERNAL_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
    const destination = rawBackend.includes(':path*')
      ? rawBackend
      : rawBackend.endsWith('/api')
        ? `${rawBackend}/:path*`
        : `${rawBackend}/api/:path*`;
    return [
      {
        source: '/api/:path*',
        destination,
      },
    ];
  },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          {
            key: 'X-Frame-Options',
            value: 'DENY',
          },
          {
            key: 'X-Content-Type-Options',
            value: 'nosniff',
          },
          {
            key: 'Referrer-Policy',
            value: 'strict-origin-when-cross-origin',
          },
          {
            key: 'Permissions-Policy',
            value: 'camera=(), microphone=(), geolocation=()',
          },
          {
            key: 'Strict-Transport-Security',
            value: 'max-age=31536000; includeSubDomains; preload',
          },
          {
            key: 'Cross-Origin-Opener-Policy',
            value: 'same-origin',
          },
          {
            key: 'Cross-Origin-Resource-Policy',
            value: 'same-origin',
          },
          {
            key: 'Cross-Origin-Embedder-Policy',
            value: 'credentialless',
          },
          {
            key: 'Content-Security-Policy',
            value: [
              "default-src 'self'",
              process.env.NODE_ENV === 'production'
                ? "script-src 'self' 'unsafe-inline'"
                : "script-src 'self' 'unsafe-inline' 'unsafe-eval'",
              "style-src 'self' 'unsafe-inline'",
              "font-src 'self' data:",
              "img-src 'self' data: blob:",
              (() => {
                const origins = ["'self'"];
                const addOrigin = (raw) => {
                  if (!raw) return;
                  try {
                    const u = new URL(raw);
                    if (['http:', 'https:', 'ws:', 'wss:'].includes(u.protocol) && !origins.includes(u.origin)) {
                      origins.push(u.origin);
                    }
                  } catch {
                    // Relative path like /api is already covered by 'self'.
                  }
                };
                if (process.env.NODE_ENV !== 'production') {
                  addOrigin('http://127.0.0.1:8000');
                  addOrigin('ws://127.0.0.1:8000');
                }
                addOrigin(process.env.NEXT_PUBLIC_API_URL);
                addOrigin(process.env.NEXT_PUBLIC_WS_URL);
                return `connect-src ${origins.join(' ')}`;
              })(),
              "object-src 'none'",
              "frame-ancestors 'none'",
              "base-uri 'self'",
              "form-action 'self'",
            ].join('; '),
          },
        ],
      },
    ];
  },
};

module.exports = nextConfig;

