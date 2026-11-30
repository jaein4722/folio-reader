# Library storage and sync (decision, 2026-12-01)

## Decision

**Default: a library folder + a sync app the user picks.**

- Snowlit is responsible only for storing the library in a local folder, one folder per paper (`meta.json` + `paper.pdf` + AI result JSON).
- Snowlit does not talk to cloud services (Google Drive, Dropbox, etc.) directly. Sync is left to the tools the user already uses (the Google Drive, Dropbox, OneDrive or iCloud desktop apps, rclone, etc.).
- **Linux users will handle it themselves.** People on Linux usually already know a sync tool such as rclone and set it up on their own. We know Google has no official Drive app for Linux, but we don't see that as a problem. So no Linux-specific sync guide or support is built, and this is not treated as a gap in Linux support or as a reason to bring cloud integration forward (owner's call).

## Why

Findings from surveying similar open-source apps (2026-12-01):

- **Managing only the folder and leaving sync to the user is the most common approach** (Obsidian by default, Logseq, Calibre, KeePassXC).
- The typical pitfall of this approach is a **single DB file** in the synced folder (e.g. Calibre's SQLite) that conflicts with the sync app and gets corrupted. Snowlit has no DB, only a JSON + PDF folder per paper, so it avoids this pitfall.
- Some apps support several storage backends directly (Joplin, Obsidian's Remotely Save plugin), but Joplin does not support Google Drive, and users work around it with "file system + Drive sync folder". Zotero uses its own server and WebDAV.
- For direct Google Drive integration, the `drive.file` scope (access only to files the app created) is a "non-sensitive scope" by Google's rules, so only basic OAuth verification is needed. Full Drive access needs a yearly external security assessment (CASA). A shared client ID easily hits usage limits (as with rclone), so an option to enter the user's own client ID is the way out.

References: [Joplin forum - Google Drive](https://discourse.joplinapp.org/t/gdrive-support/1140), [Zotero sync](https://www.zotero.org/support/sync), [Remotely Save](https://community.obsidian.md/plugins/remotely-save), [Calibre bug report](https://bugs.launchpad.net/calibre/+bug/1793576), [Drive API scope choice](https://developers.google.com/workspace/drive/api/guides/api-specific-auth), [Requesting minimum scopes](https://support.google.com/cloud/answer/13807380?hl=en), [rclone forum - usage limits](https://forum.rclone.org/t/rclone-mount-of-google-drive-aggresive-rate-limiting-by-google/48420).

## Keep these now (so direct integration is easy to add later)

- All reading and writing of library files goes through one place, `backend/snowlit/storage.py`. No other code handles library file paths directly.
- Each record keeps a modification time (`updated_at`). It will be used later to resolve conflicts.
- Per-machine settings and sign-in data stay outside the library (the config folder, the OS secure store). Inside the library they would get mixed up by sync.
- If a save (temp file → swap) fails because a sync app is holding the file, wait briefly and retry (especially on Windows).
- No single DB file in the library (AGENTS.md invariant).

## Known limits

- If the same paper is edited on two devices at the same time, the later write wins.
- If the sync app keeps files "online-only", opening one can be slow while it downloads.

## Could be added later (when needed, no rush)

1. **WebDAV:** covers Nextcloud and NAS users in one go.
2. **Direct Google Drive integration:** `drive.file` scope only. Option for the user's own client ID. Fits well with "don't store PDFs on disk" (download only when opened).
3. Direct Dropbox and OneDrive integration.

When adding one, make the storage layer swappable and keep the local folder as the default. The data layout (one folder per paper) stays as it is.
