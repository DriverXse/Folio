# Folio

Folio is a local-first workspace for solo IT consultants, from first inquiry and proposal through work logs, verification, handover, and billing support. The 30-Day IT Reset is an optional starting template; a one-day or custom engagement works too.

**Windows x64 preview 2.0.0-preview.2.** The preview passed 21 service tests and three end-to-end browser scenarios on Windows 11. A separate clean Windows machine without Python has not been tested. Back up existing data before upgrading.

## Requirements

- Windows x64 and CPython 3.13 with pip and the Windows Python launcher.
- A browser for the local UI. If port 18766 is busy, choose a different one with `--port`.
- Internet or a local wheel cache to install dependencies. Folio itself runs offline and binds to loopback.

## Install and run

Clone this repository or download its source archive, then open a terminal in the repository folder. No virtual-environment activation is required.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python launcher.py
```

Open [http://127.0.0.1:18766/](http://127.0.0.1:18766/) if your browser does not open automatically, then create the local owner account. Ctrl+C stops Folio. For fictional data, run `.\.venv\Scripts\python launcher.py --demo` instead. Demo data and login details are separate from the real workspace.

- [Operations, backup and restore](docs/OPERATIONS.md)
- [Editable starters](starters/) and [client handover](docs/HANDOVER.md)
- [Verification results](docs/VERIFICATION-PREVIEW.md), [requirements matrix](docs/REQUIREMENTS.md), and [changelog](CHANGELOG.md)

## Optional development tests

```powershell
.\.venv\Scripts\python -m pip install -r requirements-test.txt
.\.venv\Scripts\python -m unittest discover -s tests -v
```

Playwright and PDF inspection are test dependencies, not requirements for running the app. See the verification notes for browser tests. The repository does not include customer data, live databases, or local credentials.
