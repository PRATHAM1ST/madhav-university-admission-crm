$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Set-Location $projectRoot
if (-not (Test-Path -LiteralPath '.env')) {
    function New-LocalPassword {
        $bytes = New-Object byte[] 18
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        return ([BitConverter]::ToString($bytes)).Replace('-', '').ToLower()
    }
    $dbPassword = New-LocalPassword
    $adminPassword = New-LocalPassword
    $demoPassword = New-LocalPassword
    @("DB_ROOT_PASSWORD=$dbPassword", "ADMIN_PASSWORD=$adminPassword", "UC_DEMO_PASSWORD=$demoPassword", 'FRAPPE_IMAGE=ghcr.io/frappe/crm@sha256:6cc37766cc4ac361c0a163e3b3a2cebf4a14fe189f768249efaaf7c5f4a0393e') | Set-Content -LiteralPath '.env' -Encoding utf8
    New-Item -ItemType Directory -Force '.runtime' | Out-Null
    @("Local development credentials only", "URL: http://localhost:8000/admissions", "Administrator: $adminPassword", "Counsellor: counsellor@example.test", "Manager: manager@example.test", "Demo user password: $demoPassword") | Set-Content -LiteralPath '.runtime/credentials.txt' -Encoding utf8
}
docker compose up -d
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose did not start. Check that Docker Desktop is running.' }
Write-Output 'Starting Admissions Connect. Use docker compose logs -f app to watch installation. Credentials: .runtime/credentials.txt'
