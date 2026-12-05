// The engine: the reading service as a child process of the app (docs/app/STANDALONE.md). Started at launch with a
// free port and a random token; it prints one line `{"port": N}` when ready, wants the token on every request and exits
// by itself when the app's process is gone (--parent-pid). Only the main process talks to it; the window never sees
// the token. When it dies on its own it is started once more; when it dies again the app says so and offers its log.
// It runs in a process group of its own, so that stopping it also stops whatever it started. Kept free of Electron so
// that the tests can run it.

import { spawn, type ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { EventEmitter } from 'node:events';
import { createWriteStream, existsSync, mkdirSync, type WriteStream } from 'node:fs';
import path from 'node:path';
import type { EngineState } from '../shared/flow';
import type { ServiceRequest, ServiceResponse } from '../shared/service';

export interface EngineCommand {
  command: string;
  args: string[];
  cwd?: string;
  env?: NodeJS.ProcessEnv;
}

export interface EnginePaths {
  /** Folder of the projects (documents). */
  projects: string;
  /** Folder of the models, with manifest.json. */
  models: string;
}

/**
 * The command that starts the engine. In the built app: Resources/engine/bin/scorista-engine (a launcher that execs its
 * Python). From the repository (npm start): the checkout's service with its .venv when SCORISTA_MODELS names a models
 * folder, else the stand-in engine (app/standin/engine.py). All take the same arguments; the engine must be the app's
 * own child (--parent-pid), so nothing stands between them.
 */
export function engineCommand(o: { packaged: boolean; resources: string; repo: string; env: NodeJS.ProcessEnv }, paths: EnginePaths,
  token: string, parentPid: number): EngineCommand {
  const args = ['--project-root', paths.projects, '--models', paths.models, '--port', '0', '--parent-pid', String(parentPid)];
  // The token goes in the environment (the engine reads SCORISTA_TOKEN like --token), which other users cannot see.
  const env = { ...o.env, SCORISTA_TOKEN: token };
  if (o.packaged) return { command: path.join(o.resources, 'engine', 'bin', 'scorista-engine'), args, env };
  const python = path.join(o.repo, '.venv', 'bin', 'python');
  if (o.env.SCORISTA_MODELS) return { command: python, args: ['-m', 'scorista.service', ...args], cwd: o.repo, env };
  return { command: python, args: [path.join(o.repo, 'app', 'standin', 'engine.py'), ...args], cwd: o.repo, env };
}

/** The models folder: Resources/models in the built app, SCORISTA_MODELS from the repository, else the stand-in's. */
export function modelsFolder(o: { packaged: boolean; resources: string; repo: string; env: NodeJS.ProcessEnv }): string {
  if (o.packaged) return path.join(o.resources, 'models');
  return o.env.SCORISTA_MODELS ?? path.join(o.repo, 'app', 'standin', 'models');
}

/** How long the engine may take to say its port. */
const START_MS = 60_000;
/** How long a start waits, once, for the projects to be let go by another engine. */
const IN_USE_WAIT_MS = 2_000;

/** Another engine holds the projects (the engine exits with status 3 and says so). */
class InUse extends Error {}

/** How long it has to exit after SIGTERM before it is killed. */
const STOP_MS = 3_000;

type Launch = (token: string) => EngineCommand;

export class Engine extends EventEmitter {
  private child: ChildProcess | null = null;
  private base: string | null = null;
  private token = '';
  private ready: Promise<void> | null = null;
  /** Deaths on its own since the last start the app asked for. */
  private deaths = 0;
  private stopping = false;
  private log: WriteStream | null = null;
  private logBroken = false;
  /** Restarts and stops one after another. */
  private op: Promise<void> = Promise.resolve();
  state: EngineState = { state: 'starting' };

  constructor(private readonly launch: Launch, readonly logFile: string, private readonly fetchImpl: typeof fetch = fetch) {
    super();
  }

  private setState(state: EngineState) {
    this.state = state;
    this.emit('state', state);
  }

  /** Appends to the process log; a log that cannot be written is given up, never a reason to stop. */
  private write(text: string) {
    if (this.logBroken) return;
    try {
      if (!this.log) {
        mkdirSync(path.dirname(this.logFile), { recursive: true });
        this.log = createWriteStream(this.logFile, { flags: 'a' });
        this.log.on('error', () => {
          this.logBroken = true;
        });
      }
      this.log.write(text);
    } catch {
      this.logBroken = true;
    }
  }

  /** Starts the engine (again); resolves when it has said its port. An engine of the same projects still held by another
   * process (a Scorista still open, or one that has just crashed and is letting go) is waited for once. */
  async start(): Promise<void> {
    try {
      return await this.startOnce();
    } catch (error) {
      if (!(error instanceof InUse)) throw error;
      await new Promise((resolve) => setTimeout(resolve, IN_USE_WAIT_MS));
      return this.startOnce();
    }
  }

  private startOnce(): Promise<void> {
    // Never two engines: one still running is killed first.
    if (this.child && this.child.exitCode === null && this.child.signalCode === null) this.kill(this.child, 'SIGKILL');
    this.stopping = false;
    this.setState({ state: 'starting' });
    this.token = randomBytes(24).toString('hex');
    const { command, args, cwd, env } = this.launch(this.token);
    this.write(`\n--- ${new Date().toISOString()} ${path.basename(command)} ${args.join(' ').replaceAll(this.token, '<token>')}\n`);
    const ready = new Promise<void>((resolve, reject) => {
      if (!existsSync(command) && path.isAbsolute(command)) {
        this.write(`missing: ${command}\n`);
        reject(new Error('Reading could not start.'));
        return;
      }
      const child = spawn(command, args, { cwd, env: env ?? process.env, stdio: ['ignore', 'pipe', 'pipe'], detached: true });
      this.child = child;
      let buffer = '';
      let said = false;
      let late = false;
      let inUse = false;
      const timer = setTimeout(() => {
        if (said) return;
        late = true;
        this.write(`no port line within ${START_MS / 1000} s\n`);
        reject(new Error('Reading could not start.'));
        this.kill(child, 'SIGKILL');
      }, START_MS);
      child.stdout!.on('data', (chunk: Buffer) => {
        this.write(chunk.toString());
        if (said || late) return;
        // Only the first lines matter; a flood of output is not kept.
        buffer = (buffer + chunk.toString()).slice(-65536);
        for (const line of buffer.split('\n').slice(0, -1)) {
          try {
            const first = JSON.parse(line);
            if (first?.reason === 'in use') inUse = true;
            const port = first?.port;
            if (Number.isInteger(port) && port >= 1 && port <= 65535) {
              said = true;
              clearTimeout(timer);
              this.base = `http://127.0.0.1:${port}`;
              this.setState({ state: 'ready' });
              resolve();
              return;
            }
          } catch { /* not the port line */ }
        }
      });
      child.stderr!.on('data', (chunk: Buffer) => this.write(chunk.toString()));
      child.on('error', (error) => {
        clearTimeout(timer);
        this.write(`could not start: ${error.message}\n`);
        reject(new Error('Reading could not start.'));
      });
      child.on('exit', (code, signal) => {
        clearTimeout(timer);
        this.write(`--- exited with ${signal ?? `code ${code}`}\n`);
        if (this.child !== child) return;
        this.child = null;
        this.base = null;
        if (!said) reject(inUse || code === 3 ? new InUse('Scorista is already open.') : new Error('Reading could not start.'));
        else if (!this.stopping) this.died(signal ?? `code ${code}`);
      });
    });
    this.ready = ready;
    ready.catch((error: Error) => {
      if (this.ready === ready) this.setState({ state: 'failed', message: error.message });
    });
    return ready;
  }

  /** Died on its own: started once more; the second time the app says so. */
  private died(how: string) {
    this.deaths += 1;
    this.emit('died', how);
    if (this.deaths > 1) {
      this.ready = Promise.reject(new Error('The engine stopped'));
      this.ready.catch(() => {});
      this.setState({ state: 'failed', message: 'Reading stopped. Pages already read are kept.' });
      return;
    }
    void this.start().catch(() => {});
  }

  /** Starts it again at the person's request, with a fresh count of deaths. */
  restart(): Promise<void> {
    const next = this.op.catch(() => {}).then(async () => {
      await this.stop();
      this.deaths = 0;
      await this.start();
    });
    this.op = next;
    return next;
  }

  /** One request to the engine, with the token; waits while it starts. */
  async request(r: ServiceRequest): Promise<ServiceResponse> {
    if (!this.ready) throw new Error('The engine is not started');
    await this.ready;
    const base = this.base;
    if (!base) throw new Error('The engine is not running');
    if (!/^\/(?!\/)/.test(r.path)) throw new Error(`Not a route of the engine: ${r.path}`);
    const headers: Record<string, string> = { 'x-scorista-token': this.token };
    if (r.type) headers['content-type'] = r.type;
    const response = await this.fetchImpl(base + r.path, { method: r.method, body: r.body, headers, redirect: 'manual' });
    return { status: response.status, type: response.headers.get('content-type') ?? '', body: await response.arrayBuffer() };
  }

  private kill(child: ChildProcess, signal: NodeJS.Signals) {
    try {
      process.kill(-child.pid!, signal);
    } catch {
      try {
        child.kill(signal);
      } catch { /* gone */ }
    }
  }

  /** Stops it: SIGTERM to its process group, SIGKILL after a few seconds. */
  async stop(): Promise<void> {
    this.stopping = true;
    const child = this.child;
    if (!child || child.exitCode !== null || child.signalCode !== null) return;
    const exited = new Promise<void>((resolve) => child.once('exit', () => resolve()));
    this.kill(child, 'SIGTERM');
    const timer = setTimeout(() => this.kill(child, 'SIGKILL'), STOP_MS);
    await exited;
    clearTimeout(timer);
  }

  /** For process exit: kills it at once, synchronously. */
  killNow() {
    this.stopping = true;
    if (this.child && this.child.exitCode === null) this.kill(this.child, 'SIGKILL');
  }

  get pid(): number | undefined {
    return this.child?.pid;
  }
}
