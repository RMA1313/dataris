param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('setup', 'start', 'start-retained', 'validate-config', 'stop', 'status', 'ready', 'logs', 'credentials', 'bootstrap-admin', 'initialize-airflow', 'migrate-registry', 'recreate-airflow', 'recreate-application', 'verify-focused', 'verify-browser', 'verify-full', 'recover-verification')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$RepositoryRoot = Split-Path -Parent $PSScriptRoot
$DeploymentProjectName = 'dataris-public-pilot'
$EnvironmentFile = Join-Path $RepositoryRoot 'airflow/.env'
$ComposeFile = Join-Path $RepositoryRoot 'compose.yaml'
$IdentityDirectory = Join-Path $RepositoryRoot 'airflow/.identity'
$IdentityFile = Join-Path $IdentityDirectory 'credentials.json'
$RealmFile = Join-Path $IdentityDirectory 'realm-dataris.json'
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
                if (-not $Matches[1] -or $Matches[1] -match '^replace-' -or ($Name -eq 'DATARIS_OIDC_ISSUER' -and $Matches[1] -eq 'http://host.docker.internal:9080/realms/dataris') -or ($Name -in @('DATARIS_WEB_ORIGIN', 'DATARIS_ALLOWED_ORIGINS') -and $Matches[1] -in @('http://127.0.0.1:5173', 'http://localhost:5173'))) { $Current[$Index] = "$Name=$($Values[$Name])" }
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
    } else {
        & chmod 700 $IdentityDirectory
        if ($LASTEXITCODE -ne 0) { throw 'Could not restrict local identity directory access.' }
        foreach ($Path in @($IdentityFile, $RealmFile, $EnvironmentFile)) {
            & chmod 600 $Path
            if ($LASTEXITCODE -ne 0) { throw "Could not restrict local configuration access: $Path" }
        }
    }
}

function Initialize-DevelopmentEnvironment {
    foreach ($Name in @('docker', 'uv')) {
        if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) { throw "Required setup command is unavailable: $Name" }
    }
    $Python = & uv python find '3.12'
    if ($LASTEXITCODE -ne 0 -or -not $Python) { throw 'uv could not resolve the supported CPython 3.12 runtime.' }
    $PythonInfo = & $Python -c 'import platform,sys; print(platform.python_implementation(),sys.version_info.major,sys.version_info.minor)'
    if ($LASTEXITCODE -ne 0 -or $PythonInfo -ne 'CPython 3 12') { throw 'Resolved Python is not CPython 3.12.' }
    if (-not (Test-Path -LiteralPath $EnvironmentFile -PathType Leaf)) {
        Copy-Item -LiteralPath (Join-Path $RepositoryRoot 'airflow/.env.example') -Destination $EnvironmentFile
    }
    New-Item -ItemType Directory -Path $IdentityDirectory -Force | Out-Null
    if (-not (Test-Path -LiteralPath $IdentityFile -PathType Leaf)) {
        $KeycloakVolumeName = Get-DeploymentValue -Name 'DATARIS_KEYCLOAK_VOLUME'
        if (-not $KeycloakVolumeName) { $KeycloakVolumeName = 'dataris_keycloak_data' }
        $KeycloakVolume = & docker volume inspect --format '{{.Name}}' $KeycloakVolumeName 2>$null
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
    $StorageRoot = Get-DeploymentValue -Name 'DATARIS_STORAGE_ROOT'
    $ConfigRoot = Get-DeploymentValue -Name 'DATARIS_CONFIG_ROOT'
    if (-not $StorageRoot -or $StorageRoot -match '^replace-') { throw 'Set DATARIS_STORAGE_ROOT to the persistent data directory in airflow/.env.' }
    if (-not $ConfigRoot -or $ConfigRoot -match '^replace-') { throw 'Set DATARIS_CONFIG_ROOT to the protected configuration directory in airflow/.env.' }
    $StorageRoot = [System.IO.Path]::GetFullPath($StorageRoot, $RepositoryRoot)
    $ConfigRoot = [System.IO.Path]::GetFullPath($ConfigRoot, $RepositoryRoot)
    New-Item -ItemType Directory -Path $StorageRoot -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $StorageRoot 'storage') -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $StorageRoot 'airflow-logs') -Force | Out-Null
    New-Item -ItemType Directory -Path $ConfigRoot -Force | Out-Null
    $DatabaseConfig = Join-Path $ConfigRoot 'database.yml'
    if (-not (Test-Path -LiteralPath $DatabaseConfig -PathType Leaf)) {
        Copy-Item -LiteralPath (Join-Path $RepositoryRoot 'airflow/config/database.yml') -Destination $DatabaseConfig
    }
    $Values = @{
        DATARIS_KEYCLOAK_ADMIN_USERNAME = 'local-operator'
        DATARIS_KEYCLOAK_ADMIN_PASSWORD = $Local.administrator_password
        DATARIS_OIDC_CLIENT_SECRET = $Local.oidc_client_secret
        DATARIS_SESSION_SECRET = $Local.session_secret
        DATARIS_KEYCLOAK_REALM_FILE = './airflow/.identity/realm-dataris.json'
        DATARIS_STORAGE_ROOT = $StorageRoot
        DATARIS_CONFIG_ROOT = $ConfigRoot
        DATARIS_OIDC_ISSUER_ORIGIN = 'http://127.0.0.1:9080'
        DATARIS_OIDC_ISSUER = 'http://127.0.0.1:9080/realms/dataris'
        DATARIS_OIDC_CLIENT_ID = 'dataris-web'
        DATARIS_OIDC_REDIRECT_URI = 'http://127.0.0.1:8010/api/v1/auth/callback'
        DATARIS_PUBLIC_ORIGIN = 'http://127.0.0.1:8088'
        DATARIS_WEB_ORIGIN = 'http://127.0.0.1:8088'
        DATARIS_ALLOWED_ORIGINS = 'http://127.0.0.1:8088'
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
    & $PSCommandPath start
    if ($LASTEXITCODE -ne 0) { throw 'Canonical development services did not become ready.' }
    & $PSCommandPath ready
    if ($LASTEXITCODE -ne 0) { throw 'Canonical development readiness checks failed.' }
    Write-Host 'Dataris configuration and locked Python dependencies are ready. Local credentials are stored in airflow/.identity/credentials.json.'
}

function Initialize-AirflowPasswordFile {
    $PilotRoot = Get-DeploymentValue -Name 'DATARIS_STORAGE_ROOT'
    $AdminUser = Get-DeploymentValue -Name 'AIRFLOW_ADMIN_USER'
    $AdminPassword = Get-DeploymentValue -Name 'AIRFLOW_ADMIN_PASSWORD'
    if (-not $AdminUser) { $AdminUser = 'admin' }
    if (-not $PilotRoot -or -not $AdminPassword -or $AdminPassword -match '^replace-') {
        throw 'Set DATARIS_STORAGE_ROOT and a generated AIRFLOW_ADMIN_PASSWORD in airflow/.env.'
    }

    $SecretDirectory = Join-Path $PilotRoot 'airflow-secrets'
    $PasswordFile = Join-Path $SecretDirectory 'simple_auth_manager_passwords.json'
    if (-not (Test-Path -LiteralPath $SecretDirectory -PathType Container)) {
        New-Item -ItemType Directory -Path $SecretDirectory | Out-Null
    }
    if ($IsWindows -or $env:OS -eq 'Windows_NT') {
        $Principal = "$env:USERDOMAIN\$env:USERNAME"
        & icacls.exe $SecretDirectory /inheritance:r /grant:r "${Principal}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' 'BUILTIN\Administrators:(OI)(CI)F' *> $null
        if ($LASTEXITCODE -ne 0) { throw 'Could not restrict Airflow password directory access.' }
    } else {
        & chmod 700 $SecretDirectory
        if ($LASTEXITCODE -ne 0) { throw 'Could not restrict Airflow password directory access.' }
    }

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
    if ($IsWindows -or $env:OS -eq 'Windows_NT') {
        & icacls.exe $PasswordFile /inheritance:r /grant:r "${Principal}:(M)" 'SYSTEM:(F)' 'BUILTIN\Administrators:(F)' *> $null
        if ($LASTEXITCODE -ne 0) { throw 'Could not restrict Airflow password file access.' }
    } else {
        & chmod 600 $PasswordFile
        if ($LASTEXITCODE -ne 0) { throw 'Could not restrict Airflow password file access.' }
    }
}

function Invoke-DeploymentCompose {
    param(
        [Parameter(Mandatory = $true)][string[]]$ComposeArguments
    )

    & docker compose --project-name $DeploymentProjectName --env-file $EnvironmentFile --file $ComposeFile @ComposeArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed for the canonical $DeploymentProjectName project (exit $LASTEXITCODE)."
    }
}

function Build-RetainedAirflowImage {
    Invoke-DeploymentCompose -ComposeArguments @('--profile', 'operations', 'build', 'airflow-init')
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
        Invoke-DeploymentCompose -ComposeArguments @('up', '-d', '--wait', '--wait-timeout', '180', 'postgres', 'keycloak', 'airflow-postgres')
        & $PSCommandPath migrate-registry
        if ($LASTEXITCODE -ne 0) { throw 'Registry migration failed.' }
        & $PSCommandPath initialize-airflow
        if ($LASTEXITCODE -ne 0) { throw 'Airflow metadata initialization failed.' }
        Invoke-DeploymentCompose -ComposeArguments @('up', '-d', '--build', '--wait', '--wait-timeout', '300')
    }
    'start-retained' {
        Build-RetainedAirflowImage
        Invoke-DeploymentCompose -ComposeArguments @('up', '-d', '--build', '--wait', '--wait-timeout', '300')
    }
    'validate-config' {
        Invoke-DeploymentCompose -ComposeArguments @('config', '--quiet')
    }
    'stop' {
        Invoke-DeploymentCompose -ComposeArguments @('stop')
    }
    'status' {
        Invoke-DeploymentCompose -ComposeArguments @('ps', '-a')
    }
    'ready' {
        Invoke-DeploymentCompose -ComposeArguments @('ps', '-a')
        $Origin = Get-DeploymentValue -Name 'DATARIS_PUBLIC_ORIGIN'
        if (-not $Origin) { $Origin = 'http://127.0.0.1:8088' }
        $IdentityOrigin = Get-DeploymentValue -Name 'DATARIS_OIDC_ISSUER_ORIGIN'
        if (-not $IdentityOrigin) { $IdentityOrigin = 'http://127.0.0.1:9080' }
        foreach ($Url in @("$Origin/api/v1/ready", "$Origin/", "$IdentityOrigin/realms/dataris/.well-known/openid-configuration", 'http://127.0.0.1:8080/api/v2/monitor/health')) {
            try { $null = Invoke-WebRequest -Uri $Url -TimeoutSec 5; Write-Host "READY $Url" }
            catch { throw "Readiness check failed for ${Url}: $($_.Exception.Message)" }
        }
    }
    'logs' {
        Invoke-DeploymentCompose -ComposeArguments @('logs', '--tail=100')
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
        & docker compose --project-name $DeploymentProjectName --env-file $EnvironmentFile --file $ComposeFile exec -T api python -m dataris_api.admin --issuer 'http://127.0.0.1:9080/realms/dataris' --subject $ProviderUsers[0].id --grant-project-association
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
        $env:DATARIS_WEB_ORIGIN = Get-DeploymentValue -Name 'DATARIS_WEB_ORIGIN'
        if (-not $env:DATARIS_WEB_ORIGIN) { $env:DATARIS_WEB_ORIGIN = 'http://127.0.0.1:8088' }
        $ApiPort = Get-DeploymentValue -Name 'DATARIS_API_PORT'
        if (-not $ApiPort) { $ApiPort = '8010' }
        $env:DATARIS_API_ORIGIN = "http://127.0.0.1:$ApiPort"
        Push-Location (Join-Path $RepositoryRoot 'apps/web')
        try { & npm run verify:m14c -- --persistence-check --storage-lifecycle-check; if ($LASTEXITCODE -ne 0) { throw 'Persistent authenticated browser acceptance failed.' } }
        finally { Pop-Location }
    }
    'verify-full' { & uv run --locked --group test python scripts/verify.py full; if ($LASTEXITCODE -ne 0) { throw 'FULL verification failed.' } }
    'recover-verification' { & uv run --locked --group test python scripts/verify.py recover; if ($LASTEXITCODE -ne 0) { throw 'Owned verification recovery failed.' } }
    'initialize-airflow' {
        Initialize-AirflowPasswordFile
        Invoke-DeploymentCompose -ComposeArguments @('--profile', 'operations', 'run', '--rm', '--no-deps', '--build', 'airflow-init')
    }
    'migrate-registry' {
        Invoke-DeploymentCompose -ComposeArguments @('--profile', 'runtime', 'run', '--rm', '--build', '--no-deps', '--entrypoint', 'alembic', 'dataris', '-c', '/opt/dataris/lib/python3.12/site-packages/dataris/migrations/alembic.ini', 'upgrade', 'head')
    }
    'recreate-airflow' {
        Initialize-AirflowPasswordFile
        Build-RetainedAirflowImage
        Invoke-DeploymentCompose -ComposeArguments @('up', '-d', '--build', '--force-recreate', '--wait', '--wait-timeout', '300', 'airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')
    }
    'recreate-application' {
        Invoke-DeploymentCompose -ComposeArguments @('up', '-d', '--build', '--wait', '--wait-timeout', '300', 'api', 'frontend')
    }
}
