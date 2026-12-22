# Code signing policy

Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org).

**Status:** planned. Releases aren't signed yet; this page describes how signed releases are made once the project is accepted.

## Roles

| Role | Person |
|---|---|
| Authors / committers | [Belal Muhammad](https://github.com/belalmuhammad1) |
| Reviewers (changes from others are reviewed before they're merged) | [Belal Muhammad](https://github.com/belalmuhammad1) |
| Approvers (approve each signing request by hand) | [Belal Muhammad](https://github.com/belalmuhammad1) |

## How a release is made

- Releases are built only by GitHub Actions, from tagged commits in this public repository. Nothing built on someone's own PC is signed.
- Signed: `CMSSync.exe`. The same signed file is in `CMSSync.zip`.
- Not signed again: the parts made by others inside it. They're listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Name and version in a release are those of [CHANGELOG.md](CHANGELOG.md) and of the tag.

## How releases are built

The build is in [.github/workflows/build.yml](.github/workflows/build.yml). It runs on a GitHub-hosted Windows server when a
version tag (`v*`) is pushed, or when it's started by hand, and it has no secrets and only read access to the code. It:

1. installs the exact packages in [requirements-lock.txt](requirements-lock.txt), each checked against its SHA-256;
2. runs every test, and stops if one fails;
3. compiles PyInstaller's bootloader (the part that starts the exe) from its source code, also checked against a SHA-256;
4. builds `CMSSync.exe` with PyInstaller, and `CMSSync.zip` with the exe, READ ME and licences;
5. checks what's inside (name and version in *Properties > Details*, icon, the app's files, no personal data) with `tools/check_build.py`, without starting the exe;
6. starts the exe once, with empty app data, to see that it opens;
7. prints the SHA-256s in its log and keeps both files for 30 days.

Signing isn't connected yet, so releases aren't signed yet. They come from this build; steps 3 and 6 were added after version 1.0.0.

## Privacy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.
It only connects to the GUC CMS address you log into (`cms.guc.edu.eg`), to check and download your own course files. Your password stays in Windows Credential Manager and is only sent to that address.

The app's window is drawn by the **Microsoft Edge WebView2** runtime, which comes from Microsoft with Windows. It shows only the page on your own PC, but Microsoft's own [privacy statement](https://privacy.microsoft.com/privacystatement) applies to that component, as it does to Windows. If Microsoft Office is installed and you ask for it, Office converts files on your PC. The other parts are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); none of them sends anything by itself.

More in the [README](README.md#privacy).

## Something wrong with a signed file?

Please report it as described in [SECURITY.md](SECURITY.md).
