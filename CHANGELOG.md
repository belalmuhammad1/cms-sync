# What's new in CMS Sync

The app shows this text: Settings → About → What's new, and once by itself when a new version starts.
Newest first. `VERSION` in `cmssync/version.py` must be the version at the top. Raise both for each release.

## 1.1.0-beta.1 — test version (2026-12-23)

### This is a test version
- It's here to try the new design before everyone gets it. Something may not work yet.
- Please say what you think: what's confusing, what looks wrong, what you miss. Tell the person who sent it to you, or write it at github.com/belalmuhammad1/cms-sync/issues (it's public, so no passwords or student IDs).
- If something breaks, go back to version 1.0.1. Your settings and files stay.

### The new look
- Made to look like a Windows 11 app, in light, dark or like Windows. You choose the text size (Ctrl and +) and how compact the lists are.
- A menu you can fold away, with your courses in it. The top bar has "Find a file or action" (Ctrl + K) and Check now.
- Home shows one tile per course: what's new, how much you've studied and the next deadline.

### Your courses
- A course's page lists its files by week or by type. One click shows a file next to the list, a double click fills the window.
- Deadlines and exam dates are on each course's page. When an announcement mentions a quiz or exam, the app asks if it should add it.
- A sheet and its solution line up side by side.

### Check now
- One sentence says what's new, for example "2 new in Robotics, 1 updated in Signals (Lecture 3: now 32 pages, was 28)". Click "Show" to see exactly those files. While the app is running, a click on its Windows pop-up does the same.
- A failed check stays on the screen, with Try again.

### Export
- The AI toolbox and the exam bundle are now one page. Choose your AI once and the app marks what suits it. "One PDF for me" is for studying or printing, and you can give it your own name.
- "Save to" shows where an export goes, and you can choose another folder. If the name is taken: Replace, Keep both or Cancel.

### Easier
- The setup has eight steps instead of twelve, and suggests the folder you already have.
- Settings are in groups, and save by themselves. Rules and course folders are there too.
- Help has a list you can open one by one.
- Without Microsoft Office or WebView2, the app says what's missing and what still works.

### Under the hood
- Fixes from an automatic security check of the code. You don't have to do anything.
- A part of the picture library that isn't used, and has a known weakness, is no longer in the app.

## 1.0.1 — fewer false virus warnings (2026-12-22)

- Fewer false virus warnings. Some antivirus programs, including Microsoft Defender, wrongly flagged version 1.0.0. The small part that starts the app is now made from its source code for CMS Sync, instead of a ready-made one that many other programs share. A few antivirus programs may still warn, because the app is new and not signed yet.
- Each new version is now started once on GitHub's servers before it's released, to see that it opens.
- Nothing else changed. Your files, settings and notes stay as they are.

## 1.0.0 — first release (2026-12-22)

### Starting
- A setup for new users in twelve short steps: login, folder, courses, a first look, and how the app should run. Close it any time, it goes on from there. "Run setup again" is in Settings.
- "Remove CMS Sync from this PC" at the end of Settings takes away everything the app added to Windows. Your files stay.
- Help inside the app: press F1 or the ? at the top. It explains every feature, has a search, and works without internet.
- A short explanation on each page, and a tour that shows you the main parts.

### Your files
- Finds new and updated files on the CMS, names them and puts them in the right course folder.
- Recognises the files you already have, also after you move or rename them.
- Download one file, the ones you tick, or everything that's waiting. You see the size first and can cancel.
- An updated file never overwrites yours without a trace: the old version is kept, and Activity can undo it.

### Reading and studying
- Read PDFs inside the app: all pages, zoom, search, full window. It remembers where you stopped.
- Highlight, write and draw on PDFs, and export a copy with your notes. Your own file is never changed.
- Side by side: a sheet and its solution in two panes. They're paired by name; you can pair other files too.
- Search inside all your files: results show the page and the sentence, and open right there.
- Exam bundle: one PDF with the lectures, sheets and solutions you pick, with a table of contents you can click.
- Preview PowerPoint, Word and Excel files as PDF when Microsoft Office is installed.
- Possible gaps: a course says when "Sheet 6" or a solution seems to be missing. "Not a gap" hides one for good.
- Tick files as studied. If the CMS updates one later, it says "Updated since you studied".

### AI toolbox
- Choose your AI (Gemini, ChatGPT, Claude or NotebookLM) and get a course ready for it: PDFs or plain text that fit its limits, one folder to upload, or a zip.
- Everything is labelled by type and week, with formula sheets and past exams first, and there are prompts to copy.
- It only makes copies on your PC. You choose what to upload, and where.

### Your folders
- Choose how files are arranged: by course, by type, by week, or your own pattern (Rules → Folder layout).
- Reorganize the files you already have: see every move first, and undo all of them at once.

### Home and deadlines
- Home starts with one line about what matters most: a close exam or deadline, a changed file, or what's new.
- Home shows what's new since your last visit, your next deadlines and one card per course.
- Deadlines are read from course announcements. You can change them and add your own.
- Exam dates with a countdown.

### Semesters and backups
- Each semester has its own folder, files, notes and deadlines. Old semesters stay readable as an archive.
- If you rename or move your main folder, the app asks where it is and carries on.
- One small backup per semester with your notes, ticks, rules and settings, and a restore button.

### The app
- Its own window, an icon near the clock, and automatic checks every few hours.
- Dark and light themes, and keyboard shortcuts (press ?).
- Version number and this list.
