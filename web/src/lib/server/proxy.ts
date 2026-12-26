import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { apiOrigin, cookieSecure, TOKEN_COOKIE } from "@/lib/auth/cookies";

export async function proxyToBackend(
  request: NextRequest,
  backendPath: string,
  options: { token?: string | null } = {},
): Promise<NextResponse> {
  const token =
    options.token === undefined
      ? (await cookies()).get(TOKEN_COOKIE)?.value
      : options.token;
  const target = new URL(backendPath, `${apiOrigin()}/`);
  target.search = request.nextUrl.search;

  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const backupToken = request.headers.get("x-backup-status-token");
  if (backupToken) headers.set("x-backup-status-token", backupToken);

  const method = request.method.toUpperCase();
  const body =
    method === "GET" || method === "HEAD" ? undefined : await request.arrayBuffer();

  const upstream = await fetch(target, {
    method,
    headers,
    body,
    cache: "no-store",
  });

  if (upstream.status === 204) {
    return new NextResponse(null, { status: 204 });
  }

  const out = new Headers();
  const ct = upstream.headers.get("content-type");
  if (ct) out.set("content-type", ct);
  const attachment = upstream.headers.get("content-disposition");
  if (attachment) {
    out.set("content-disposition", attachment);
    out.set("cache-control", "private, no-store");
    out.set("x-content-type-options", "nosniff");
    const size = upstream.headers.get("content-length");
    if (size && !upstream.headers.has("content-encoding")) out.set("content-length", size);
  }
  const response = new NextResponse(upstream.body, { status: upstream.status, headers: out });
  if (upstream.status === 401) {
    response.cookies.set(TOKEN_COOKIE, "", {
      httpOnly: true,
      sameSite: "lax",
      secure: cookieSecure(),
      path: "/crm",
      maxAge: 0,
    });
  }
  return response;
}
