# Using CMS Sync

The same in short is in the app: press `F1`.

## Getting started

1. Double-click **CMSSync.exe**. CMS Sync opens in its own window (drag it by the top bar), with an icon in the tray near the clock.
   Closing the window keeps it running in the tray; right-click the tray icon for *Open*, *Check now*,
   *Pause automatic checks* and *Quit*. Starting it again just brings the window back.
   (Prefer a browser? Settings → *Open in*.) Settings → *Shortcuts* adds it to the desktop or Start menu.
   (Windows may warn about an unknown app. Click *More info → Run anyway*.)
2. **Settings** page:
   * Log in with your GUC username and password (the same as the CMS pop-up box).
   * Choose your main folder, e.g. `D:\Uni\Semester 5`. Files already there are fingerprinted, so nothing you have gets downloaded again.
   * **Check when the app opens** is on by default; turn it off if you'd rather press *Check now* yourself.
   * **Check automatically while running** and how often (every 1 to 24 hours).
   * Optionally turn on **Check every day**.
3. **Courses** page: your courses are found automatically. Set the folder name for each course (e.g. `ENGR501` → `Engines & Power`). **Auto** means new files download by themselves.
4. **Rules** page: how files are named (see below). Use **Preview changes** before saving.
5. Press **Check now**.
6. Waiting files can be fetched together (the box above the ticks selects all of them on screen): **Download all waiting** (follows the course you picked), or tick some
   and press **Download selected**. You see the number and size first, and can **Cancel** part-way.
   **Activity** undoes one file or the whole batch.

**Home** starts with one line about what matters most now: an exam in the next 3 days, a deadline in the next 2, a studied file that changed, new files, or just a greeting. Click it to go there. Your name, the extras (special days, streak, weekly recap, study tips) and a one-day correction for Ramadan and Eid are in **Settings → Profile**.
Below it, **Home** shows what appeared or changed since your last visit, your next deadlines, and one card per course. Click a card for that course's files, or press its **Download** button.
A visit is the window in front of you for at least 5 seconds; starting in the tray and automatic checks don't count.
**Files** are grouped by CMS week, newest first; click a week to fold it. Click a file to read it on the right: all pages, zoom, fit width / page, thumbnails, search (`Ctrl+F`) and **Expand** (fills the window, `Esc` goes back). A PDF opens where you stopped.
For Office files you see the picture Windows has of the file. With Microsoft Office installed, **Preview as PDF** converts it (your file is only read; the PDF is kept in `%APPDATA%\CMSSync\preview-cache`, at most 500 MB).
The folder button shows the file selected in its folder. The **Seen** column shows `✓ CMS` (opened on the CMS) and `✓ app` (opened here).

**Notes on PDFs:** highlight (four colours), write text, draw with the pen, erase, undo. They're saved as you go, in the app: your PDF is never changed. Double-click a text note to edit it.
**Export annotated copy** saves a new PDF with your notes printed in, next to the original, as `<name> (annotated).pdf`; the app never takes it for a course file. When the CMS updates a file you wrote on, you can look at the old version with your notes, or keep them on the new one. Files with notes have a small pen, and there's an **Annotated** filter.

**Exam bundle:** **Make exam bundle…** (above the files, or next to an exam on Home) puts the files you pick into one PDF: by weeks or up to an exam, by type, with 1, 2, 4 or 6 slides per page, and with your notes if you want. It starts with a clickable table of contents and is saved in `_Bundles` in the course's folder.
**AI toolbox** makes course material ready for an AI: a labelled zip, PDFs under the AI's page and size limits, the same as text, or one flat folder to upload. Office files become PDFs when Office is installed. Exports go to `Documents\CMS Sync exports` (Settings changes that and clears old ones). The app uploads nothing itself; what you upload goes to that AI's company, so check that you may share it.

**Studied:** tick a file when you've studied it. Home shows how many per course; the **Not studied yet** filter shows the rest. If the CMS updates a file you studied, the tick stays and the file says **Updated since you studied** (on Home: "1 to re-check") until you open the new version here or tick it again.
**Deadlines** are read from your courses' announcements and file descriptions during a normal check. Add, change or delete them yourself; a check never undoes that. If a date can't be read you see the text, and can set the date.
**Exams:** enter quiz, midterm and final dates in **Courses**. Home counts down, and the course's card has a gold border in the week before.

**Semesters:** each semester has its own folder, courses, files, deadlines, notes and activity; rules and settings are shared. When the CMS lists a new semester, a banner asks for its number, name and folder. **Start** archives the one before: you can still open it from the menu at the top of the sidebar, write notes and tick files, but nothing is checked or downloaded for it (except **Check once more for late uploads**). Manage them in **Settings → Semesters**.

**Side by side:** a sheet, assignment, quiz or tutorial and its solution are paired by their names (link icon in **Files**). Click it, or the two-column button in the viewer, to see both, each with its own scroll and zoom; the link button there turns their pages together. You write on the left one; *Swap* changes sides. The button also lets you pair any two files of a course, or undo a pair.

**Search** (Ctrl+Shift+F): finds words inside all PDFs of the semester, and inside PowerPoint and Word files once you've previewed them as PDF. A page must have all the words; “quotes” keep words together. Filter by course and type, or tick *All semesters*. Click a result to open that page with the words marked. Scanned pages have no text, so they can't be found. The text is kept in `%APPDATA%\CMSSync\search-*.db`, never in your semester folder.

**Folder layout** (top of **Rules**, for each semester): one folder per course, course → type (`Physics\Lectures`), course → week (`Physics\Week 10`), type → course, everything in one folder with the course in the file name, or your own pattern such as `{course}\{type}\{week}`. You can rename the type folders; quizzes, midterms, finals, their solutions and formula sheets go in `Exams`. A new layout is for new files only, or also for the files you have: then you see every move first, a backup is made, and **Activity** has one **Undo whole reorganization**. Files that aren't from the CMS stay where they are, and so does everything in `_Inbox`.

**Renamed or moved your main folder?** The app never makes it again: checks pause and a banner helps you point to the new place. It compares the files first ("Found 240 of 243 files"), changes nothing on your disk, and Activity has Undo.

**Backups:** each semester has one small zip with your notes, ticks, deadlines, activity, rules and settings: `_CMS Sync backups\Semester 5 backup.zip` in that semester's folder (or a folder you choose in **Settings**, such as OneDrive). It's updated once a day if something changed, and the version before is kept as `(previous)`. An archived semester's zip becomes `Semester 5 final backup.zip`. **Restore from backup…** shows what's inside first, backs up what you have now, and restarts the app. Your password is never in a backup.

**Keyboard:** `Ctrl+R` check now, `/` search, `↑ ↓` select a file, `Space` preview it, `Enter` open it, `← →` / `PgUp PgDn` pages, `+ −` zoom, `Ctrl+F` search in the PDF, `Ctrl+Z` / `Ctrl+Y` undo / redo a note, `Esc` stop writing or close, `?` help.
Each course has its own colour (change it in **Courses**); **Settings → Display** switches dark / light.

## What the labels mean
| Label | Meaning |
|---|---|
| **New** | Downloaded recently (badge stays for 7 days, adjustable) |
| **Updated** | The CMS re-uploaded a file with different content. Yours was replaced and the old copy moved to `_Old versions` |
| **Have it** | You already have this file |
| **Waiting** | Found, but auto is off for that course. Click *Download* |
| **Needs review** | No rule and no CMS category fits, or another file already has that name. *Download* puts it in `_Inbox`; then *Rename* files it (optionally remembered as a rule), or *Looks fine* keeps it as it is. *Rename → Save and download* does both at once |
| **Missing** | It isn't anywhere in your main folder any more (a file you only moved is found again). Click *Download* to get it back |
| **Ignored** | You said don't download it |

## Undo
Every change appears in **Activity** with an **Undo** button:
* Undoing a download sends the file to the Recycle Bin and stops it being downloaded again.
* Undoing an update brings your old version back.
* Undoing a rename puts the file back where it was.

## Naming rules
Each pattern is built from pieces:

| Piece | Example |
|---|---|
| `{n}` | number: *Lecture 7* → `7` |
| `{topic}` | text after `:` or ` - `: *Lecture 8: Vectors* → `Vectors` |
| `{extra}` | other words after the number: *Lecture 3 with examples* → `with examples` |
| `{exam}` | `Quiz 2` / `Midterm` / `Final` (formula sheets) |
| `{title}` | the cleaned CMS title |
| `{x\|default}` | use *default* if x is empty, e.g. `{extra\|Description}` |
| `{1}`, `{2}` | parts captured by a regex custom rule |

The app removes CMS noise like `(Exercise)`, `[Updated]`, `_` and `:`, and recognises `Solution`, `(Solution)`, `Solutions` and `(With Solutions)` as a solution file.

Order of rules: **custom rules → ignored categories → per-course patterns → default patterns → CMS category**.
A title with no type word (*bonus*, *Sample Exam Problems*) keeps its name: category *Project* goes in `Project`, every other category in the course folder.

Examples:
* Default: `Sheet 7(Solution) [Updated]` → `Sheet 7 Solution.pdf`
* Per-course pattern `Sheet {n} - {topic}`: `Sheet 8 - Gears and Couplings` → `Sheet 8 - Gears and Couplings.pdf`
* Custom rule *contains* `Bonus` → name `{title}`, folder `Extra`
