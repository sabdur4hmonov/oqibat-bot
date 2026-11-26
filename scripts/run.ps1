[CmdletBinding()]
param([switch]$Check)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $Root '.env') -PathType Leaf)) {
    Write-Host "Avval scripts/setup.ps1 ni ishga tushiring."
    exit 1
}

Push-Location -LiteralPath $Root
try {
    . (Join-Path $Root '.venv\Scripts\Activate.ps1')
    # After `git pull` the database may need new tables/columns; this is a no-op otherwise.
    Write-Host "Baza yangilanishi tekshirilmoqda."
    & $Python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Bazani yangilab bo’lmadi. Xato matnini nusxalab yuboring."
        exit 1
    }
    if ($Check) {
        Write-Host "Mahalliy sozlamalar va baza tekshirilmoqda."
        & $Python -m bot --check
    } else {
        Write-Host "Bot ishga tushmoqda. To’xtatish uchun Ctrl+C bosing."
        & $Python -m bot
    }
    exit $LASTEXITCODE
} catch {
    Write-Host "Botni ishga tushirib bo’lmadi. .env va virtual muhitni tekshiring."
    exit 1
} finally {
    Pop-Location
}
