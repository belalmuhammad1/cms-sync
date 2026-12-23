# Using CMS Sync

What it needs: Windows 10 or 11 (64-bit), and Microsoft Edge WebView2 for the window (without it, the app opens in your browser). Microsoft Office is optional, Python isn't needed.

The same in short is in the app: press `F1`.

## Getting started

1. Double-click **CMSSync.exe**. CMS Sync opens in its own window (drag it by the top bar), with an icon near the clock.
   Closing the window keeps it running there; right-click the icon for *Open*, *Check now*, *Pause automatic checks* and *Quit*. Starting it again just brings the window back.
   (Windows may warn about an unknown app. Click *More info → Run anyway*.)
2. The **setup** leads you through eight short steps: login, semester and folder, folder layout and file names, courses, a first check, automatic checks and backups. Nothing downloads until you choose it. Files you already have are recognised. Close it any time: it goes on from there. *Run setup again* is in **Settings → About**.
3. Press **Check now** (`Ctrl+R`). The bar at the top says which course it's reading, then one sentence says what's new: *2 new in Robotics, 1 updated in Signals (Lecture 3: now 32 pages, was 28)*. **Show** opens exactly those files. The Windows pop-up says the same, and a click on it opens them too.
4. Waiting files can be fetched together: **Download all waiting** (follows the course you picked), or tick some and press **Download selected**. You see the number and size first, and can **Cancel** part-way.

**The menu** on the left has Home, Courses, Search and Export, with your semester and Settings at the bottom. The button above it makes it small.
**Find a file or action** (`Ctrl+K`): type a file, a course or something to do, then `↑ ↓` and `Enter`.

**Home** starts with one line about what matters most now: an exam in the next 3 days, a deadline in the next 2, a studied file that changed, new files, or just a greeting. Click it to go there. Your name and the extras (special days, streak, weekly recap, study tips) are in **Settings → Account**.
Next to it is what's new or updated since your last visit and your next deadline. Below, one tile per course: how much you've studied, the next deadline and what's waiting. A gold edge means an exam within a week.
A visit is the window in front of you for at least 5 seconds; starting near the clock and automatic checks don't count.

**A course's page** lists its files by CMS week or by type; click a week to fold it. Click a file to read it next to the list, double-click it for the whole window (`Esc` goes back): all pages, zoom, fit width / page, thumbnails, search (`Ctrl+F`). A PDF opens where you stopped. **…** has *Open in its own program*, *Rename*, *Ignore*, *Copy path* and *Details*.
For Office files you see the picture Windows has of the file. With Microsoft Office installed, **Preview as PDF** converts it, and without it the panel says so and *Open* still works (your file is only read; the PDF is kept in `%APPDATA%\CMSSync\preview-cache`, at most 500 MB).

**Notes on PDFs:** highlight (four colours), write text, draw with the pen, erase, undo. They're saved as you go, in the app: your PDF is never changed. Double-click a text note to edit it.
**Export annotated copy** saves a new PDF with your notes printed in, next to the original, as `<name> (annotated).pdf`; the app never takes it for a course file. When the CMS updates a file you wrote on, you can look at the old version with your notes, or keep them on the new one. There's an **Annotated** filter.

**Export** has three steps: what to include (up to an exam, the whole course, or weeks you choose), which AI you'll use, and what to make: a labelled zip, PDFs under the AI's page and size limits, the same as text, or one flat folder to upload. What suits your AI is marked *Recommended*. Office files become PDFs when Office is installed.
**One PDF for me** joins everything in one PDF for studying or printing: a table of contents you can click, 1, 2, 4 or 6 slides per page, your notes if you want, or only the pages you wrote on. Give it your own name if you like; empty means the course and the exam or weeks.
**Save to**, above Make, shows where the export goes: `Documents\CMS Sync exports`, unless you change that in **Settings → AI** (old exports are cleared there too). **Change…** picks another folder; the app remembers it for this course, and for the courses where you didn't choose one. **Reset to default** goes back. It can't be inside a semester's folder, in Windows' or Program Files' folders, or where CMS Sync keeps its own data. If an export with the same name is there already, you choose: **Replace** (the old files go to the Recycle Bin), **Keep both** or **Cancel**. Afterwards, **Open folder** and **Show file** take you to it. The app uploads nothing itself; what you upload goes to that AI's company, so check that you may share it.

**Studied:** tick a file when you've studied it. The **Not studied** filter shows the rest. If the CMS updates a file you studied, the tick stays and the file says **Updated since you studied** until you open the new version here or tick it again.
**Deadlines** come from your course announcements and file descriptions during a normal check, and from dates you add. They're at the top of each course's page: **All deadlines** opens the list, where you add, change or delete them; a check never undoes that. If a date can't be read you see the text, and can set the date.
**Exams:** add quiz, midterm and final dates in the same place. When an announcement mentions one with a date, the course asks *Add as Quiz 2?* with *Edit* and *Ignore*. CMS Sync only reads your course pages, so exam schedules and seat numbers aren't in it.

**Semesters:** each semester has its own folder, courses, files, deadlines, notes and activity; rules and settings are shared. When the CMS lists a new semester, a banner asks for its number, name and folder. **Start** archives the one before: you can still open it from the box at the bottom of the menu, write notes and tick files, but nothing is checked or downloaded for it (except **Check once more for late uploads**). Manage them in **Settings → Semesters**.

**Settings** save by themselves. **Checks**: when the app opens, every few hours, or every day. **Folders & rules**: your main folder, each course's folder and colour, *Auto* (new files download by themselves), the folder layout and the file names. **Appearance**: light, dark or like Windows, text size, and compact lists.

**Side by side:** a sheet, assignment, quiz or tutorial and its solution are paired by their names. The two-column button above the page shows both, each with its own scroll and zoom. You write on the left one; **…** there has *Turn pages together*, *Swap* and *They don't belong together*. The button also lets you pair any two files of a course.

**Search** (Ctrl+Shift+F): finds words inside all PDFs of the semester, and inside PowerPoint and Word files once you've previewed them as PDF. A page must have all the words; “quotes” keep words together. Filter by course and type, or tick *All semesters*. Click a result to open that page with the words marked. Scanned pages have no text, so they can't be found. The text is kept in `%APPDATA%\CMSSync\search-*.db`, never in your semester folder.

**Folder layout** (**Settings → Folders & rules**, for each semester): one folder per course, course → type (`Physics\Lectures`), course → week (`Physics\Week 10`), type → course, everything in one folder with the course in the file name, or your own pattern such as `{course}\{type}\{week}`. You can rename the type folders; quizzes, midterms, finals, their solutions and formula sheets go in `Exams`. A new layout is for new files only, or also for the files you have: then you see every move first, a backup is made, and **Activity** has one **Undo whole reorganisation**. Files that aren't from the CMS stay where they are, and so does everything in `_Inbox`.

**Renamed or moved your main folder?** The app never makes it again: checks pause and a banner helps you point to the new place. It compares the files first ("Found 240 of 243 files"), changes nothing on your disk, and Activity has Undo.

**Backups:** each semester has one small zip with your notes, ticks, deadlines, activity, rules and settings: `_CMS Sync backups\Semester 5 backup.zip` in that semester's folder (or a folder you choose in **Settings**, such as OneDrive). It's updated once a day if something changed, and the version before is kept as `(previous)`. An archived semester's zip becomes `Semester 5 final backup.zip`. **Restore from backup…** shows what's inside first, backs up what you have now, and restarts the app. Your password is never in a backup.

**Keyboard:** `Ctrl+K` find a file or action, `Ctrl+R` check now, `Ctrl+Shift+F` search inside files, `/` find a file by name, `↑ ↓` select a file, `Space` show it next to the list, `Enter` read it in the whole window, `← →` / `PgUp PgDn` pages, `+ −` zoom, `Ctrl+F` search in the PDF, `Ctrl+Z` / `Ctrl+Y` undo / redo a note, `Ctrl +` / `Ctrl −` / `Ctrl 0` text size, `Esc` stop writing or close, `F1` help, `?` shortcuts.

## What the labels mean
| Label | Meaning |
|---|---|
| **New** | New on the CMS since your last visit, downloaded or not |
| **Updated** | The CMS re-uploaded a file with different content. Yours was replaced and the old copy moved to `_Old versions` |
| *(no label)* | You have this file |
| **Waiting** | Found, but auto is off for that course. Click *Download* |
| **Needs review** | No rule and no CMS category fits, or another file already has that name. *Download* puts it in `_Inbox`; then *Rename* files it (optionally remembered as a rule), or *Looks fine* keeps it as it is. *Rename → Save and download* does both at once |
| **Missing** | It isn't anywhere in your main folder any more (a file you only moved is found again). Click *Download* to get it back |
| **Ignored** | You said don't download it |

## Undo
Every change appears in **Activity** (the clock at the top) with an **Undo** button:
* Undoing a download sends the file to the Recycle Bin and stops it being downloaded again.
* Undoing an update brings your old version back.
* Undoing a rename puts the file back where it was.

## Naming rules
They're in **Settings → Folders & rules**; patterns and your own rules are under *Advanced*. A change is saved at once, says which files it renames, and can be undone. Files you already have keep their names.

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
