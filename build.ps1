param([string]$Compiler = "ISCC.exe")
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
python demo_akte.py
if ($LASTEXITCODE) { throw "Musterakte fehlgeschlagen" }
python -m unittest test_ausgabe test_wortteil_treffer test_fettdruck
if ($LASTEXITCODE) { throw "Tests fehlgeschlagen" }
python -m PyInstaller --clean --noconfirm CARis.spec
if ($LASTEXITCODE) { throw "Paketierung fehlgeschlagen" }
$test = Start-Process -FilePath "$PSScriptRoot\dist\CARis\CARis.exe" -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
if ($test.ExitCode) { throw "Selbsttest fehlgeschlagen" }
& $Compiler CARis.iss
if ($LASTEXITCODE) { throw "Installer konnte nicht erstellt werden" }
