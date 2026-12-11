import { proxyApiRequest } from "../../../lib/apiProxy";

// Same-origin `/api/*` proxy to the FastAPI backend (WC-53). Next.js
// rewrites cannot add headers, so the shared API key injection lives in
// this server route handler instead (see `src/lib/apiProxy.ts`). The
// Node.js runtime and `force-dynamic` keep every call streaming and
// uncached; review uploads and long jobs keep the previous 600s budget
// because no short proxy timeout is imposed here.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

interface RouteContext {
  params: Promise<{ path: string[] }>;
}

async function handle(request: Request, context: RouteContext): Promise<Response> {
  const { path } = await context.params;
  return proxyApiRequest(request, path, {
    apiUrl: process.env.RULEBOOK_API_URL,
    apiKey: process.env.RULEBOOK_API_KEY,
  });
}

export const GET = handle;
export const POST = handle;
export const PUT = handle;
export const PATCH = handle;
export const DELETE = handle;
export const HEAD = handle;
export const OPTIONS = handle;
