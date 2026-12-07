// Updates of an app built from a git checkout. packaging/build-mac.sh (without --dmg) puts install.json into the app's
// Resources: the checkout, the PATH the build ran with (git, node, npm, uv), the commit and the branch it built. Check
// for Updates fetches that checkout and lists the commits of the branch's upstream that the app lacks. Update pulls the
// checkout (fast-forward only), builds it again with packaging/build-mac.sh --build-only, and copies the new app next to
// the installed one; after the app quits, a detached shell puts the new app in place and opens it. Until then the
// installed app is untouched, so a failed pull or build changes nothing. An app from a dmg has no install.json and
// does not update itself. The only network use is git's fetch and pull, from the checkout's own remote.

import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { access, appendFile, constants, mkdir, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import type { UpdateCheck, UpdateStatus } from '../shared/update';

export interface InstallRecord {
  /** The checkout the app was built from. */
  source: string;
  /** The PATH of that build. */
  path: string;
  /** The commit it built (full hash) and the branch whose upstream counts. */
  commit: string;
  branch: string;
}

const APP = 'Scorista.app';
/** Where packaging/build-mac.sh --build-only leaves the app, inside the checkout. */
export const BUILT = path.join('build', 'mac', APP);

export function readInstall(resources: string): InstallRecord | null {
  try {
    const r = JSON.parse(readFileSync(path.join(resources, 'install.json'), 'utf8'));
    if (['source', 'path', 'commit', 'branch'].every((k) => typeof r[k] === 'string' && r[k] !== '')) {
      return { source: r.source, path: r.path, commit: r.commit, branch: r.branch };
    }
  } catch {}
  return null;
}

/** The .app bundle around an executable, or null when it is not in one. */
export function bundleOf(exe: string): string | null {
  const bundle = path.resolve(exe, '..', '..', '..');
  return bundle.endsWith('.app') ? bundle : null;
}

export interface Result { code: number; out: string }

/**
 * Runs a command in the checkout with the build's PATH and no terminal (git asks for nothing, it fails instead). Every
 * line it prints goes to `line`; commands that take longer than `seconds` are stopped.
 */
export function runIn(record: InstallRecord, command: string, args: string[], line?: (text: string) => void, seconds = 120): Promise<Result> {
  return new Promise((resolve, reject) => {
    const env: NodeJS.ProcessEnv = { ...process.env, PATH: record.path, GIT_TERMINAL_PROMPT: '0' };
    delete env.ELECTRON_RUN_AS_NODE;
    const child = spawn(command, args, { cwd: record.source, env, stdio: ['ignore', 'pipe', 'pipe'], detached: true });
    let out = '';
    let partial = '';
    const take = (chunk: Buffer) => {
      const text = chunk.toString();
      out += text;
      partial += text;
      const lines = partial.split('\n');
      partial = lines.pop()!;
      lines.forEach((l) => line?.(l));
    };
    child.stdout.on('data', take);
    child.stderr.on('data', take);
    const timer = setTimeout(() => {
      try {
        process.kill(-child.pid!, 'SIGKILL');
      } catch {}
    }, seconds * 1000);
    child.on('error', (error) => {
      clearTimeout(timer);
      reject(new Error(`${command} cannot be run: ${error.message}`));
    });
    child.on('close', (code, signal) => {
      clearTimeout(timer);
      if (partial) line?.(partial);
      resolve({ code: signal ? 128 : code ?? 1, out: out.trim() });
    });
  });
}

type Run = (command: string, args: string[]) => Promise<Result>;

/** A command that must succeed: its output, or an error with its last lines. */
async function must(run: Run, command: string, args: string[]): Promise<string> {
  const r = await run(command, args);
  if (r.code !== 0) throw new Error(r.out.split('\n').slice(-4).join('\n') || `${command} ${args[0]} failed`);
  return r.out;
}

/**
 * What the upstream of the recorded branch has that the app lacks, after a fetch. Blocked, with the reason, when the
 * checkout cannot simply move forward to it: changes of its own, commits that are not upstream, another branch.
 */
export async function check(record: InstallRecord, run: Run): Promise<UpdateCheck> {
  const git = (...args: string[]) => must(run, 'git', args);
  await git('fetch', '--quiet');
  const upstream = `${record.branch}@{upstream}`;
  const latest = await git('rev-parse', upstream);
  const changes = (await git('log', '--format=%s', `${record.commit}..${latest}`)).split('\n').filter(Boolean);
  const result = { current: record.commit.slice(0, 7), latest: latest.slice(0, 7), changes };
  if (!changes.length) return { state: 'current', ...result };
  const where = `The folder ${record.source}`;
  const branch = (await run('git', ['symbolic-ref', '--short', '-q', 'HEAD'])).out;
  let reason: string | undefined;
  if (branch !== record.branch) reason = `${where} is on ${branch ? `branch ${branch}` : 'no branch'}, not on ${record.branch}.`;
  else if (await git('status', '--porcelain', '--untracked-files=no')) {
    reason = `${where} has changes of its own. Commit or stash them, then check again.`;
  } else if ((await run('git', ['merge-base', '--is-ancestor', 'HEAD', latest])).code !== 0) {
    reason = `${where} has commits that are not on ${await git('rev-parse', '--abbrev-ref', upstream)}.`;
  }
  return reason ? { state: 'blocked', reason, ...result } : { state: 'available', ...result };
}

/** The steps of an update as the window names them, from the stages packaging/build-mac.sh prints (`== models: …`). */
export const STEPS = ['Getting the changes', 'Taking the models', 'Building the engine', 'Building the app', 'Checking the app', 'Putting the app in place'];
const STAGES: Record<string, number> = { models: 1, engine: 2, app: 3, check: 4 };

export interface Progress { step: number; line?: string }

/**
 * Pulls, builds and copies the new app next to `bundle` (the installed one) as `staged`. Throws, leaving the installed
 * app as it was, when the checkout cannot move forward, the build fails or the copy fails.
 */
export async function update(record: InstallRecord, bundle: string, staged: string, progress: (p: Progress) => void,
  run: (command: string, args: string[], line?: (text: string) => void, seconds?: number) => Promise<Result>): Promise<string> {
  const say = (step: number) => (line: string) => progress({ step, line });
  progress({ step: 0 });
  await access(path.dirname(bundle), constants.W_OK).catch(() => {
    throw new Error(`Scorista cannot write to ${path.dirname(bundle)}.`);
  });
  const found = await check(record, (c, a) => run(c, a, say(0)));
  if (found.state === 'blocked') throw new Error(found.reason);
  if (found.state === 'current') throw new Error('There is nothing new to install.');
  const pull = await run('git', ['pull', '--ff-only', '--quiet'], say(0));
  if (pull.code !== 0) throw new Error(`git pull failed: ${pull.out.split('\n').slice(-2).join(' ')}`);
  const commit = (await must(run, 'git', ['rev-parse', 'HEAD']));

  let step = 1;
  const build = await run('packaging/build-mac.sh', ['--build-only'], (line) => {
    const stage = /^== (\w+)/.exec(line)?.[1];
    if (stage && STAGES[stage]) step = STAGES[stage];
    progress({ step, line });
  }, 60 * 60);
  if (build.code !== 0) throw new Error(`The build stopped (exit status ${build.code}).`);
  const built = path.join(record.source, BUILT);
  if (readInstall(path.join(built, 'Contents', 'Resources'))?.commit !== commit) {
    throw new Error('The build did not leave the new app in build/mac.');
  }

  progress({ step: 5 });
  await rm(staged, { recursive: true, force: true });
  // ditto keeps what a signed bundle needs (links, modes, extended attributes); other systems (the tests) copy.
  const copy = process.platform === 'darwin' ? await run('ditto', [built, staged], say(5)) : await run('cp', ['-a', built, staged], say(5));
  if (copy.code !== 0 || !existsSync(staged)) {
    await rm(staged, { recursive: true, force: true });
    throw new Error(`The new app could not be copied next to the installed one: ${copy.out}`);
  }
  return commit;
}

/**
 * Run detached after the app has quit (pid $1): puts the staged app ($2) in place of the installed one ($3), keeping
 * the installed one if any move fails, and opens the result when $4 is "open".
 */
export const SWAP = `
pid=$1; staged=$2; target=$3; reopen=$4
old="$(dirname "$target")/.$(basename "$target").old"
while kill -0 "$pid" 2>/dev/null; do sleep 0.2; done
if [ -d "$staged" ]; then
  rm -rf "$old"
  if mv "$target" "$old"; then
    if mv "$staged" "$target"; then rm -rf "$old"; else mv "$old" "$target"; fi
  fi
fi
rm -rf "$staged"
if [ "$reopen" = open ]; then open "$target"; fi
`;

export function swapAfterExit(pid: number, staged: string, target: string, reopen: boolean) {
  spawn('/bin/sh', ['-c', SWAP, 'swap', String(pid), staged, target, reopen ? 'open' : ''], { detached: true, stdio: 'ignore' }).unref();
}

/** The staged copy of an update, next to the installed app (same volume, so the swap is a rename). */
export const stagedNextTo = (bundle: string) => path.join(path.dirname(bundle), `.${APP}.update`);

/**
 * The updater of the running app: its status for the window, checks, one update at a time, and the log file of the
 * last update. Off without an install record or outside a bundle.
 */
export class Updates {
  status: UpdateStatus;
  private log: string[] = [];
  private writing = Promise.resolve();

  constructor(private record: InstallRecord | null, private bundle: string | null, private logFile: string,
    private send: (status: UpdateStatus) => void) {
    this.status = record && bundle ? { state: 'idle', check: null } : { state: 'off' };
  }

  get staged(): string | null {
    return this.status.state === 'ready' && this.bundle ? stagedNextTo(this.bundle) : null;
  }

  private set(status: UpdateStatus) {
    this.status = status;
    this.send(status);
  }

  private write(line: string) {
    this.log.push(line);
    if (this.log.length > 400) this.log.splice(0, this.log.length - 400);
    this.writing = this.writing.then(() => appendFile(this.logFile, `${line}\n`)).catch(() => {});
  }

  /** A check; a quiet one (in the background) leaves the status as it was when it fails. */
  async check(quiet = false): Promise<void> {
    const record = this.record;
    if (!record || (this.status.state !== 'idle' && this.status.state !== 'failed-check' && this.status.state !== 'failed')) return;
    const before = this.status;
    if (!quiet) this.set({ state: 'checking' });
    try {
      this.set({ state: 'idle', check: await check(record, (c, a) => runIn(record, c, a)) });
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      this.set(quiet ? before : { state: 'failed-check', message: `The check failed: ${message}` });
    }
  }

  async update(): Promise<void> {
    const record = this.record, bundle = this.bundle;
    if (!record || !bundle || this.status.state !== 'idle' || this.status.check?.state !== 'available') return;
    this.log = [];
    await mkdir(path.dirname(this.logFile), { recursive: true }).catch(() => {});
    await writeFile(this.logFile, '').catch(() => {});
    this.write(`Update of ${bundle} from ${record.source}, started ${new Date().toISOString()}`);
    let step = 0;
    // The window hears of a new step at once and of new log lines at most five times a second.
    let timer: NodeJS.Timeout | null = null;
    const show = () => {
      if (timer) clearTimeout(timer);
      timer = null;
      this.set({ state: 'updating', step, steps: STEPS, log: this.log.slice(-200) });
    };
    show();
    try {
      const commit = await update(record, bundle, stagedNextTo(bundle), (p) => {
        const next = p.step !== step;
        step = p.step;
        if (p.line !== undefined) this.write(p.line);
        if (next) show();
        else timer ??= setTimeout(show, 200);
      }, (c, a, line, seconds) => runIn(record, c, a, line, seconds));
      if (timer) clearTimeout(timer);
      this.write(`Ready: ${commit}, installed when Scorista quits.`);
      this.set({ state: 'ready', commit: commit.slice(0, 7) });
    } catch (error) {
      if (timer) clearTimeout(timer);
      const message = error instanceof Error ? error.message : String(error);
      this.write(`Stopped: ${message}`);
      this.set({ state: 'failed', message, log: this.log.slice(-200) });
    }
    await this.writing;
  }
}
