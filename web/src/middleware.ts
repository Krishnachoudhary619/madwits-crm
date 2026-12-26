import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { TOKEN_COOKIE } from "@/lib/auth/cookies";

const BASE_PATH = "/crm";
const PUBLIC_PATHS = ["/login", "/backup-status"];

export function middleware(request: NextRequest) {
  const token = request.cookies.get(TOKEN_COOKIE)?.value;
  const pathname = request.nextUrl.pathname;

  const appPath = pathname.startsWith(BASE_PATH)
    ? pathname.slice(BASE_PATH.length) || "/"
    : pathname;

  const isPublic = PUBLIC_PATHS.some(
    (path) => appPath === path || appPath.startsWith(path + "/"),
  );

  if (!token && !isPublic) {
    const login = new URL(BASE_PATH + "/login", request.url);
    login.searchParams.set("next", pathname);
    return NextResponse.redirect(login);
  }

  if (token && isPublic && !appPath.startsWith("/login")) {
    return NextResponse.redirect(
      new URL(BASE_PATH + "/dashboard", request.url),
    );
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|api/|monitoring|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico)$).*)",
  ],
};
