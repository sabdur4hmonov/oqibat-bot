[CmdletBinding()]
param([switch]$Offline)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Uv = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue
Push-Location -LiteralPath $Root
try {
    if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
        Write-Host "Python 3.12 muhiti yaratilmoqda."
        if ($Uv) {
            & $Uv.Source venv --no-python-downloads --python 3.12 .venv
        } else {
            & py -3.12 -m venv .venv
        }
        if ($LASTEXITCODE -ne 0) { throw 'venv failed' }
    }
    Write-Host "Kerakli paketlar o’rnatilmoqda."
    if ($Uv) {
        & $Uv.Source pip install --python $Python -r requirements.txt
    } else {
        & $Python -m pip install -r requirements.txt
    }
    if ($LASTEXITCODE -ne 0) { throw 'Package installation failed' }

    if (-not (Test-Path -LiteralPath '.env')) {
        $Config = [IO.File]::ReadAllText((Join-Path $Root '.env.example'))
        if (-not $Offline) {
            Write-Host "BotFather bergan tokenni kiriting. Token ekranda ko’rinmaydi."
            $Secret = Read-Host -Prompt 'BOT_TOKEN' -AsSecureString
            $Pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secret)
            try {
                $Token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Pointer)
                if ($Token -cnotmatch '^[1-9][0-9]*:[A-Za-z0-9_-]+$' -or
                    $Token -ceq '123456789:replace_with_your_botfather_token') {
                    Write-Host "Token formati noto’g’ri. BotFather bergan tokenni tekshiring."
                    exit 1
                }
                $OwnerId = Read-Host -Prompt 'OWNER_ID (Telegram raqamli ID)'
                $Instagram = (Read-Host -Prompt 'INSTAGRAM_HANDLE (hali yo’q bo’lsa Enter bosing)').Trim()
                $Instagram = $Instagram -replace '^@', ''
                if ($OwnerId -cnotmatch '^[1-9][0-9]*$' -or
                    ($Instagram -and $Instagram -cnotmatch '^[A-Za-z0-9_.]{1,30}$')) {
                    Write-Host "ID yoki Instagram nomi formati noto’g’ri."
                    exit 1
                }
                $Config = $Config -replace '(?m)^BOT_TOKEN=.*$', "BOT_TOKEN=$Token"
                $Config = $Config -replace '(?m)^OWNER_ID=.*$', "OWNER_ID=$OwnerId"
                # Empty keeps the handle blank: the bot never advertises an unclaimed account.
                $Config = $Config -replace '(?m)^INSTAGRAM_HANDLE=.*$', "INSTAGRAM_HANDLE=$Instagram"
            } finally {
                [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Pointer)
                $Secret.Dispose()
                Remove-Variable Token -ErrorAction SilentlyContinue
            }
        }
        $Stream = [IO.File]::Open((Join-Path $Root '.env'), [IO.FileMode]::CreateNew)
        try {
            $Bytes = [Text.Encoding]::UTF8.GetBytes($Config)
            $Stream.Write($Bytes, 0, $Bytes.Length)
        } finally {
            $Stream.Dispose()
            Remove-Variable Config,Bytes -ErrorAction SilentlyContinue
        }
        Write-Host ".env yaratildi. BOT_USERNAME ni BotFather bergan nom bilan tekshiring."
    } else {
        Write-Host "Mavjud .env saqlandi."
    }

    Write-Host "Baza yangilanmoqda."
    & $Python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'alembic failed' }
    if ($Offline) {
        & $Python scripts/check_env.py --offline
    } else {
        & $Python scripts/check_env.py
    }
    exit $LASTEXITCODE
} catch {
    Write-Host "Sozlash tugamadi. Python 3.12, internet, loyiha ruxsatlari yoki baza sozlamasini tekshiring."
    exit 1
} finally {
    Pop-Location
}
