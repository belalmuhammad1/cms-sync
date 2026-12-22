<!-- Copy this into the release. Fill in {VERSION}, {CHANGES}, {SIGNED}, {EXE_SHA256}, {ZIP_SHA256}, {RUN_URL} and {VIRUSTOTAL_URL}. -->
**Download CMSSync.zip below under Assets.** The "Source code" files are only for developers and don't contain the app.

CMS Sync {VERSION}, an unofficial app for GUC students. It logs into the GUC CMS with your own account, downloads your course files, and names and sorts them into your folders. You can read, annotate and search them, and see your deadlines.

## What's new
{CHANGES}

## Start
Download **CMSSync.zip** (the app, READ ME and licences) or only **CMSSync.exe**. Windows 10 or 11, 64-bit.
To remove it: Settings → *Remove CMS Sync from this PC*, then delete the exe.

## Signature
{SIGNED}

<!-- Leave out this section once releases are signed. -->
## If Windows shows a warning
1. On *"Windows protected your PC"*, click **More info**.
2. Click **Run anyway**. You only need to do this once for each version.

| 1. Click More info | 2. Click Run anyway |
|---|---|
| <img src="https://raw.githubusercontent.com/belalmuhammad1/cms-sync/main/docs/smartscreen-1-more-info.png" alt="The Windows warning with the More info link" width="350"> | <img src="https://raw.githubusercontent.com/belalmuhammad1/cms-sync/main/docs/smartscreen-2-run-anyway.png" alt="The same window after More info, with the Run anyway button" width="350"> |

No *Run anyway*? Then Smart App Control is on. It blocks the app until the signed version is out. Please don't turn it off for this app.

**Antivirus warning?** Some antivirus programs, including Microsoft Defender, may wrongly flag CMS Sync because it's new and unsigned. It's been reported as a false positive.

## Why it's safe to run
- **Open source:** anyone can [read the code](https://github.com/belalmuhammad1/cms-sync/tree/v{VERSION}).
- **Built in the open:** GitHub Actions built these files from exactly that code: [see the build]({RUN_URL}).
- **You can check your download:** compare it with the SHA-256 checksums below. In PowerShell: `Get-FileHash CMSSync.zip`
- **VirusTotal scan:** [see the result]({VIRUSTOTAL_URL}).
- **Your password** stays in Windows Credential Manager and is only sent to the GUC CMS.
- **Your data:** the app sends nothing anywhere else.

## Code signing policy
Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org).
Roles, build and privacy: [Code signing policy](https://github.com/belalmuhammad1/cms-sync/blob/main/CODE_SIGNING.md).

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

## SHA-256
```
{EXE_SHA256}  CMSSync.exe
{ZIP_SHA256}  CMSSync.zip
```
Built by GitHub Actions: {RUN_URL}
Source: https://github.com/belalmuhammad1/cms-sync (GPL-3.0-or-later)
