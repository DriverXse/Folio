# Start Folio on Windows

Extract the entire Windows x64 ZIP into a new writable folder. Double-click **Start Folio.cmd**. The launcher uses the Python runtime included beside it. A browser opens at http://127.0.0.1:18766/. Keep the console open while working.

1. Set up the owner locally. Save the one-time recovery key in your password manager, then sign in.
2. In Practice, save your consultant profile. Add a client and their business or purchasing reference.
3. Add an inquiry or start an engagement directly. To use a proposal, save a draft, review its PDF, record customer acceptance and start the engagement.
4. In the engagement, use Log work or Time & billing. Enter active, waiting and billable minutes separately. Under Reports, finalize the customer copy and download its PDF, HTML, JSON or CSV.

**Stop Folio.cmd** stops only the real workspace in this folder. Launch again to reopen the same data. Ctrl+C in its console also stops it. For a separate fictional workspace, double-click **Start Fictional Demo.cmd**. The console shows the local file containing generated demo sign-ins. Its port is 18767. Stop the demo with Ctrl+C in its own console or run `"Stop Folio.cmd" --demo`.

The bundled launcher always uses this folder's data directory. If the port is occupied, run `"Start Folio.cmd" --port 18768` from Command Prompt. A second click while the same workspace is running reports that the copy is already open.

See [operation and recovery](docs/OPERATIONS.md), [client handover](docs/HANDOVER.md), [test results](docs/VERIFICATION-PREVIEW.md) and the [requirements matrix](docs/REQUIREMENTS.md). Use the preview separately. Cutover requires the owner's approval.

