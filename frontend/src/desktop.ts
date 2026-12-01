// The desktop app (desktop/) lets this page ask it about updates; in a browser tab none of this exists.
// Policy lives here and in the `update_check` setting: look at start and once a day, download, then offer a restart.

export type UpdateInfo = {
  current: string; available: boolean; version?: string; notes?: string | null; date?: string | null;
  can_install?: boolean; page: string;
};

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<any>;
const invoke = (window as any).__TAURI_INTERNALS__?.invoke as Invoke | undefined;

export const inDesktopApp = !!invoke;

export const updates = {
  check: () => invoke!("update_check") as Promise<UpdateInfo>,
  download: () => invoke!("update_download") as Promise<string>,
  install: () => invoke!("update_install") as Promise<void>,
};

/** Settings' "check now" asks the banner to run a check right away. */
export const CHECK_NOW = "snowlit:check-update";
