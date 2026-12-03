import type { NextConfig } from "next";

// Where /api/* is forwarded. In production (Vercel) JAVA_API_URL is the Cloud
// Run backend URL and NEXT_PUBLIC_JAVA_API_URL is the frontend's OWN origin:
// the browser calls /api same-origin and Vercel proxies it, so the backend's
// SameSite=Lax session cookie stays first-party (a direct *.vercel.app ->
// *.run.app call would be cross-site and never carry it). A proxy rule, not a
// local API route — the frontend still has no /api handlers of its own.
const backendUrl = process.env.JAVA_API_URL ?? "http://localhost:8080";

const isDev = process.env.NODE_ENV !== "production";

// The origin client components call (lib/api/public-config.ts) — the
// frontend's own origin in production, the backend's port in local dev.
function originOf(url: string | undefined): string | null {
  try {
    return url ? new URL(url).origin : null;
  } catch {
    return null;
  }
}
const publicApiOrigin = originOf(process.env.NEXT_PUBLIC_JAVA_API_URL ?? "http://localhost:8080");

// Content-Security-Policy. React's escaping is the primary XSS defense (there
// is no dangerouslySetInnerHTML anywhere); this is the second layer: nothing
// loads from a third-party origin (next/font self-hosts the fonts at build
// time), the page can't be framed, and an injected script couldn't send data
// anywhere but our own API. 'unsafe-inline' scripts are required by the App
// Router's inline bootstrap unless every page moves to per-request nonces.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self'${publicApiOrigin ? ` ${publicApiOrigin}` : ""}${isDev ? " ws: wss:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
  ...(isDev ? [] : ["upgrade-insecure-requests"]),
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" },
];

const nextConfig: NextConfig = {
  // Hide the Next.js dev-mode logo/indicator button in the bottom corner
  devIndicators: false,
  // Don't advertise the framework (X-Powered-By: Next.js).
  poweredByHeader: false,
  // No next/image anywhere — turning the optimizer off removes the
  // /_next/image endpoint (and sharp, behind it) as attack surface.
  images: { unoptimized: true },
  async headers() {
    // Every page — but not the /api proxy, whose responses carry the
    // backend's own stricter headers (backend-python/app/main.py).
    return [{ source: "/((?!api/).*)", headers: securityHeaders }];
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
