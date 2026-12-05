// The client's waiting for jobs, and the main process's guard of the service's address (src/main/service-proxy.ts).

import { createServer, type IncomingHttpHeaders } from 'node:http';
import type { AddressInfo } from 'node:net';
import { describe, expect, it } from 'vitest';
import { dialogName, loopbackBase, routeUrl, serviceFetch } from '../src/main/service-proxy';
import { safeFileName, Service, type Transport } from '../src/shared/service';
import type { Job } from '../src/shared/stage';

const running: Job = { id: 'j1', what: 'read 1 staves again', pages: ['0001'], state: 'running', progress: null, result: null, error: null };
const forever: Transport = async () => ({ status: 200, type: 'application/json', body: new TextEncoder().encode(JSON.stringify(running)).buffer as ArrayBuffer });

describe('waiting for a job', () => {
  it('stops when the person stops waiting', async () => {
    const stop = new AbortController();
    setTimeout(() => stop.abort(), 50);
    await expect(new Service('http://127.0.0.1:1', forever).wait(running, { signal: stop.signal })).rejects.toThrow('Stopped waiting for: read 1 staves again');
  });

  it('stops at its deadline', async () => {
    await expect(new Service('http://127.0.0.1:1', forever).wait(running, {}, Date.now() - 1)).rejects.toThrow('Still running after');
  });
});

describe('the address of the service in the Electron app', () => {
  it('accepts this computer only', () => {
    expect(loopbackBase('http://127.0.0.1:8765')).toBe('http://127.0.0.1:8765');
    expect(loopbackBase('http://localhost:9000/')).toBe('http://localhost:9000');
    for (const bad of ['http://example.com:8765', 'https://127.0.0.1:8765', 'http://127.0.0.1:8765/x', 'file:///etc', 'http://user@127.0.0.1:1', 'nonsense']) {
      expect(() => loopbackBase(bad)).toThrow();
    }
  });

  it('accepts routes of the service only', () => {
    expect(routeUrl('http://127.0.0.1:8765', '/pages/0001/layout?reread=false').href).toBe('http://127.0.0.1:8765/pages/0001/layout?reread=false');
    for (const bad of ['//example.com/x', 'http://example.com/', 'pages', '/\\\\example.com']) expect(() => routeUrl('http://127.0.0.1:8765', bad)).toThrow();
  });

  it('sends no Origin header and follows no redirect', async () => {
    let headers: IncomingHttpHeaders = {};
    const server = createServer((req, res) => {
      headers = req.headers;
      if (req.url === '/away') res.writeHead(302, { location: 'http://example.com/' }).end();
      else res.writeHead(200, { 'content-type': 'application/json' }).end('{}');
    });
    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
    const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
    try {
      expect((await serviceFetch(base, { method: 'GET', path: '/project' })).status).toBe(200);
      expect(headers.origin).toBeUndefined();
      expect(headers.host).toBe(base.slice('http://'.length));
      await expect(serviceFetch(base, { method: 'GET', path: '/away' })).rejects.toThrow('redirect');
    } finally {
      server.close();
    }
  });

  it('suggests a bare, safe file name for the export', () => {
    expect(safeFileName('../../Quartet: No. 1/2 *draft*', 'musicxml')).toBe('Quartet- No. 1-2 -draft.musicxml');
    expect(safeFileName('...', 'musicxml')).toBe('score.musicxml');
    expect(dialogName('../../etc/passwd')).toBe('passwd');
  });
});
