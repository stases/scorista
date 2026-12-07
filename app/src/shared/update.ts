// Check for Updates of an app built from a git checkout (src/main/update.ts).

/** What the checkout's upstream has that the app lacks. */
export interface UpdateCheck {
  /** current: nothing new; available: new commits; blocked: new commits, but the checkout cannot move forward. */
  state: 'current' | 'available' | 'blocked';
  /** Short hashes of the app's commit and of the upstream's. */
  current: string;
  latest: string;
  /** Subjects of the new commits, newest first. */
  changes: string[];
  reason?: string;
}

/** The updater as the window sees it. */
export type UpdateStatus =
  | { state: 'off' } // installed from a dmg, or not on a Mac
  | { state: 'idle'; check: UpdateCheck | null } // the last check, if any
  | { state: 'checking' }
  | { state: 'failed-check'; message: string }
  | { state: 'updating'; step: number; steps: string[]; log: string[] }
  | { state: 'failed'; message: string; log: string[] }
  | { state: 'ready'; commit: string };

export interface UpdatesApi {
  status(): Promise<UpdateStatus>;
  check(): Promise<void>;
  update(): Promise<void>;
  /** Quits; the new app takes the installed one's place and opens. */
  restart(): void;
  showLog(): void;
  onStatus(listener: (status: UpdateStatus) => void): () => void;
}

/** How to get updates when the app came from a dmg. */
export const HOW_TO_UPDATE =
  'This copy came from a disk image: to update from inside the app, clone the repository and run packaging/build-mac.sh in it once.';
