param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('setup', 'start', 'stop', 'status', 'ready', 'logs', 'credentials', 'bootstrap-admin', 'initialize-airflow', 'migrate-registry', 'recreate-airflow', 'verify-focused', 'verify-browser', 'verify-full', 'recover-verification')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$RepositoryRoot = Split-Path -Parent $PSScriptRoot
$EnvironmentFile = Join-Path $RepositoryRoot 'airflow/.env'
$IdentityDirectory = Join-Path $RepositoryRoot 'airflow/.identity'
$IdentityFile = Join-Path $IdentityDirectory 'credentials.json'
$RealmFile = Join-Path $IdentityDirectory 'realm-dataris.json'
$WebPidFile = Join-Path $RepositoryRoot '.cache/dataris-web.pid'
$env:UV_PROJECT_ENVIRONMENT = Join-Path $RepositoryRoot '.venv-app'

if ($Action -ne 'setup' -and -not (Test-Path -LiteralPath $EnvironmentFile -PathType Leaf)) {
    throw 'Create airflow/.env from airflow/.env.example and set the deployment secrets and pilot paths.'
}

function Get-DeploymentValue {
    param([Parameter(Mandatory = $true)][string]$Name)

    foreach ($Line in Get-Content -LiteralPath $EnvironmentFile) {
        if ($Line -match ('^' + [regex]::Escape($Name) + '=(.*)$')) {
            return $Matches[1].Trim('"').Trim("'")
        }
    }
    return $null
}

function New-DevelopmentSecret {
    $Bytes = [byte[]]::new(48)
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($Bytes)
    return [Convert]::ToBase64String($Bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function Set-DeploymentValues {
    param([Parameter(Mandatory = $true)][hashtable]$Values)
    $Current = [System.Collections.Generic.List[string]]::new()
    if (Test-Path -LiteralPath $EnvironmentFile -PathType Leaf) {
        $Current.AddRange([string[]](Get-Content -LiteralPath $EnvironmentFile))
    }
    foreach ($Name in $Values.Keys) {
        $Found = $false
        for ($Index = 0; $Index -lt $Current.Count; $Index++) {
            if ($Current[$Index] -match ('^' + [regex]::Escape($Name) + '=(.*)$')) {
                if (-not $Matches[1] -or $Matches[1] -match '^replace-' -or ($Name -eq 'DATARIS_OIDC_ISSUER' -and $Matches[1] -eq 'http://host.docker.internal:9080/realms/dataris')) { $Current[$Index] = "$Name=$($Values[$Name])" }
                $Found = $true
                break
            }
        }
        if (-not $Found) { $Current.Add("$Name=$($Values[$Name])") }
    }
    [System.IO.File]::WriteAllLines($EnvironmentFile, $Current, [System.Text.UTF8Encoding]::new($false))
}

function Protect-LocalIdentityFiles {
    if ($IsWindows -or $env:OS -eq 'Windows_NT') {
        $Principal = "$env:USERDOMAIN\$env:USERNAME"
        & icacls.exe $IdentityDirectory /inheritance:r /grant:r "${Principal}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' 'BUILTIN\Administrators:(OI)(CI)F' *> $null
        if ($LASTEXITCODE -ne 0) { throw 'Could not restrict local identity directory access.' }
        foreach ($Path in @($IdentityFile, $RealmFile, $EnvironmentFile)) {
            & icacls.exe $Path /inheritance:r /grant:r "${Principal}:(M)" 'SYSTEM:(F)' 'BUILTIN\Administrators:(F)' *> $null
            if ($LASTEXITCODE -ne 0) { throw "Could not restrict local configuration access: $Path" }
        }
    }
}

function Initialize-DevelopmentEnvironment {
    foreach ($Name in @('docker', 'uv', 'node', 'npm')) {
        if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) { throw "Required setup command is unavailable: $Name" }
    }
    $Python = & uv python find '3.12'
    if ($LASTEXITCODE -ne 0 -or -not $Python) { throw 'uv could not resolve the supported CPython 3.12 runtime.' }
    $PythonInfo = & $Python -c 'import platform,sys; print(platform.python_implementation(),sys.version_info.major,sys.version_info.minor)'
    if ($LASTEXITCODE -ne 0 -or $PythonInfo -ne 'CPython 3 12') { throw 'Resolved Python is not CPython 3.12.' }
    $NodeVersion = (& node --version).Trim().TrimStart('v').Split('.')[0]
    if ([int]$NodeVersion -lt 22) { throw 'Node.js 22.13 or newer is required.' }
    if (-not (Test-Path -LiteralPath $EnvironmentFile -PathType Leaf)) {
        Copy-Item -LiteralPath (Join-Path $RepositoryRoot 'airflow/.env.example') -Destination $EnvironmentFile
    }
    New-Item -ItemType Directory -Path $IdentityDirectory -Force | Out-Null
    if (-not (Test-Path -LiteralPath $IdentityFile -PathType Leaf)) {
        $KeycloakVolume = & docker volume inspect --format '{{.Name}}' dataris-public-pilot_keycloak-data 2>$null
        if ($LASTEXITCODE -eq 0 -and $KeycloakVolume) {
            throw 'Persistent Keycloak data exists but the local credential file is missing. Preserve that realm and restore the owner credential file before setup.'
        }
    }
    if (-not (Test-Path -LiteralPath $IdentityFile -PathType Leaf)) {
        $ExistingAdminPassword = Get-DeploymentValue -Name 'DATARIS_KEYCLOAK_ADMIN_PASSWORD'
        $ExistingClientSecret = Get-DeploymentValue -Name 'DATARIS_OIDC_CLIENT_SECRET'
        $ExistingSessionSecret = Get-DeploymentValue -Name 'DATARIS_SESSION_SECRET'
        $Identity = [ordered]@{
            administrator = [ordered]@{ username = 'local-operator'; password = $(New-DevelopmentSecret) }
            member = [ordered]@{ username = 'local-member'; password = $(New-DevelopmentSecret) }
        }
        $Initial = [ordered]@{
            administrator_password = if ($ExistingAdminPassword -and $ExistingAdminPassword -notmatch '^replace-') { $ExistingAdminPassword } else { $(New-DevelopmentSecret) }
            oidc_client_secret = if ($ExistingClientSecret -and $ExistingClientSecret -notmatch '^replace-') { $ExistingClientSecret } else { $(New-DevelopmentSecret) }
            session_secret = if ($ExistingSessionSecret -and $ExistingSessionSecret -notmatch '^replace-') { $ExistingSessionSecret } else { $(New-DevelopmentSecret) }
            users = $Identity
        }
        [System.IO.File]::WriteAllText($IdentityFile, ($Initial | ConvertTo-Json -Depth 8), [System.Text.UTF8Encoding]::new($false))
    }
    $Local = Get-Content -LiteralPath $IdentityFile -Raw | ConvertFrom-Json
    $Values = @{
        DATARIS_KEYCLOAK_ADMIN_USERNAME = 'local-operator'
        DATARIS_KEYCLOAK_ADMIN_PASSWORD = $Local.administrator_password
        DATARIS_OIDC_CLIENT_SECRET = $Local.oidc_client_secret
        DATARIS_SESSION_SECRET = $Local.session_secret
        DATARIS_KEYCLOAK_REALM_FILE = './airflow/.identity/realm-dataris.json'
        DATARIS_OIDC_ISSUER = 'http://127.0.0.1:9080/realms/dataris'
        DATARIS_OIDC_CLIENT_ID = 'dataris-web'
        DATARIS_OIDC_REDIRECT_URI = 'http://127.0.0.1:8010/api/v1/auth/callback'
        DATARIS_API_PORT = '8010'
        DATARIS_WEB_ORIGIN = 'http://127.0.0.1:5173'
        DATARIS_ALLOWED_ORIGINS = 'http://127.0.0.1:5173'
        DATARIS_COOKIE_SECURE = 'false'
    }
    Set-DeploymentValues -Values $Values
    if (-not (Test-Path -LiteralPath $RealmFile -PathType Leaf)) {
        $Realm = Get-Content -LiteralPath (Join-Path $RepositoryRoot 'infra/keycloak/realm-dataris.json') -Raw | ConvertFrom-Json
        $Client = $Realm.clients | Where-Object clientId -eq 'dataris-web' | Select-Object -First 1
        $Client.publicClient = $false
        $Client | Add-Member -NotePropertyName secret -NotePropertyValue $Local.oidc_client_secret -Force
        $Client.redirectUris = @('http://127.0.0.1:8010/api/v1/auth/callback')
        $Client | Add-Member -NotePropertyName protocolMappers -NotePropertyValue @(@{
            name = 'Dataris local role'; protocol = 'openid-connect'; protocolMapper = 'oidc-usermodel-attribute-mapper'
            consentRequired = $false; config = @{ 'user.attribute'='dataris-role'; 'claim.name'='dataris_role'; 'jsonType.label'='String'; 'id.token.claim'='true'; 'access.token.claim'='true'; 'userinfo.token.claim'='true' }
        }) -Force
        $Realm | Add-Member -NotePropertyName users -NotePropertyValue @(
            @{ username=$Local.users.administrator.username; enabled=$true; email="$($Local.users.administrator.username)@localhost"; emailVerified=$true; firstName='Local'; lastName='Administrator'; attributes=@{ 'dataris-role'=@('administrator') }; credentials=@(@{ type='password'; value=$Local.users.administrator.password; temporary=$false }) },
            @{ username=$Local.users.member.username; enabled=$true; email="$($Local.users.member.username)@localhost"; emailVerified=$true; firstName='Local'; lastName='Member'; attributes=@{ 'dataris-role'=@('member') }; credentials=@(@{ type='password'; value=$Local.users.member.password; temporary=$false }) }
        ) -Force
        [System.IO.File]::WriteAllText($RealmFile, ($Realm | ConvertTo-Json -Depth 16), [System.Text.UTF8Encoding]::new($false))
    }
    Protect-LocalIdentityFiles
    Write-Host 'Resolving the locked development and test dependency groups.'
    & uv sync --locked --group application --group test
    if ($LASTEXITCODE -ne 0) { throw 'Locked Python environment setup failed.' }
    Push-Location (Join-Path $RepositoryRoot 'apps/web')
    try {
        if (-not (Test-Path -LiteralPath (Join-Path (Get-Location) 'node_modules'))) {
            & npm ci
            if ($LASTEXITCODE -ne 0) { throw 'Locked frontend dependency setup failed.' }
        } else {
            & npm ls --depth=0 *> $null
            if ($LASTEXITCODE -ne 0) {
                if (Test-Path -LiteralPath $WebPidFile) {
                    $WebPid = [int](Get-Content -LiteralPath $WebPidFile -Raw)
                    $WebProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $WebPid" -ErrorAction SilentlyContinue
                    if ($WebProcess -and $WebProcess.CommandLine -like "*$RepositoryRoot*apps\web\node_modules*vite.js*") {
                        Stop-Process -Id $WebPid -Force
                        Remove-Item -LiteralPath $WebPidFile -Force
                    }
                }
                & npm ci
                if ($LASTEXITCODE -ne 0) { throw 'Locked frontend dependency repair failed.' }
            }
        }
    }
    finally { Pop-Location }
    & $PSCommandPath start
    if ($LASTEXITCODE -ne 0) { throw 'Canonical development services did not become ready.' }
    & $PSCommandPath ready
    if ($LASTEXITCODE -ne 0) { throw 'Canonical development readiness checks failed.' }
    Write-Host 'Development configuration and locked dependencies are ready. Local credentials are stored in airflow/.identity/credentials.json.'
}

function Initialize-AirflowPasswordFile {
    $PilotRoot = Get-DeploymentValue -Name 'DATARIS_PILOT_ROOT'
    $AdminUser = Get-DeploymentValue -Name 'AIRFLOW_ADMIN_USER'
    $AdminPassword = Get-DeploymentValue -Name 'AIRFLOW_ADMIN_PASSWORD'
    if (-not $AdminUser) { $AdminUser = 'admin' }
    if (-not $PilotRoot -or -not $AdminPassword -or $AdminPassword -match '^replace-') {
        throw 'Set DATARIS_PILOT_ROOT and a generated AIRFLOW_ADMIN_PASSWORD in airflow/.env.'
    }

    $SecretDirectory = Join-Path $PilotRoot 'airflow-secrets'
    $PasswordFile = Join-Path $SecretDirectory 'simple_auth_manager_passwords.json'
    if (-not (Test-Path -LiteralPath $SecretDirectory -PathType Container)) {
        New-Item -ItemType Directory -Path $SecretDirectory | Out-Null
    }
    $Principal = "$env:USERDOMAIN\$env:USERNAME"
    & icacls.exe $SecretDirectory /inheritance:r /grant:r "${Principal}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' 'BUILTIN\Administrators:(OI)(CI)F' *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict Airflow password directory access.' }

    if (Test-Path -LiteralPath $PasswordFile -PathType Leaf) {
        $Current = Get-Content -LiteralPath $PasswordFile -Raw | ConvertFrom-Json
        $Property = $Current.PSObject.Properties[$AdminUser]
        if (-not $Property -or $Property.Value -cne $AdminPassword) {
            throw 'Airflow password file and airflow/.env disagree. Preserve or rotate this secret explicitly before starting.'
        }
    } else {
        $PasswordDocument = @{}
        $PasswordDocument[$AdminUser] = $AdminPassword
        $TemporaryFile = "$PasswordFile.$PID.tmp"
        $DocumentJson = ConvertTo-Json -InputObject $PasswordDocument -Compress
        [System.IO.File]::WriteAllText($TemporaryFile, $DocumentJson, [System.Text.UTF8Encoding]::new($false))
        [System.IO.File]::Move($TemporaryFile, $PasswordFile)
    }
    & icacls.exe $PasswordFile /inheritance:r /grant:r "${Principal}:(M)" 'SYSTEM:(F)' 'BUILTIN\Administrators:(F)' *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict Airflow password file access.' }
}

function Invoke-DeploymentCompose {
    param(
        [Parameter(Mandatory = $true)][string]$Project,
        [Parameter(Mandatory = $true)][string]$ComposeFile,
        [Parameter(Mandatory = $true)][string[]]$ComposeArguments
    )

    $FilePath = Join-Path $RepositoryRoot $ComposeFile
    & docker compose --project-name $Project --env-file $EnvironmentFile --file $FilePath @ComposeArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed for project '$Project' (exit $LASTEXITCODE)."
    }
}

switch ($Action) {
    'setup' {
        Initialize-DevelopmentEnvironment
        & $PSCommandPath start
        if ($LASTEXITCODE -ne 0) { throw 'Development service startup failed during setup.' }
        & $PSCommandPath ready
        if ($LASTEXITCODE -ne 0) { throw 'Development service readiness failed after setup.' }
    }
    'start' {
        Initialize-AirflowPasswordFile
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('--profile', 'application', 'up', '-d', '--build', '--wait', '--wait-timeout', '300', 'postgres', 'keycloak')
        & $PSCommandPath migrate-registry
        if ($LASTEXITCODE -ne 0) { throw 'Registry migration failed.' }
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('--profile', 'application', 'up', '-d', '--build', '--wait', '--wait-timeout', '300', 'api')
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('up', '-d', '--wait', '--wait-timeout', '180', 'airflow-postgres')
        & $PSCommandPath initialize-airflow
        if ($LASTEXITCODE -ne 0) { throw 'Airflow metadata initialization failed.' }
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('up', '-d', '--build', '--wait', '--wait-timeout', '300', 'airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')
        $WebPath = Join-Path $RepositoryRoot 'apps/web'
        if (-not (Test-Path -LiteralPath $WebPidFile)) {
            $LogPath = Join-Path $RepositoryRoot '.cache/dataris-web.log'
            $ErrorPath = Join-Path $RepositoryRoot '.cache/dataris-web-error.log'
            $env:DATARIS_API_ORIGIN = 'http://127.0.0.1:8010'
            $ViteScript = Join-Path $WebPath 'node_modules/vite/bin/vite.js'
            $WebProcess = Start-Process -FilePath (Get-Command node).Source -ArgumentList @("`"$ViteScript`"", '--host', '127.0.0.1') -WorkingDirectory $WebPath -RedirectStandardOutput $LogPath -RedirectStandardError $ErrorPath -WindowStyle Hidden -PassThru
            Set-Content -LiteralPath $WebPidFile -Value $WebProcess.Id -NoNewline
        }
    }
    'stop' {
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('stop', 'airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('stop', 'airflow-postgres')
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('--profile', 'application', 'stop', 'api', 'keycloak', 'postgres')
        if (Test-Path -LiteralPath $WebPidFile) {
            $WebPid = [int](Get-Content -LiteralPath $WebPidFile -Raw)
            $WebProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $WebPid" -ErrorAction SilentlyContinue
            if ($WebProcess -and $WebProcess.CommandLine -like "*$RepositoryRoot*apps\web\node_modules\vite\bin\vite.js*") { Stop-Process -Id $WebPid -Force }
            Remove-Item -LiteralPath $WebPidFile -Force
        }
    }
    'status' {
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('ps', '-a')
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('ps', '-a')
    }
    'ready' {
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('--profile', 'application', 'ps', '-a')
        foreach ($Url in @('http://127.0.0.1:8010/api/v1/ready', 'http://127.0.0.1:5173/', 'http://127.0.0.1:9080/realms/dataris/.well-known/openid-configuration')) {
            try { $null = Invoke-WebRequest -Uri $Url -TimeoutSec 5; Write-Host "READY $Url" }
            catch { throw "Readiness check failed for ${Url}: $($_.Exception.Message)" }
        }
    }
    'logs' {
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('logs', '--tail=100', 'postgres', 'keycloak', 'api')
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('logs', '--tail=100', 'airflow-postgres', 'airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')
        if (Test-Path -LiteralPath (Join-Path $RepositoryRoot '.cache/dataris-web.log')) { Get-Content -LiteralPath (Join-Path $RepositoryRoot '.cache/dataris-web.log') -Tail 100 }
        if (Test-Path -LiteralPath (Join-Path $RepositoryRoot '.cache/dataris-web-error.log')) { Get-Content -LiteralPath (Join-Path $RepositoryRoot '.cache/dataris-web-error.log') -Tail 100 }
    }
    'credentials' {
        if (-not (Test-Path -LiteralPath $IdentityFile -PathType Leaf)) { throw 'Run setup before retrieving local credentials.' }
        $Local = Get-Content -LiteralPath $IdentityFile -Raw | ConvertFrom-Json
        [pscustomobject]@{ keycloak_admin_username = (Get-DeploymentValue -Name 'DATARIS_KEYCLOAK_ADMIN_USERNAME'); keycloak_admin_password = $Local.administrator_password; application_administrator_username = $Local.users.administrator.username; application_administrator_password = $Local.users.administrator.password; application_member_username = $Local.users.member.username; application_member_password = $Local.users.member.password } | Format-List
    }
    'bootstrap-admin' {
        if (-not (Test-Path -LiteralPath $IdentityFile -PathType Leaf)) { throw 'Run setup before bootstrapping the local administrator.' }
        $Local = Get-Content -LiteralPath $IdentityFile -Raw | ConvertFrom-Json
        try {
            $AdminToken = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:9080/realms/master/protocol/openid-connect/token' -ContentType 'application/x-www-form-urlencoded' -Body @{ grant_type='password'; client_id='admin-cli'; username=(Get-DeploymentValue -Name 'DATARIS_KEYCLOAK_ADMIN_USERNAME'); password=$Local.administrator_password } -TimeoutSec 10
            $Headers = @{ Authorization = "Bearer $($AdminToken.access_token)" }
            $ProviderUsers = @(Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:9080/admin/realms/dataris/users?username=$([uri]::EscapeDataString($Local.users.administrator.username))&exact=true" -Headers $Headers -TimeoutSec 10)
        } catch { throw 'Could not retrieve the prepared administrator identity from Keycloak; check service readiness and local credentials.' }
        if ($ProviderUsers.Count -ne 1 -or -not $ProviderUsers[0].id) { throw 'The prepared administrator has not signed in and been persisted by the application yet.' }
        & docker compose --project-name dataris-public-pilot --env-file $EnvironmentFile --file (Join-Path $RepositoryRoot 'compose.yaml') --profile application exec -T api python -m dataris_api.admin --issuer 'http://127.0.0.1:9080/realms/dataris' --subject $ProviderUsers[0].id --grant-project-association
        if ($LASTEXITCODE -ne 0) { throw 'The explicit Dataris administrator grant failed.' }
    }
    'verify-focused' { & uv run --locked --group test python scripts/verify.py offline -k registry; if ($LASTEXITCODE -ne 0) { throw 'Focused verification failed.' } }
    'verify-browser' {
        if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'Browser verification requires Node.js and npm.' }
        $ChromePaths = @((Join-Path $env:ProgramFiles 'Google/Chrome/Application/chrome.exe'), (Join-Path ${env:ProgramFiles(x86)} 'Google/Chrome/Application/chrome.exe'))
        if (-not (Get-Command chrome.exe -ErrorAction SilentlyContinue) -and -not ($ChromePaths | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf })) { throw 'Browser verification requires Google Chrome.' }
        if (-not (Test-Path -LiteralPath $IdentityFile -PathType Leaf)) { throw 'Run setup before browser verification.' }
        & $PSCommandPath ready
        if ($LASTEXITCODE -ne 0) { throw 'Application or OIDC readiness failed before browser verification.' }
        Push-Location (Join-Path $RepositoryRoot 'apps/web')
        try { & npm run verify:m14c; if ($LASTEXITCODE -ne 0) { throw 'M14-C browser acceptance failed.' } }
        finally { Pop-Location }
    }
    'verify-full' { & uv run --locked --group test python scripts/verify.py full; if ($LASTEXITCODE -ne 0) { throw 'FULL verification failed.' } }
    'recover-verification' { & uv run --locked --group test python scripts/verify.py recover; if ($LASTEXITCODE -ne 0) { throw 'Owned verification recovery failed.' } }
    'initialize-airflow' {
        Initialize-AirflowPasswordFile
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('--profile', 'operations', 'run', '--rm', '--no-deps', '--build', 'airflow-init')
    }
    'migrate-registry' {
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('--profile', 'runtime', 'run', '--rm', '--build', '--no-deps', '--entrypoint', 'alembic', 'dataris', '-c', '/opt/dataris/lib/python3.12/site-packages/dataris/migrations/alembic.ini', 'upgrade', 'head')
    }
    'recreate-airflow' {
        Initialize-AirflowPasswordFile
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('up', '-d', '--build', '--force-recreate', '--wait', '--wait-timeout', '300', 'airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')
    }
}
