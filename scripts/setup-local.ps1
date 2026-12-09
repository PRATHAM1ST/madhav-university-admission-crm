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
    @("DB_ROOT_PASSWORD=$dbPassword", "ADMIN_PASSWORD=$adminPassword", "UC_DEMO_PASSWORD=$demoPassword") | Set-Content -LiteralPath '.env' -Encoding utf8
    New-Item -ItemType Directory -Force '.runtime' | Out-Null
    @("Local development credentials only", "Administrator: $adminPassword", "Counsellor: counsellor@example.test", "Manager: manager@example.test", "Demo user password: $demoPassword") | Set-Content -LiteralPath '.runtime/credentials.txt' -Encoding utf8
}
docker compose up -d
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose did not start. Check that Docker Desktop is running.' }
Write-Output 'Starting Admissions Connect. Follow installation with docker compose logs -f app. Generated credentials are in .runtime/credentials.txt; custom credentials are in .env.'
