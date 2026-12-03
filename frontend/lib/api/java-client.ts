import { cookies, headers as requestHeaders } from "next/headers";

const JAVA_API_URL = process.env.JAVA_API_URL ?? "http://localhost:8080";

// See middleware.ts: lets the backend believe the X-Forwarded-For we pass on.
const PROXY_SECRET = process.env.BACKEND_PROXY_SECRET;
const PROXY_SECRET_HEADER = "x-frontend-proxy-secret";

/**
 * Server-side fetch to the Java backend — for Server Components and Route
 * Handlers. Unlike same-origin API routes, a cross-service call from
 * Next.js's own server doesn't automatically carry the browser's cookie,
 * so it's read explicitly and forwarded (System Architecture §5, step 5a-5b).
 * With BACKEND_PROXY_SECRET set it also forwards the visitor's IP (Vercel
 * sets X-Forwarded-For on the incoming request), so per-IP rate limits key
 * on the visitor rather than on the shared IP of the server making this call.
 */
export async function javaFetch(path: string, init?: RequestInit): Promise<Response> {
  const cookieStore = await cookies();
  const cookieHeader = cookieStore
    .getAll()
    .map((c) => `${c.name}=${c.value}`)
    .join("; ");

  let proxyHeaders: Record<string, string> = {};
  if (PROXY_SECRET) {
    const visitorIp = (await requestHeaders()).get("x-forwarded-for")?.split(",")[0]?.trim();
    proxyHeaders = { [PROXY_SECRET_HEADER]: PROXY_SECRET, ...(visitorIp ? { "X-Forwarded-For": visitorIp } : {}) };
  }

  return fetch(`${JAVA_API_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.headers ?? {}),
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
      ...proxyHeaders,
    },
    cache: "no-store",
  });
}

export { JAVA_API_URL };
