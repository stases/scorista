// The main process's side of the editor's service requests. The window names an address once and the main process
// keeps it only when it is this computer's (loopback) HTTP; every request then names a route of that service, and
// an answer that redirects elsewhere is refused. Requests go out through Node's fetch (undici), which sends no
// `Origin` header, as the service expects of the app (docs/editor/service.md, "Who may call"). Kept free of Electron
// so that the tests can run it.

import path from 'node:path';
import type { ServiceRequest, ServiceResponse } from '../shared/service';

const LOOPBACK = new Set(['127.0.0.1', 'localhost', '[::1]']);

/** The address of a service on this computer, as `http://host:port`; throws for anything else. */
export function loopbackBase(address: string): string {
  let url: URL;
  try {
    url = new URL(address);
  } catch {
    throw new Error(`Not an address: ${address}`);
  }
  if (url.protocol !== 'http:' || !LOOPBACK.has(url.hostname) || url.username || url.password
    || (url.pathname !== '/' && url.pathname !== '') || url.search || url.hash) {
    throw new Error(`The service must be on this computer (http://127.0.0.1:<port>): ${address}`);
  }
  return url.origin;
}

/** The URL of a route of the service; throws for anything that would leave it. */
export function routeUrl(base: string, route: string): URL {
  if (!/^\/(?!\/)/.test(route) || route.includes('\\')) throw new Error(`Not a route of the service: ${route}`);
  const url = new URL(route, base);
  if (url.origin !== base) throw new Error(`Not a route of the service: ${route}`);
  return url;
}

/** One request to the service at `base`; a redirect is an error, never followed. */
export async function serviceFetch(base: string, r: ServiceRequest, fetchImpl: typeof fetch = fetch): Promise<ServiceResponse> {
  if (!['GET', 'PUT', 'POST'].includes(r.method)) throw new Error(`Not a service request: ${r.method}`);
  const response = await fetchImpl(routeUrl(base, r.path), {
    method: r.method, body: r.body, headers: r.type ? { 'content-type': r.type } : undefined, redirect: 'manual',
  });
  if (response.status >= 300 && response.status < 400) throw new Error('The service answered with a redirect; it is not followed');
  return { status: response.status, type: response.headers.get('content-type') ?? '', body: await response.arrayBuffer() };
}

/** The suggested file of the save dialog: a bare file name, never a path. */
export const dialogName = (name: string) => path.basename(name).replace(/[^\w .-]+/g, '-') || 'score.musicxml';
