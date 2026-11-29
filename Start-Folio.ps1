param([int]$Port, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    py -3.13 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Install 64-bit Python 3.13 with py.exe, then rerun.' }
}
if (Test-Path -LiteralPath 'wheels') {
    & $python -m pip install --disable-pip-version-check --no-index --find-links wheels -r requirements.txt
} else {
    & $python -m pip install --disable-pip-version-check -r requirements.txt
}
if ($LASTEXITCODE -ne 0) { throw 'Dependency setup failed.' }
# Only the default, previously unused local database is seeded automatically.
if (-not $env:FOLIO_DB -and -not (Test-Path folio.toml) -and -not (Test-Path data/folio.sqlite3)) {
    & $python folio.py demo
    if ($LASTEXITCODE -ne 0) { throw 'Demo initialization failed.' }
}
$serveArgs = @('folio.py','serve')
if ($PSBoundParameters.ContainsKey('Port')) { $serveArgs += @('--port',"$Port") }
if (-not $NoBrowser) { $serveArgs += '--open' }
& $python @serveArgs
exit $LASTEXITCODE
