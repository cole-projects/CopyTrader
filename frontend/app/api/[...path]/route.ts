import type { NextRequest } from "next/server";

const HOP_BY_HOP = ["connection", "content-length", "host", "authorization", "transfer-encoding"];

async function forward(request: NextRequest, ctx: RouteContext<"/api/[...path]">) {
  const target = process.env.API_INTERNAL_URL;
  if (!target) {
    return Response.json({ status: "error", message: "API_INTERNAL_URL is not set" }, { status: 500 });
  }
  const { path } = await ctx.params;
  const url = `${target.replace(/\/$/, "")}/api/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;

  const headers = new Headers(request.headers);
  for (const name of HOP_BY_HOP) headers.delete(name);

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const body = hasBody ? await request.arrayBuffer() : undefined;
  const upstream = await fetch(url, {
    method: request.method,
    headers,
    body,
    cache: "no-store",
    redirect: "follow",
  });

  const responseHeaders = new Headers(upstream.headers);
  responseHeaders.delete("content-encoding");
  responseHeaders.delete("content-length");
  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
export const PATCH = forward;
export const DELETE = forward;
