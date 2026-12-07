// Check for Updates of an app built from a checkout (src/main/update.ts), against real git repositories in a temporary
// folder: an origin, the user's checkout cloned from it, and a second clone that pushes new work. The checkout's
// packaging/build-mac.sh is a stand-in that makes build/mac/Scorista.app with its install.json, or fails.

import { execFileSync, spawn } from 'node:child_process';
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { bundleOf, check, readInstall, runIn, stagedNextTo, SWAP, update, Updates, type InstallRecord } from '../src/main/update';

let dir: string;
beforeEach(() => {
  dir = mkdtempSync(path.join(tmpdir(), 'scorista-update-'));
});
afterEach(() => {
  execFileSync('rm', ['-rf', dir]);
});

const git = (cwd: string, ...args: string[]) =>
  execFileSync('git', ['-c', 'user.name=T', '-c', 'user.email=t@t', ...args], { cwd, encoding: 'utf8' }).trim();

function commit(repo: string, file: string, message: string): string {
  writeFileSync(path.join(repo, file), message);
  git(repo, 'add', file);
  git(repo, 'commit', '-q', '-m', message);
  return git(repo, 'rev-parse', 'HEAD');
}

const BUILD_OK = `#!/bin/sh
echo "== models: the models branch (at 0 s)"
echo "== engine: inputs unchanged, reusing build/engine/x (at 1 s)"
echo "== app: npm ci (at 2 s)"
mkdir -p build/mac/Scorista.app/Contents/Resources
printf '{"source":"%s","path":"%s","commit":"%s","branch":"main"}' "$PWD" "$PATH" "$(git rev-parse HEAD)" \\
  > build/mac/Scorista.app/Contents/Resources/install.json
echo "$(git rev-parse HEAD)" > build/mac/Scorista.app/Contents/version
echo "== done (at 3 s)"
`;
const BUILD_FAILS = `#!/bin/sh
echo "== engine: packaging/engine/build.sh (at 0 s)"
echo "build.sh: needs uv" >&2
exit 1
`;

/** origin, work (pushes), source (the user's checkout, built at `first`), and an installed app built from it. */
function setUp(build = BUILD_OK) {
  const origin = path.join(dir, 'origin.git'), work = path.join(dir, 'work'), source = path.join(dir, 'source');
  git(dir, 'init', '-q', '--bare', '-b', 'main', origin);
  mkdirSync(work);
  git(work, 'init', '-q', '-b', 'main');
  git(work, 'remote', 'add', 'origin', origin);
  mkdirSync(path.join(work, 'packaging'));
  writeFileSync(path.join(work, '.gitignore'), 'build/\n');
  writeFileSync(path.join(work, 'packaging', 'build-mac.sh'), build);
  chmodSync(path.join(work, 'packaging', 'build-mac.sh'), 0o755);
  git(work, 'add', '.');
  git(work, 'commit', '-q', '-m', 'First');
  const first = git(work, 'rev-parse', 'HEAD');
  git(work, 'push', '-q', '-u', 'origin', 'main');
  git(dir, 'clone', '-q', origin, source);
  const installed = path.join(dir, 'Applications', 'Scorista.app');
  mkdirSync(installed, { recursive: true });
  writeFileSync(path.join(installed, 'version'), first);
  const record: InstallRecord = { source, path: process.env.PATH!, commit: first, branch: 'main' };
  return { work, source, record, installed, first };
}

const run = (record: InstallRecord) => (c: string, a: string[]) => runIn(record, c, a);
const push = (work: string, file: string, message: string) => {
  const sha = commit(work, file, message);
  git(work, 'push', '-q', 'origin', 'main');
  return sha;
};

describe('the install record', () => {
  it('is read only when complete', () => {
    expect(readInstall(dir)).toBeNull();
    writeFileSync(path.join(dir, 'install.json'), JSON.stringify({ source: '/x', path: '/bin', commit: 'abc' }));
    expect(readInstall(dir)).toBeNull();
    const record = { source: '/x', path: '/bin', commit: 'abc', branch: 'main' };
    writeFileSync(path.join(dir, 'install.json'), JSON.stringify(record));
    expect(readInstall(dir)).toEqual(record);
  });

  it('turns updates off without a record (an app from a dmg) or outside a bundle', () => {
    const record = { source: '/x', path: '/bin', commit: 'abc', branch: 'main' };
    expect(new Updates(null, '/Applications/Scorista.app', path.join(dir, 'u.log'), () => {}).status).toEqual({ state: 'off' });
    expect(new Updates(record, null, path.join(dir, 'u.log'), () => {}).status).toEqual({ state: 'off' });
    expect(new Updates(record, '/Applications/Scorista.app', path.join(dir, 'u.log'), () => {}).status.state).toBe('idle');
  });

  it('finds the bundle around the executable', () => {
    expect(bundleOf('/Applications/Scorista.app/Contents/MacOS/Scorista')).toBe('/Applications/Scorista.app');
    expect(bundleOf('/home/me/app/node_modules/electron/dist/electron')).toBeNull();
  });
});

describe('the check', () => {
  it('says up to date when the upstream has nothing new', async () => {
    const { record, first } = setUp();
    expect(await check(record, run(record))).toEqual({ state: 'current', current: first.slice(0, 7), latest: first.slice(0, 7), changes: [] });
  });

  it('lists the new commits, newest first', async () => {
    const { work, record } = setUp();
    push(work, 'b.txt', 'Second');
    const third = push(work, 'c.txt', 'Third');
    const r = await check(record, run(record));
    expect(r).toMatchObject({ state: 'available', changes: ['Third', 'Second'], latest: third.slice(0, 7) });
  });

  it('counts a checkout pulled by hand but not yet built', async () => {
    const { work, source, record } = setUp();
    push(work, 'b.txt', 'Second');
    git(source, 'pull', '-q');
    expect(await check(record, run(record))).toMatchObject({ state: 'available', changes: ['Second'] });
  });

  it('is blocked by changes of the checkout, by its own commits, and by another branch', async () => {
    const { work, source, record } = setUp();
    push(work, 'b.txt', 'Second');
    writeFileSync(path.join(source, 'packaging', 'build-mac.sh'), 'edited');
    expect(await check(record, run(record))).toMatchObject({ state: 'blocked', reason: expect.stringMatching(/changes of its own/) });
    git(source, 'checkout', '-q', '--', 'packaging/build-mac.sh');
    commit(source, 'mine.txt', 'Mine');
    expect(await check(record, run(record))).toMatchObject({ state: 'blocked', reason: expect.stringMatching(/not on origin\/main/) });
    git(source, 'checkout', '-q', '-b', 'other');
    expect(await check(record, run(record))).toMatchObject({ state: 'blocked', reason: expect.stringMatching(/on branch other, not on main/) });
  });

  it('reports a failing fetch', async () => {
    const { record } = setUp();
    await expect(check({ ...record, source: dir }, run({ ...record, source: dir }))).rejects.toThrow();
  });
});

describe('the update', () => {
  const runAll = (record: InstallRecord) => (c: string, a: string[], line?: (t: string) => void, s?: number) => runIn(record, c, a, line, s);

  it('pulls, builds and stages the new app next to the installed one, which stays as it was', async () => {
    const { work, record, installed } = setUp();
    const second = push(work, 'b.txt', 'Second');
    const steps: number[] = [];
    const staged = stagedNextTo(installed);
    expect(await update(record, installed, staged, (p) => steps.push(p.step), runAll(record))).toBe(second);
    expect(readFileSync(path.join(staged, 'Contents', 'version'), 'utf8').trim()).toBe(second);
    expect(readInstall(path.join(staged, 'Contents', 'Resources'))?.commit).toBe(second);
    expect(readFileSync(path.join(installed, 'version'), 'utf8')).toBe(record.commit);
    expect([...new Set(steps)]).toEqual([0, 1, 2, 3, 5]);
  });

  it('keeps the installed app and stages nothing when the build fails', async () => {
    const { work, record, installed } = setUp(BUILD_FAILS);
    push(work, 'b.txt', 'Second');
    const staged = stagedNextTo(installed);
    await expect(update(record, installed, staged, () => {}, runAll(record))).rejects.toThrow(/build stopped/);
    expect(existsSync(staged)).toBe(false);
    expect(readFileSync(path.join(installed, 'version'), 'utf8')).toBe(record.commit);
  });

  it('refuses a checkout with changes, without pulling', async () => {
    const { work, source, record, installed, first } = setUp();
    push(work, 'b.txt', 'Second');
    writeFileSync(path.join(source, 'packaging', 'build-mac.sh'), 'edited');
    await expect(update(record, installed, stagedNextTo(installed), () => {}, runAll(record))).rejects.toThrow(/changes of its own/);
    expect(git(source, 'rev-parse', 'HEAD')).toBe(first);
  });

  it('runs through the updater: status, log file, ready', async () => {
    const { work, record, installed } = setUp();
    push(work, 'b.txt', 'Second');
    const log = path.join(dir, 'logs', 'update.log');
    const seen: string[] = [];
    const updates = new Updates(record, installed, log, (s) => seen.push(s.state));
    await updates.check();
    expect(updates.status).toMatchObject({ state: 'idle', check: { state: 'available', changes: ['Second'] } });
    await updates.update();
    expect(updates.status.state).toBe('ready');
    expect(updates.staged).toBe(stagedNextTo(installed));
    expect(seen).toEqual(expect.arrayContaining(['checking', 'idle', 'updating', 'ready']));
    expect(readFileSync(log, 'utf8')).toMatch(/== app: npm ci[\s\S]*Ready: /);
  });
});

describe('the swap after quit', () => {
  /** Runs SWAP for a process that lives half a second, with `open` replaced by one that notes what it opened. */
  async function swap(target: string, staged: string, reopen: string) {
    const bin = path.join(dir, 'bin');
    mkdirSync(bin, { recursive: true });
    writeFileSync(path.join(bin, 'open'), `#!/bin/sh\necho "$1" > "${path.join(dir, 'opened')}"\n`);
    chmodSync(path.join(bin, 'open'), 0o755);
    const waiter = spawn('sleep', ['0.5']);
    const started = Date.now();
    const child = spawn('/bin/sh', ['-c', SWAP, 'swap', String(waiter.pid), staged, target, reopen], {
      env: { ...process.env, PATH: `${bin}:${process.env.PATH}` },
    });
    await new Promise((resolve) => child.once('exit', resolve));
    const opened = path.join(dir, 'opened');
    return { waited: Date.now() - started, opened: existsSync(opened) ? readFileSync(opened, 'utf8').trim() : null };
  }

  function apps() {
    const target = path.join(dir, 'Applications', 'Scorista.app');
    const staged = stagedNextTo(target);
    mkdirSync(target, { recursive: true });
    mkdirSync(staged, { recursive: true });
    writeFileSync(path.join(target, 'v'), 'old');
    writeFileSync(path.join(staged, 'v'), 'new');
    return { target, staged };
  }

  it('waits for the app to exit, puts the new one in place and opens it', async () => {
    const { target, staged } = apps();
    const { waited, opened } = await swap(target, staged, 'open');
    expect(waited).toBeGreaterThanOrEqual(400);
    expect(opened).toBe(target);
    expect(readFileSync(path.join(target, 'v'), 'utf8')).toBe('new');
    expect(existsSync(staged)).toBe(false);
    expect(execFileSync('ls', ['-A', path.dirname(target)], { encoding: 'utf8' }).trim()).toBe('Scorista.app');
  });

  it('puts it in place without opening after a plain quit', async () => {
    const { target, staged } = apps();
    expect((await swap(target, staged, '')).opened).toBeNull();
    expect(readFileSync(path.join(target, 'v'), 'utf8')).toBe('new');
  });

  it('keeps and opens the installed app when nothing was staged', async () => {
    const target = path.join(dir, 'Applications', 'Scorista.app');
    mkdirSync(target, { recursive: true });
    writeFileSync(path.join(target, 'v'), 'old');
    expect((await swap(target, stagedNextTo(target), 'open')).opened).toBe(target);
    expect(readFileSync(path.join(target, 'v'), 'utf8')).toBe('old');
  });
});
