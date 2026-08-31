const ALLOWED_METHODS = new Set(['GET', 'POST', 'PATCH']);

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  if (!ALLOWED_METHODS.has(request.method)) {
    return Response.json({ detail: 'Method not allowed' }, { status: 405 });
  }
  const apiBaseUrl = process.env.API_BASE_URL?.replace(/\/$/, '');
  if (!apiBaseUrl) {
    return Response.json({ detail: 'Backend is not configured' }, { status: 503 });
  }
  const { path } = await context.params;
  if (path.some((segment) => !segment || segment === '.' || segment === '..')) {
    return Response.json({ detail: 'Invalid proxy path' }, { status: 400 });
  }
  const targetPath = `/${path.join('/')}`;
  // 工作台代理只允许业务 API，不代理 Telegram webhook、健康检查或任意网址。
  if (!targetPath.startsWith('/api/v1/') || targetPath === '/api/v1/telegram/webhook') {
    return Response.json({ detail: 'Path is not available through this proxy' }, { status: 404 });
  }

  const incoming = new URL(request.url);
  const target = `${apiBaseUrl}${targetPath}${incoming.search}`;
  const headers = new Headers({ Accept: 'application/json' });
  const contentType = request.headers.get('content-type');
  if (contentType) headers.set('Content-Type', contentType);
  if (process.env.API_ACCESS_TOKEN) {
    headers.set('Authorization', `Bearer ${process.env.API_ACCESS_TOKEN}`);
  }
  const body = request.method === 'GET' ? undefined : await request.arrayBuffer();
  try {
    const response = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: 'no-store',
      signal: AbortSignal.timeout(15_000),
    });
    return new Response(response.body, {
      status: response.status,
      headers: { 'Content-Type': response.headers.get('content-type') ?? 'application/json' },
    });
  } catch {
    return Response.json({ detail: 'Backend is temporarily unavailable' }, { status: 502 });
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
