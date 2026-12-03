import { NextRequest, NextResponse } from "next/server";

// Cheap cookie-presence check for fast redirects — NOT the real auth
// boundary (System Architecture §5). The actual verification (does this
// token resolve to a live, unexpired Session row) happens in Java, on
// every request the frontend forwards it to.
const SESSION_COOKIE = "session";
const PUBLIC_PATHS = ["/login", "/register"];

// Vouches to the backend that this request really came through our /api
// proxy, so it may believe the client IP in X-Forwarded-For (which Vercel
// sets itself) for per-IP rate limits — backend-python's TRUSTED_PROXY_SECRET
// must hold the same value. Server-only: never NEXT_PUBLIC_.
const PROXY_SECRET = process.env.BACKEND_PROXY_SECRET;
const PROXY_SECRET_HEADER = "x-frontend-proxy-secret";

export function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;

  if (pathname.startsWith("/api/")) {
    if (!PROXY_SECRET) return NextResponse.next();
    const headers = new Headers(req.headers);
    headers.set(PROXY_SECRET_HEADER, PROXY_SECRET);
    return NextResponse.next({ request: { headers } });
  }

  const isPublic =
    PUBLIC_PATHS.includes(pathname) ||
    pathname.startsWith("/_next") ||
    // Proxied to the backend (next.config.ts rewrites), which does its own
    // auth — redirecting here would break login/register themselves.
    pathname.startsWith("/api/") ||
    pathname.includes(".");

  if (isPublic) return NextResponse.next();

  const hasSessionCookie = Boolean(req.cookies.get(SESSION_COOKIE)?.value);

  if (!hasSessionCookie) {
    return NextResponse.redirect(new URL("/login", req.url));
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next|.*\\..*).*)"],
};
