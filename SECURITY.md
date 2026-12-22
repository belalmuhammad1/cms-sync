# Security

## Reporting a problem

Please don't open a public issue. On this repository's page, choose **Security → Report a vulnerability**: only the
maintainer can read it (GitHub's private vulnerability reporting).

Helpful: the version (Settings → About), what you did, what happened, and what someone could do with it.
**Never include your GUC password**, and leave out your username, course files and `settings.json`.

You'll get an answer as soon as possible; this is a student project, so please allow a few days.

## Supported versions

Only the latest release gets fixes.

## What matters most here

- The password leaving Windows Credential Manager for anything except the login at `cms.guc.edu.eg`.
- Another program or website reaching the local dashboard (it listens on `127.0.0.1` only and needs a token that changes at every start).
- A file from the CMS being written outside the main folder, or running by itself.
