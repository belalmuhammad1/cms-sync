# Contributing

Thanks for helping. CMS Sync is a small student project, so answers can take a few days.

**Everything here is public.** Never post your GUC password, username, student ID, course files or `settings.json`.

## Report a bug or suggest a change

Open an [issue](https://github.com/belalmuhammad1/cms-sync/issues/new/choose) and choose the form that fits. For a security problem, use the private way in [SECURITY.md](SECURITY.md).

## Change the code

1. For anything bigger than a small fix, open an issue first, so we can agree on it.
2. Start the app from source: see [Building from source](README.md#building-from-source). What each file does is in the [developer notes](docs/developer-notes.md).
3. Keep changes small and in the style of the code around them. Texts in the app are short, plain English.
4. Run all tests (Windows and Microsoft Edge are needed; no CMS account is used, the tests bring their own pretend CMS):
   ```
   .venv\Scripts\python tools\run_tests.py
   ```
5. Open a pull request that says what changes for the person using the app.

Use only made-up courses, names and files in tests and pictures, never real ones. `tools/make_demo_semester.py` makes a demo semester for pictures.

By contributing you agree that your work is published under the project's licence, [GPL-3.0-or-later](LICENSE).
