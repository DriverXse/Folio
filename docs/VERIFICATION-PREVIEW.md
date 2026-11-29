# Windows preview verification · 2026-11-29

Windows 11 Home x64 build 26300, Python 3.13.15, SQLite 3.50.4, Edge 158.0.4370.45. The development and packaged tests used disposable fictional clients. The established installation and its database were outside the test paths.

| Check | Observed result |
|---|---|
| Original installation source copied to a sibling | All 10 original service tests passed before editing; the original Edge suite also passed |
| Preview service suite | 21 tests passed, including the original ten. Coverage includes owner recovery, account invalidation, client and engagement isolation, immutable offers and statements, archived records, caps, approved expenses, rates, milestones, adjustments, templates and restore integrity |
| Delivery browser regression | Passed at 1280 px and 360 px, including failed saves and retry, Folio-only restart and client continuity. Eight external PDFs plus one internal control printed and checked |
| Hourly engagement | Alder Desk inquiry, declined draft, accepted revision, one-day engagement, live sample check, separate waiting time, approved expense, handover PDF and billing CSV. The statement totaled USD 108 |
| Fixed-fee engagement | Birch Sites two-site reset, late access, client-approved change, Harbor live test, Ridge walkthrough, outstanding condition and conditional handover. The USD 100 milestone billed independently of time |
| Capped engagement | Cedar Office reached its USD 100 cap. Repeat submissions recovered the committed outcome. A USD 10 linked credit left the original statement intact |
| Full recovery and rollback | Restored all three engagements to a second package extraction, opened the prior restricted note, client decision, accepted quote, time and the exact finalized statement and handover PDFs. A separate v1 exercise opened the restored pre-migration handover using the archived v1 application |
| Standalone export | The customer ZIP opened in an offline browser from a second extraction with no server for that copy. Tests checked customer isolation, internal fields, restricted links and the internal positive control |
| Windows package | Manifest and SHA-256 for every payload file, two independent extractions, bundled interpreter, real/demo separation, stop/relaunch, saved account and client. Launcher test removes system Python from PATH and sets invalid PYTHONHOME/PYTHONPATH |
| Clean OS gate | **Unverified.** This host already has Python and Folio. It has no Windows Sandbox launcher or available clean test VM. Internet was not disabled machine-wide. A clean disconnected Windows machine with no Python remains a release gate before cutover |

## Reproduce

From source with the test environment activated:

```powershell
python -m unittest discover -s tests -v
python tests/browser_acceptance.py --out evidence/regression
python tests/browser_commercial.py --out evidence/practice --package PATH_TO_WINDOWS_ZIP
python tests/packaged_windows.py PATH_TO_WINDOWS_ZIP
python tests/rollback_baseline.py PATH_TO_V1_SOURCE_CHECKPOINT
```

The build archive holds the exact test output, fictional PDF and CSV samples, desktop/mobile screenshots, the source baseline and the release checksum. The requirements matrix gives feature-level coverage. Before a production cutover, repeat the clean OS gate and obtain the owner's approval.

