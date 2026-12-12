param(
  [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$backendDir = Join-Path $projectRoot 'backend'
$frontendDir = Join-Path $projectRoot 'frontend'
$python = Join-Path $backendDir '.venv\Scripts\python.exe'
$frontendUrl = 'http://127.0.0.1:5173'

function Test-LocalPort {
  param([int]$Port)
  $client = [System.Net.Sockets.TcpClient]::new()
  try {
    $task = $client.ConnectAsync('127.0.0.1', $Port)
    return $task.Wait(250) -and $client.Connected
  } catch {
    return $false
  } finally {
    $client.Dispose()
  }
}

function Wait-ForPort {
  param([int]$Port, [string]$ServiceName)
  for ($attempt = 0; $attempt -lt 80; $attempt++) {
    if (Test-LocalPort -Port $Port) { return }
    Start-Sleep -Milliseconds 250
  }
  throw "$ServiceName did not start within 20 seconds."
}

function Get-LocalListenerProcess {
  param([int]$Port)
  $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $listener) { return $null }
  return Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
}

if (-not (Test-Path -LiteralPath $python)) {
  throw "Backend Python was not found: $python"
}

if (-not (Test-Path -LiteralPath (Join-Path $frontendDir 'node_modules'))) {
  throw 'Frontend dependencies are missing. Run npm.cmd install in the frontend folder first.'
}

${backendProcess} = Get-LocalListenerProcess -Port 8002
if ($backendProcess -and $backendProcess.CommandLine -notmatch '(?:^|\s)--reload(?:\s|$)') {
  Stop-Process -Id $backendProcess.ProcessId -Force
  for ($attempt = 0; $attempt -lt 40 -and (Test-LocalPort -Port 8002); $attempt++) {
    Start-Sleep -Milliseconds 250
  }
}

if (-not (Test-LocalPort -Port 8002)) {
  Start-Process -FilePath $python -WorkingDirectory $backendDir -WindowStyle Hidden -ArgumentList @(
    '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8002', '--reload'
  )
  Wait-ForPort -Port 8002 -ServiceName 'Backend service'
}

if (-not (Test-LocalPort -Port 5173)) {
  Start-Process -FilePath 'npm.cmd' -WorkingDirectory $frontendDir -WindowStyle Hidden -ArgumentList @(
    'run', 'dev', '--', '--host', '127.0.0.1', '--port', '5173'
  )
  Wait-ForPort -Port 5173 -ServiceName 'Frontend service'
}

Write-Host "SalesAgent started: $frontendUrl" -ForegroundColor Green
if (-not $NoBrowser) {
  Start-Process $frontendUrl
}
