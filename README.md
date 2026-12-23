<picture>
  <source media="(prefers-color-scheme: dark)" srcset="branding/icon-mark-dark-mode.svg">
  <img src="branding/icon-mark.svg" alt="CMS Sync logo" width="110">
</picture>

# CMS Sync

A free, unofficial Windows app that downloads, names and sorts your GUC course files.

## Download

### [⬇ Download CMS Sync for Windows (CMSSync.zip)](https://github.com/belalmuhammad1/cms-sync/releases/latest/download/CMSSync.zip)

[![Latest release](https://img.shields.io/github/v/release/belalmuhammad1/cms-sync?label=latest%20release)](https://github.com/belalmuhammad1/cms-sync/releases/latest)

Windows 10 or 11, 64-bit. No install needed: unzip and run CMSSync.exe.

**Don't use the green Code button or "Source code" files:** those are the code, not the app.

<sub>[Only the exe](https://github.com/belalmuhammad1/cms-sync/releases/latest/download/CMSSync.exe) · [All releases](https://github.com/belalmuhammad1/cms-sync/releases)</sub>

Windows shows a warning? See [If Windows shows a warning](#if-windows-shows-a-warning) and [Why it's safe to run](#why-its-safe-to-run).

## Screenshots

![Home: a tile for each course, with what's new and the next deadline](docs/home.png)

| Read and annotate | A sheet next to its solution |
|---|---|
| ![A lecture with a highlight, a note and a pen mark](docs/annotate.png) | ![A sheet and its solution side by side](docs/side-by-side.png) |

| Search inside all files | Open a result at its page |
|---|---|
| ![Results with the page and the sentence](docs/search.png) | ![The page of a result, with the words marked](docs/search-open.png) |

| A course, with a lecture open next to its files | Ready for the AI you use, or as one PDF |
|---|---|
| ![The list of files with a lecture open next to it](docs/files.png) | ![The Export page: what to include, which AI, what to make](docs/export.png) |

*The pictures show a made-up demo semester, not real courses or a real account.*

## What it does

CMS Sync is for students of the German University in Cairo (GUC). It logs into the university's course website (the CMS) with your own account and keeps your course files on your PC:

- finds new and updated files, downloads them, and names and sorts them into your folders
- opens PDFs with highlights, notes and drawing, and shows a sheet next to its solution
- searches inside all your files, and finds any file or action with `Ctrl+K`
- gets a course ready for the AI you use, or makes one PDF to study from (it uploads nothing)
- shows deadlines from your course announcements and dates you added, and backs up your notes

> **Unofficial student tool.** Not affiliated with, or endorsed by, the German University in Cairo (GUC).
> It runs only on your own PC and uses your own CMS login. Your password stays in Windows Credential Manager and is only sent to `cms.guc.edu.eg`. There's no server and no tracking.

## What CMS Sync needs

- **Windows 10 or 11, 64-bit.**
- **Microsoft Edge WebView2** for the app's window. Windows 11 already has it, and most Windows 10 PCs too. Without it, CMS Sync opens in your browser and links to [Microsoft's page](https://developer.microsoft.com/microsoft-edge/webview2/).
- **Microsoft Office is optional.** It's only needed to show PowerPoint, Word and Excel files as PDFs, and to export them as PDFs. Everything else works without it.
- **No Python needed:** everything else is inside the app.

## First start

1. Right-click `CMSSync.zip` → **Extract All**, and put `CMSSync.exe` in a folder where it can stay.
2. Double-click it. A short setup leads you through login, folder and courses. Nothing downloads until you say so.

Press `F1` in the app for Help. Everything in detail: [user guide](docs/user-guide.md). Don't want it any more? [How to remove CMS Sync](#how-to-remove-cms-sync).

### If Windows shows a warning

The app isn't signed yet, so Windows doesn't know who made it. If you downloaded it from this page:

1. On *"Windows protected your PC"*, click **More info**.
2. Click **Run anyway**. You only need to do this once for each version.

| 1. Click More info | 2. Click Run anyway |
|---|---|
| <img src="docs/smartscreen-1-more-info.png" alt="The Windows warning with the More info link" width="350"> | <img src="docs/smartscreen-2-run-anyway.png" alt="The same window after More info, with the Run anyway button" width="350"> |

**No *Run anyway*?** Then Smart App Control is on. It blocks the app until the signed version is out. Please don't turn it off for this app.

**Antivirus warning?** Some antivirus programs, including Microsoft Defender, may wrongly flag CMS Sync because it's new and unsigned. It's been reported as a false positive.

### Why it's safe to run

- **Open source:** anyone can read all of the code, right here.
- **Built in the open:** GitHub Actions builds the app from the code in this repository, not someone's own PC. Each [release](https://github.com/belalmuhammad1/cms-sync/releases) links to its build, and you can see [all builds](https://github.com/belalmuhammad1/cms-sync/actions/workflows/build.yml).
- **You can check your download:** each release lists SHA-256 checksums. In PowerShell, run `Get-FileHash CMSSync.zip` in the folder with your download and compare.
- **VirusTotal scan:** [version 1.0.1](https://www.virustotal.com/gui/file/10812f5eba4046dec24ceef15cbf7e4fca6f2ac2981f0f64d5c8a1d7b5e25147).
- **Your password** stays in Windows Credential Manager and is only sent to the GUC CMS.
- **Your data:** the app sends nothing anywhere else. See [Privacy](#privacy).

## Privacy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. It only connects to the GUC CMS address you log into (`cms.guc.edu.eg`), to check and download your own course files. Your password stays in Windows Credential Manager and is only sent to that address.

- **What the app touches:** your CMS username and password, the course pages and files you can see on the CMS, and the main folder you choose. It keeps its settings, file list, notes and search index in `%APPDATA%\CMSSync`.
- **Where it goes:** to `cms.guc.edu.eg` (login, course pages, downloads) and nowhere else. No account, no statistics, no update check. The dashboard is only reachable from your own PC.
- **Parts from others:** The app's window is drawn by the **Microsoft Edge WebView2** runtime, which comes from Microsoft with Windows. It shows only the page on your own PC, but Microsoft's own [privacy statement](https://privacy.microsoft.com/privacystatement) applies to that component, as it does to Windows. If Microsoft Office is installed and you ask for it, Office converts files on your PC. The other parts are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); none of them sends anything by itself.
- **Your password** is kept in Windows Credential Manager. It's never in a file, a log or a backup.
- **Backups** go to a folder you choose. If that's a cloud folder, its provider gets them too.

A security problem? Please [report it privately](SECURITY.md).

## How to remove CMS Sync

1. In the app, open **Settings → About → Remove CMS Sync from this PC**. It takes away what the app added to Windows: the *Start with Windows* entry, the desktop and Start menu shortcuts, the daily task and the password in Windows Credential Manager. The app's data in `%APPDATA%\CMSSync` (settings, notes, ticks, search index) is deleted only if you tick that.
2. Close CMS Sync and delete `CMSSync.exe`.

Your semester folders, downloaded files and backups are never touched.

## Code signing policy

Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org).

*Status: planned. The current release isn't signed yet.*

| Role | Person |
|---|---|
| Authors / committers | [Belal Muhammad](https://github.com/belalmuhammad1) |
| Reviewers | [Belal Muhammad](https://github.com/belalmuhammad1) |
| Approvers | [Belal Muhammad](https://github.com/belalmuhammad1) |

What is signed and how releases are built: [CODE_SIGNING.md](CODE_SIGNING.md). What the app does with your data: [Privacy](#privacy).

## Licence

CMS Sync is free software under the [GNU General Public License](LICENSE), version 3 or later, without any warranty. See [NOTICE](NOTICE). The source is in this repository: <https://github.com/belalmuhammad1/cms-sync>. Parts made by others: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Building from source

**Only want to use the app? You don't need any of this.** Just get `CMSSync.zip` from [Download](#download).

1. Install Python from [python.org](https://www.python.org/downloads/windows/) and tick *Add python.exe to PATH*. Python 3.12 is tested (3.12.10); 3.10 or newer should work.
2. At the top of this page, click the green **Code** button → **Download ZIP**. This is the one case where you use that button.
3. Before you extract it: right-click the zip → **Properties** → tick **Unblock** → **OK**. Then extract it. Windows marks downloaded files, and Smart App Control blocks the `.bat` files without this step.
4. **Run the app:** double-click `run_from_source.bat`. The first start takes a few minutes, because it downloads the packages the app needs.
5. **Or build the exe:** double-click `build.bat`. It makes `dist\CMSSync.exe` and the release zip `dist\CMSSync.zip`.

**With Smart App Control on:** running from source works, because Python itself is signed. We used it that way, but Windows checks each file on its own and could still block a part. `build.bat` can make the exe too, but Smart App Control then blocks that exe, because it isn't signed. Use `run_from_source.bat` instead.

Tests and code: see the [developer notes](docs/developer-notes.md).

Bugs, ideas and changes are welcome: [CONTRIBUTING.md](CONTRIBUTING.md).
