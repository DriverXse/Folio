# Installation, operation, update and recovery

## Installation and daily operation

Use a supported x64 Windows desktop with a local browser and an owner-controlled writable folder. Extract the full archive. Start Folio.cmd uses runtime/python.exe. First run creates data/folio.sqlite3. Start Fictional Demo.cmd uses demo-data instead. Open the reported loopback address if a browser does not open. Start real and demo on different ports. Use one Windows user profile and protect the folder with the normal Windows account and disk permissions.

The first owner enrolls once on a new database. Save the displayed recovery key privately. Owner recovery requires both the named account and its recovery key, rotates the key, and invalidates that owner's existing sessions. An upgraded installation keeps its accounts. For a restored legacy copy with no practice administrator, its local installation custodian can assign an existing trusted account with the bundled runtime command below.

```cmd
runtime\python.exe folio.py --db recovery\folio.sqlite3 workspace-admin TRUSTED_USERNAME
```

After signing in, use Manage owner recovery key in Practice to enroll or rotate a migrated owner’s key. It requires the current password.

Use Practice for identity, proposals and billing. Manage engagement access under Setup to assign a client owner, approver, operator or temporary consultant. Record decision authority separately. After handover the client owner can revoke the consultant. Sign in as a named customer account to continue working and exporting. Ordinary evidence belongs in customer-controlled storage. Enter its approved reference and human-readable shareable facts. Review text before sharing.

Archive and restore items from Directory. Archived records retain their history. The status filter selects active, archived or all work. An archived client makes its engagements appear under archived. Restore the client and any individually archived engagements to resume.

## Local backup and restore

Double-click Backup Folio.cmd in the real workspace. It takes a consistent SQLite snapshot and verifies it by restoring a separate copy. The console prints the resulting timestamped .folio path under backups. These sensitive files contain all clients, notes, access grants, hashed credentials, session-signing material, the practice profile, prices, finalized PDFs and financial history. Store them under the owner's access controls. They are outside every release and build archive.

Double-click Restore Folio Copy.cmd. Enter the full .folio path. Folio checks archive inventory, format version, SHA-256, SQLite integrity, foreign keys and schema before copying into a fresh recovery directory. The original file and current workspace stay separate. Legacy SQLite-format backups also undergo database integrity checks. For repeatable command-line operation:

```cmd
runtime\python.exe folio.py --db data\folio.sqlite3 backup backups\before-update.folio
runtime\python.exe folio.py --db recovery\pilot.sqlite3 restore backups\before-update.folio
runtime\python.exe folio.py --db recovery\pilot.sqlite3 serve --port 18769 --open
```

Inspect the restored records, signed-in roles, accepted quote, time and saved statement. Stop this recovery process with Ctrl+C in its own console. The archive covers the database. Keep launcher options, optional local CLI configuration and owner recovery key separately. Demo credentials are local to the demo. The standalone handover ZIP contains only selected external report snapshots for assigned engagements of one client. Extract it and open index.html offline. It supports reading and transferring customer documents. Restoring accounts, notes, decisions, time or billing records requires the full local backup.

## Update and rollback

1. Back up the current workspace with its compatible version. Retain the prior program and database together.
2. Extract the preview to a fresh directory. Restore a backup to a **new** database in that directory. Use a distinct port. The launcher also takes a verified backup before migrating an older recognized schema.
3. Start the candidate and verify records and exports. Compare the baseline and candidate on fictional fixtures. Never run a prior binary against an upgraded schema.
4. A live cutover is a separate owner decision. At an approved cutover, quiesce work, take a final backup and repeat the restore and checks. For rollback, reopen the preserved old binary and old database. Reconcile any work entered since cutover before switching.
5. To discard an experimental change, re-extract the previous versioned source checkpoint or package to a fresh directory. No Windows service, registry entry, PATH change or machine restart is required.

## Reproduce the Windows package

Download the official Python 3.13.15 x64 embeddable archive as python-embed.zip on a build machine. Obtain the pinned Windows wheels and run the packager from a clean source checkout. The script checks each digest, extracts the runtime and dependencies into the package, and records the SHA-256 of every payload file.

```powershell
py -3.13 -m pip download --only-binary=:all: --dest wheels -r requirements.txt
py -3.13 scripts/windows_package.py Folio-Windows-x64.zip python-embed.zip wheels
Get-FileHash Folio-Windows-x64.zip -Algorithm SHA256
```

The release uses the PSF Windows embeddable distribution and the licenses supplied in each dependency. The proposed project license covers Folio source. See the package's runtime/license.txt and distribution metadata for bundled components.


