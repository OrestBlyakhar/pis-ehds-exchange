[CmdletBinding()]
param(
    [string]$PostgresBin = "$env:ProgramFiles\PostgreSQL\16\bin",
    [ValidateRange(1024, 65535)][int]$DatabasePort = 55433,
    [ValidateRange(1024, 65535)][int]$BackendPort = 18000,
    [ValidateRange(1024, 65535)][int]$FrontendPort = 15173,
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $root 'frontend'
$data = Join-Path $root '.pis-demo'
$cluster = Join-Path $data 'postgres'
$python = Join-Path $root '.venv\Scripts\python.exe'
$vite = Join-Path $frontend 'node_modules\vite\bin\vite.js'
$pgCtl = Join-Path $PostgresBin 'pg_ctl.exe'
$initDb = Join-Path $PostgresBin 'initdb.exe'
$backendUrl = "http://127.0.0.1:$BackendPort"
$frontendUrl = "http://127.0.0.1:$FrontendPort"

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable exited with code $LASTEXITCODE."
    }
}

function Wait-Http {
    param([string]$Url, [System.Diagnostics.Process]$Process, [string]$Log)
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($Process.HasExited) { break }
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200) { return }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    throw "Could not reach $Url. See $Log."
}

Push-Location $root
try {
    foreach ($binary in @($pgCtl, $initDb)) {
        if (-not (Test-Path -LiteralPath $binary -PathType Leaf)) {
            throw "PostgreSQL 16 tools missing. Set -PostgresBin to its bin directory."
        }
    }

    $node = (Get-Command node.exe).Source
    if (-not (Test-Path -LiteralPath $python)) {
        Invoke-Checked (Get-Command python.exe).Source @('-m', 'venv', '.venv')
    }
    & $python -c 'import fastapi, uvicorn, psycopg, bcrypt, jwt'
    if ($Install -or $LASTEXITCODE -ne 0) {
        Invoke-Checked $python @('-m', 'pip', 'install', '-r', 'backend/requirements.txt')
    }
    if ($Install -or -not (Test-Path -LiteralPath $vite)) {
        Invoke-Checked (Get-Command npm.cmd).Source @('--prefix', $frontend, 'ci', '--no-fund', '--no-audit')
    }

    New-Item -ItemType Directory -Path $data -Force | Out-Null
    $secretFile = Join-Path $data 'demo-secret.txt'
    if (-not (Test-Path -LiteralPath $secretFile)) {
        if (Test-Path -LiteralPath (Join-Path $cluster 'PG_VERSION')) {
            throw "Missing $secretFile for the existing demo database."
        }
        Set-Content -LiteralPath $secretFile -Encoding ascii -Value ([guid]::NewGuid().ToString('N'))
    }
    $secret = (Get-Content -LiteralPath $secretFile -Raw).Trim()

    if (-not (Test-Path -LiteralPath (Join-Path $cluster 'PG_VERSION'))) {
        Invoke-Checked $initDb @('-D', $cluster, '-U', 'pis', '-A', 'scram-sha-256', '--encoding=UTF8', '--locale=C', "--pwfile=$secretFile")
    }
    $pgLog = Join-Path $data 'postgres.log'
    Invoke-Checked $pgCtl @('-D', $cluster, '-l', $pgLog, '-o', "-h 127.0.0.1 -p $DatabasePort", '-w', 'start')
    $startedDatabase = $true

    $env:DATABASE_URL = "postgresql://pis:${secret}@127.0.0.1:${DatabasePort}/postgres"
    $env:APP_DATABASE_URL = "postgresql://pis_app:pis@127.0.0.1:${DatabasePort}/postgres"
    $env:AUTH_SECRET = [guid]::NewGuid().ToString('N')
    $env:PSEUDONYM_SECRET = $secret
    $env:PIS_BACKEND_URL = $backendUrl

    Push-Location (Join-Path $root 'backend')
    try {
        @"
from app.db import apply_schema, connect
from app.seed import load_demo

with connect() as connection:
    apply_schema(connection)
    print("Synthetic fixture:", load_demo(connection))
"@ | & $python -
        if ($LASTEXITCODE -ne 0) { throw 'Could not initialize the demo database.' }
    } finally {
        Pop-Location
    }

    $backendLog = Join-Path $data 'backend.err.log'
    $backend = Start-Process -FilePath $python -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', $BackendPort) -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardError $backendLog -RedirectStandardOutput (Join-Path $data 'backend.log')
    Wait-Http "$backendUrl/health" $backend $backendLog

    $frontendLog = Join-Path $data 'frontend.err.log'
    $ui = Start-Process -FilePath $node -ArgumentList @('node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', $FrontendPort, '--strictPort') -WorkingDirectory $frontend -WindowStyle Hidden -PassThru -RedirectStandardError $frontendLog -RedirectStandardOutput (Join-Path $data 'frontend.log')
    Wait-Http "$frontendUrl/health" $ui $frontendLog
    Wait-Http $frontendUrl $ui $frontendLog

    Write-Host "Frontend: $frontendUrl"
    Write-Host "Backend:  $backendUrl/docs"
    Write-Host "PostgreSQL: 127.0.0.1:$DatabasePort"
    Write-Host 'Keep this window open for the demo. Press Ctrl+C to stop.'
    while (-not $backend.HasExited -and -not $ui.HasExited) {
        Start-Sleep -Seconds 1
    }
    throw "A server exited. See the logs in $data."
} finally {
    try {
        foreach ($process in @($ui, $backend)) {
            if ($process -and -not $process.HasExited) {
                Stop-Process -InputObject $process -ErrorAction SilentlyContinue
            }
        }
        if ($startedDatabase) {
            Invoke-Checked $pgCtl @('-D', $cluster, '-m', 'fast', '-w', 'stop')
        }
    } finally {
        Pop-Location
    }
}
