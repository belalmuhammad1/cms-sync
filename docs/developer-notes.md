# Developer notes

How to report bugs and send changes: [CONTRIBUTING.md](../CONTRIBUTING.md).

```
main.py                 start-up: dashboard, or "--check" for the daily background run
cmssync/cms.py          login (NTLM, falls back to basic auth), reading course lists and course pages
cmssync/rules.py        naming engine (type detection, solution detection, patterns, custom rules)
cmssync/sync.py         the engine: fingerprinting, new/updated detection, downloads, _Old versions, _Inbox, undo
cmssync/store.py        settings.json, SQLite database, password in Windows Credential Manager
cmssync/server.py       local dashboard API (127.0.0.1 only, per-launch secret token)
cmssync/winsched.py     Windows daily task + notifications
cmssync/desktop.py      app window (pywebview), tray icon (pystray), checks every N hours, quit
cmssync/version.py      the version number, and CHANGELOG.md for "What's new"
cmssync/pairs.py        which solution belongs to which sheet
cmssync/firstrun.py     when the first-run setup shows, and which folders can be the main folder
cmssync/gaps.py         files that seem to be missing from a course
cmssync/search.py       search inside all files: reading them in the background, finding words
cmssync/found.py        what a check found, in one sentence (the message in the app and the Windows pop-up)
cmssync/bundle.py       one PDF: choosing files, joining PDFs, slides per page, table of contents
cmssync/toolbox.py      the Export page: zip, PDF parts, text, upload folder, one PDF
cmssync/layout.py       folder layouts: the pattern, the preview of moves, moving and undoing
cmssync/greeting.py     the greeting on Home, the study streak (hijridate, MIT licence, for Ramadan and Eid; works offline)
cmssync/uninstall.py    "Remove CMS Sync from this PC"
cmssync/paths.py        the one check for paths from the page: inside the app's folders or refused; shows a file in Explorer
cmssync/matcher.py      runs the "regex" custom rules in a helper process that is stopped when one takes too long
cmssync/errors.py       what you read when something fails, and what goes in the log
cmssync/shortcuts.py    desktop / Start menu / Startup shortcuts
cmssync/folders.py      picks each course's folder automatically
cmssync/theme.py        the colours (black, dark grey, red, gold) and fonts used by the dashboard, logo and tray
cmssync/static/pdfjs/   pdf.js 6.5.438, legacy build (Apache licence): the PDF viewer, bundled so nothing loads from the internet
cmssync/static/fonts/   JetBrains Mono for numbers; Barlow for the logo, and for headings where Windows has no Bahnschrift (SIL Open Font License)
tools/make_icon.py      makes icon.ico and cmssync/static/brand from the SVGs in branding/ (and draws the tray's sync arrows)
cmssync/static/index.html   the dashboard UI
cmssync/static/viewer.js    the preview panel: PDF viewer, pictures, Office files
cmssync/static/pairs.js     two files side by side
cmssync/static/gaps.js      the "Possible gaps" notes
cmssync/static/picker.js    choosing files by weeks, exam and type (toolbox.js uses it)
cmssync/static/quick.js     "Find a file or action" (Ctrl+K)
cmssync/static/notes.js     writing on PDFs: tools, autosave, eraser, export
cmssync/static/deadlines.js a course's deadlines and exam dates
cmssync/notes.py        stores your notes per file version; makes the annotated copy (pypdf)
cmssync/deadlines.py    finds deadlines in the course pages' text
cmssync/office.py       Windows thumbnails, and PowerPoint / Word / Excel to PDF through Office
tools/notices.py        makes THIRD_PARTY_NOTICES.md, and checks that nothing in the exe is missing from it
tools/version_info.py   the name and version Windows shows for the exe
tools/check_build.py    checks the exe and the zip without running them, prints their SHA-256s
tools/run_tests.py      runs every test suite
tools/bootloader.py     compiles PyInstaller's bootloader for the build on GitHub (see False positives)
tools/start_test.py     starts the built exe once, only on GitHub's servers
tools/folder_build.py   an option: the app as a folder instead of one exe
tools/lock.py           writes requirements-lock.txt for the build on GitHub
tools/make_demo_semester.py   a made-up semester, and the README's pictures taken with it
tools/release_zip.py    makes the release zip, CMSSync.zip: the exe, how to start, the licences
tests/                  a pretend CMS with a made-up course page, and the end-to-end tests
```

**Build the .exe** (on Windows): install Python 3.10+ from python.org (tick *Add to PATH*), then double-click `build.bat`. The result is `dist\CMSSync.exe`, and the release zip `dist\CMSSync.zip`, with READ ME and the licences.

**Before each build:** raise `VERSION` in `cmssync/version.py` and add what changed at the top of `CHANGELOG.md` (short, for students). Everyone sees it once, when the new version starts.

**Run without building:** `run_from_source.bat` (starts `.venv\Scripts\pythonw.exe main.py`: no console window).
Options: `--tray` (start hidden in the tray), `--no-check` (skip the check on this start), `--check` (one quiet check).

**Run the tests:** `.venv\Scripts\python tools\run_tests.py` runs them all. One at a time:
```
python tests/fake_cms.py 9100      (in one window)
python tests/e2e.py                (in another)
python tests/e2e_folders.py        (automatic course folders)
python tests/e2e_matching.py       (which files you have, names, no server needed)
python tests/e2e_bulk.py           (bulk download, cancel, undo batch, no server needed)
python tests/e2e_moved.py          (files you moved, automatic checks, no server needed)
python tests/e2e_home.py           (visits, preview, Office to PDF, no server needed)
python tests/e2e_backup.py         (backups and restore, no server needed)
python tests/e2e_bundle.py         (one PDF, no server needed)
python tests/e2e_toolbox.py        (Export, no server needed)
python tests/e2e_semesters.py      (semesters, renamed main folder; starts its own fake CMS)
python tests/e2e_version.py        (version, What's new, logo and icons in the page, no server needed)
python tests/e2e_pairs.py          (sheet and solution pairs, no server needed)
python tests/e2e_setup.py          (the first-run setup in Edge, needs the fake CMS)
python tests/e2e_uninstall.py      (Remove CMS Sync in Edge, needs the fake CMS)
python tests/e2e_help.py           (Help, the page explanations and the tour in Edge, needs the fake CMS)
python tests/e2e_gaps.py           (possible gaps in a course, no server needed)
python tests/e2e_search.py         (search inside all files, no server needed)
python tests/e2e_layout.py         (folder layouts, reorganizing and undoing, no server needed)
python tests/e2e_greeting.py       (the greeting on Home, streak, Ramadan and Eid, no server needed)
python tests/e2e_missing.py        (without WebView2, Office or Pillow's ImageMath; in Edge, no server needed)
python tests/e2e_security.py       (harmful paths, slow rules, errors without details, no server needed)
python tests/e2e_study.py          (notes, export, studied, deadlines, no server needed)
```

## False positives
Apps made with PyInstaller are sometimes marked "suspicious" by a few antivirus engines. The program that unpacks and starts the exe (the bootloader) is the same in every PyInstaller app, also in the bad ones, so some engines guess. Vague names ("Generic", "AI", "ML", "!ml") are typical for a guess.

### What was flagged

| Version | Engine | Result | Reported | Outcome |
|---|---|---|---|---|
| 1.0.0 | Microsoft | `Trojan:Win32/Wacatac.B!ml` (`!ml`: a guess by machine learning) | 22 December 2026, 8:15 PM, form for software developers, submission ID `213f4fcc-a705-45b5-8b2f-adfbbe427e8c` | waiting (status: Submitted) |
| 1.0.0 | Bkav | `W32.Malware` | 22 December 2026, by email to fpreport@bkav.com | waiting |
| 1.0.0 | SecureAge | `Malicious` | 22 December 2026, by email to secureaplus@secureage.com | 23 December 2026: a false positive, resolved (CatchPulse / APEX). Clears within 72 hours; press Reanalyze on VirusTotal to update |
| 1.0.1 | Bkav | `W32.Malware.B91B1B5C` | not yet for this version | |
| 1.0.1 | SecureAge | `Malicious` | 23 December 2026, in the same email thread | waiting |

### Scans on VirusTotal

| Date | File | Flagged | Engines |
|---|---|---|---|
| 22 December 2026 | [1.0.0](https://www.virustotal.com/gui/file/45c67ae83306cbe05ca157f44c83568fb4d2aa1858d54a244c9013f4bbc3a636), ready-made bootloader | 3 of 66, later that day 3 of 68 | Microsoft `Trojan:Win32/Wacatac.B!ml`, Bkav `W32.Malware`, SecureAge `Malicious` |
| 22 December 2026 | [trial build for 1.0.1](https://www.virustotal.com/gui/file/c492d1845adb3c9e384a5c78a7525152a7c1b8e2a189c3baa3ee2851c6cdefa6), own bootloader, not released | 2 of 66 | Bkav `W32.Malware.AB690D33`, SecureAge `Malicious` |
| 22 December 2026 | [1.0.1](https://www.virustotal.com/gui/file/10812f5eba4046dec24ceef15cbf7e4fca6f2ac2981f0f64d5c8a1d7b5e25147), own bootloader | 2 of 66 | Bkav `W32.Malware.B91B1B5C`, SecureAge `Malicious` |

Microsoft didn't flag the trial build or 1.0.1. The folder variant wasn't scanned: releases stay one exe. Each build has its own SHA-256, so each release needs its own scan.

### What was checked

Before calling 1.0.0 a false positive (22 December 2026):
- The released exe has the same SHA-256 as in the log of its build on GitHub.
- All 61 program files (`.exe`, `.dll`, `.pyd`) inside are identical to those in the official packages, whose SHA-256s are in `requirements-lock.txt`, and in python.org's Python 3.12.10.
- Its bootloader has the same code as the one PyInstaller 6.22.3 publishes. UPX isn't used.
- Microsoft Defender on a PC (signatures 1.467.123.0) found nothing in the file.

### What the build does about it, from 1.0.1 on
- The bootloader is compiled on GitHub from PyInstaller's own source, so it isn't the ready-made one that malware shares. `tools/check_build.py` stops the build if it still is.
- UPX is switched off, and checked.
- A folder variant can be built as an option (*Run workflow*, tick the box). It doesn't unpack itself at every start, which some engines dislike. It isn't used for releases.

### When a version is flagged
1. Compare the file's SHA-256 with the one in the release and in the build's log. If they differ, it isn't our file.
2. Look before you call it false, above all when it's a big engine such as Microsoft or when there are several: repeat the checks above.
3. Report it to the antivirus maker, with the VirusTotal link, the release link and the source link. Microsoft: <https://www.microsoft.com/wdsi/filesubmission> (choose *Software developer*). Others: VirusTotal's [list of contacts](https://docs.virustotal.com/docs/false-positive-contacts).
4. Write it in the table: engine, version, where and when it was reported, and the outcome.
5. Scan again a few days later (*Reanalyze* on VirusTotal). Each new version is a new file, so it may need reporting again.

## Release checklist
What's easy to forget. The build itself checks the version, the bootloader, UPX, the texts, and that Pillow's ImageMath isn't in the exe.

**Before the tag**
- [ ] All tests pass here and on GitHub; the privacy scan of the public tree finds nothing new.
- [ ] `VERSION`, `CHANGELOG.md` and the first line of `tools/READ ME.txt` have the new version. README pictures retaken with the demo semester.
- [ ] Is a Pillow newer than 13.0.0 out (CVE-2026-137940)?

**In the built exe** (the maintainer does this)
- [ ] The helper process for "regex" custom rules works inside the exe: Rules → add a custom rule of the kind *regex* with the pattern `Reading (\d+)` and the name `Text {1}`, then *Try a title* with `Reading 12`. It must say `Text 12`. The pattern `(a+)+$` must be refused as too slow, and the app must go on working.
- [ ] The window and the tray icon show, and "Show in folder" selects the file.

**After the push**
- [ ] When CodeQL has scanned it: the alerts fixed in 1.1.0 are closed. If #29, #35 or #36 are still open, dismiss them as *won't fix* with the comment: "The user picks their own new main or backup folder in this local-only app; Windows, Program Files and the app's own data folders are refused."
- [ ] Scan the released exe on VirusTotal; add the link to the README, the release notes and the table above. The README's download links give the new version (checked logged out).

**A test version (beta)**
- [ ] `VERSION` like `1.1.0-beta.1`: `version.number` puts it before 1.1.0, so testers see What's new again at the final one. Windows' file version has only the numbers.
- [ ] Going back works: run the last release's source and the beta in turns on the same made-up data (settings, notes, deadlines, backups). New kinds of rows must be invisible to the old version, and a setting it knows may never get a value it can't read.
- [ ] Published as a *pre-release*, never "latest": the README's links keep giving the last release. The tagged commit has the new README; the next commit on `main` puts back the README, pictures and user guide of the last release, since that's what the page's download links give.

## How it detects things
* Each CMS file has a permanent ID (`data-contentid`) and an upload timestamp inside its link. A changed timestamp means it was re-uploaded. The new file is downloaded and its SHA-256 fingerprint compared, and only if the content really differs is your copy replaced. (Re-uploads with identical content are ignored.)
* First run: a CMS file counts as "Have it" if a file with the planned name and the same size exists, or exactly one file in that course folder has the same size and type. Otherwise it's downloaded, and if the content turns out identical to a file you have under another name, the duplicate is dropped.
* Waits ~0.7 s between CMS requests to be gentle on the server.

## Where data lives
`%APPDATA%\CMSSync\`: `settings.json`, `cmssync.db`, `cmssync.log`. Delete the folder to reset the app.

## Backups
`cmssync/backup.py`. One zip per semester (`cmssync.db` + `settings.json` with only that semester + `backup.json` with a digest, so nothing is written when nothing changed) plus `(previous)`. A restore is staged in `%APPDATA%\CMSSync\restore`, and `main.py` swaps it in at the next start, before the database is opened. `cmssync/archive.py` makes the full archive zip.

## Semesters
`settings.json` has a record per semester (`semesters`, `active`); `Settings.view(id)` reads `root_folder`, `courses`, `last_sync` and `last_here` from it, everything else is shared. Each has its own database file. The page says which semester it shows with the `X-Semester` header; timers and the tray always use the active one (`cmssync/semesters.py`). Everything that writes files goes through `Syncer.root`, which refuses when a folder that existed is gone.
