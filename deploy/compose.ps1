param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet(
        'setup', 'start', 'start-retained', 'validate-config', 'validate-ingress-config', 'start-ingress', 'stop-ingress', 'stop', 'status', 'ready', 'logs',
        'credentials', 'bootstrap-admin', 'initialize-airflow', 'migrate-registry',
        'recreate-airflow', 'recreate-application', 'activate-backend', 'backup', 'verify-backup',
        'doctor', 'verify-focused', 'verify-browser', 'verify-full', 'recover-verification'
    )]
    [string]$Action,
    [ValidateSet('static', 'offline', 'integration', 's3', 'airflow', 'browser', 'packaging', 'frontend', 'full')]
    [string]$Profile = 'integration',
    [string]$VerificationProject,
    [string]$VerificationExecutionId,
    [string]$VerificationRoot,
    [string]$VerificationBackupRoot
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

if ($Action -ne 'setup' -and -not $VerificationProject -and -not (Test-Path -LiteralPath $EnvironmentFile -PathType Leaf)) {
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

    $Revision = (& git -C $RepositoryRoot rev-parse --short=12 HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $Revision) { throw 'Could not identify the current Git revision.' }
    $Changes = @(& git -C $RepositoryRoot status --porcelain)
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the current Git working tree.' }
    $Dirty = if ($Changes.Count) { 'true' } else { 'false' }
    $Inputs = [System.Collections.Generic.List[string]]::new()
    foreach ($Relative in @('src/dataris', 'apps/api', 'airflow/dags', 'airflow/config', 'pyproject.toml', 'uv.lock', 'apps/api/Dockerfile', 'airflow/Dockerfile')) {
        $Path = Join-Path $RepositoryRoot $Relative
        $Files = if (Test-Path -LiteralPath $Path -PathType Container) { Get-ChildItem -LiteralPath $Path -Recurse -File | Sort-Object FullName } else { @(Get-Item -LiteralPath $Path) }
        foreach ($File in $Files) {
            $RelativePath = [System.IO.Path]::GetRelativePath($RepositoryRoot, $File.FullName).Replace('\', '/')
            $Inputs.Add("$RelativePath`0$((Get-FileHash -LiteralPath $File.FullName -Algorithm SHA256).Hash.ToLowerInvariant())`n")
        }
    }
    $FingerprintBytes = [System.Security.Cryptography.SHA256]::HashData([System.Text.Encoding]::UTF8.GetBytes(($Inputs -join '')))
    $Fingerprint = [Convert]::ToHexString($FingerprintBytes).ToLowerInvariant()
    $env:DATARIS_SOURCE_REVISION = $Revision
    $env:DATARIS_SOURCE_DIRTY = $Dirty
    $env:DATARIS_SOURCE_FINGERPRINT = $Fingerprint
    & docker compose --project-name $DeploymentProjectName --env-file $EnvironmentFile --file $ComposeFile @ComposeArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed for the canonical $DeploymentProjectName project (exit $LASTEXITCODE)."
    }
}

function Build-RetainedAirflowImage {
    Invoke-DeploymentCompose -ComposeArguments @('--profile', 'operations', 'build', 'airflow-init')
}

function Get-BackupRoot {
    $Configured = Get-DeploymentValue -Name 'DATARIS_BACKUP_ROOT'
    if (-not $Configured) { throw 'Set DATARIS_BACKUP_ROOT in airflow/.env to an external protected directory.' }
    $Root = [System.IO.Path]::GetFullPath($Configured, $RepositoryRoot)
    $GitRoot = (& git -C $RepositoryRoot rev-parse --show-toplevel).Trim()
    if ($Root.StartsWith($GitRoot, [StringComparison]::OrdinalIgnoreCase)) { throw 'Backup destination must be outside the Git working tree.' }
    if (-not (Test-Path -LiteralPath $Root -PathType Container)) { throw 'Configured backup destination does not exist.' }
    $Acl = Get-Acl -LiteralPath $Root
    if (-not $Acl.AreAccessRulesProtected -or @($Acl.Access | Where-Object { $_.IdentityReference -notin @($Acl.Owner, 'NT AUTHORITY\SYSTEM', 'BUILTIN\Administrators') -and $_.AccessControlType -eq 'Allow' }).Count) { throw 'Backup destination ACL is not restricted to its owner, SYSTEM, and Administrators.' }
    return $Root
}

function Assert-BackupWritersQuiesced {
    if ($VerificationProject) {
        if ($VerificationProject -notmatch '^dataris-verify-[a-f0-9]{12}$' -or $VerificationExecutionId -notmatch '^[a-f0-9]{32}$' -or -not $VerificationRoot -or -not $VerificationBackupRoot) { throw 'Verification backups require an explicit verifier project, execution ID, scratch root, and recovery destination.' }
        $Containers = @( & docker ps -q --filter "label=com.docker.compose.project=$VerificationProject" )
        if ($LASTEXITCODE -ne 0 -or -not $Containers.Count) { throw 'Could not find running containers for the requested verification project.' }
        foreach ($Container in $Containers) {
            $Owner = (& docker inspect --format '{{index .Config.Labels "org.dataris.verify.execution"}}' $Container 2>$null).Trim()
            if ($LASTEXITCODE -ne 0 -or $Owner -ne $VerificationExecutionId) { throw 'Verification project contains a container without the exact requested execution ownership label.' }
        }
        $Running = @( & docker ps --filter "label=com.docker.compose.project=$VerificationProject" --format '{{.Label "com.docker.compose.service"}}' )
        $ActiveServices = @($Running | Where-Object { $_ -and $_ -notin @('registry-postgres', 'airflow-postgres') })
        if ($ActiveServices.Count) { throw 'Stop the explicitly owned verification application and Airflow writers before backup.' }
        return
    }
    $Running = & docker compose --project-name $DeploymentProjectName --env-file $EnvironmentFile --file $ComposeFile ps --status running --services 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect canonical deployment writer state.' }
    $ActiveServices = @($Running | Where-Object { $_ -and $_ -notin @('postgres', 'airflow-postgres') })
    if ($ActiveServices.Count) { throw 'Stop workflow submissions and canonical application writers with deploy/compose.ps1 stop before backup.' }
}

function New-RecoverySet {
    Assert-BackupWritersQuiesced
    $Root = if ($VerificationBackupRoot) { [System.IO.Path]::GetFullPath($VerificationBackupRoot) } else { Get-BackupRoot }
    if ($VerificationBackupRoot) {
        if (-not $VerificationProject -or -not $VerificationRoot) { throw 'Verification backup destination requires its explicit project and scratch root.' }
        $ResolvedScratch = [System.IO.Path]::GetFullPath($VerificationRoot)
        if ($Root.StartsWith($ResolvedScratch, [StringComparison]::OrdinalIgnoreCase) -or $Root.StartsWith($RepositoryRoot, [StringComparison]::OrdinalIgnoreCase)) { throw 'Verification recovery destination must be separate from scratch and the Git working tree.' }
        New-Item -ItemType Directory -Path $Root -Force | Out-Null
    }
    $Capacity = [System.IO.DriveInfo]::new([System.IO.Path]::GetPathRoot($Root)).AvailableFreeSpace
    $StorageRoot = if ($VerificationRoot) { $VerificationRoot } else { Get-DeploymentValue -Name 'DATARIS_STORAGE_ROOT' }
    $ConfigRoot = if ($VerificationRoot) { Join-Path $VerificationRoot 'config' } else { Get-DeploymentValue -Name 'DATARIS_CONFIG_ROOT' }
    if (-not $StorageRoot -or -not $ConfigRoot) { throw 'Configured storage and protected configuration roots are required.' }
    $Timestamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ')
    $SetPath = Join-Path $Root "Dataris-Recovery-$Timestamp"
    New-Item -ItemType Directory -Path $SetPath -ErrorAction Stop | Out-Null
    & icacls.exe $SetPath /inheritance:r /grant:r "$env:USERDOMAIN\$env:USERNAME`:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' 'BUILTIN\Administrators:(OI)(CI)F' *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict recovery-set directory ACL.' }
    $Files = Join-Path $SetPath 'files'
    New-Item -ItemType Directory -Path $Files | Out-Null
    $Databases = Join-Path $SetPath 'databases'
    New-Item -ItemType Directory -Path $Databases | Out-Null
    $DatabaseMount = "${Databases}:/recovery"
    foreach ($Name in @('postgres', 'airflow-postgres')) {
        $Database = if ($Name -eq 'postgres') { if ($VerificationProject) { 'dataris_verify' } else { Get-DeploymentValue -Name 'DATARIS_POSTGRES_DB' } } else { 'airflow' }
        $User = if ($Name -eq 'postgres') { Get-DeploymentValue -Name 'DATARIS_POSTGRES_USER' } else { 'airflow' }
        $Dump = Join-Path $Databases "$Name.dump"
        $Container = if ($Name -eq 'postgres') { if ($VerificationProject) { "$VerificationProject-registry-postgres-1" } else { 'postgres' } } else { if ($VerificationProject) { "$VerificationProject-airflow-postgres-1" } else { 'airflow-postgres' } }
        $Network = if ($VerificationProject) {
            (Get-Content -LiteralPath (Join-Path $VerificationRoot 'compose.env') | Where-Object { $_ -like 'VERIFY_NETWORK=*' } | Select-Object -First 1) -replace '^VERIFY_NETWORK=', ''
        } else { $DeploymentProjectName + '_default' }
        if (-not $Network) { throw 'The selected recovery environment has no configured Docker network.' }
        $DatabaseMount = "${Databases}:/recovery"
        $PasswordName = if ($Name -eq 'postgres') { if ($VerificationProject) { 'VERIFY_DB_PASSWORD' } else { 'DATARIS_POSTGRES_PASSWORD' } } else { if ($VerificationProject) { 'VERIFY_AIRFLOW_DB_PASSWORD' } else { 'AIRFLOW_DB_PASSWORD' } }
        $Password = if ($VerificationProject) { (Get-Content -LiteralPath (Join-Path $VerificationRoot 'compose.env') | Where-Object { $_ -like "$PasswordName=*" } | Select-Object -First 1) -replace ('^' + [regex]::Escape($PasswordName) + '='), '' } else { Get-DeploymentValue -Name $PasswordName }
        if (-not $Password) { throw "Database password setting is missing: $PasswordName" }
        $User = if ($VerificationProject) { if ($Name -eq 'postgres') { 'dataris_verify' } else { 'airflow_verify' } } else { $User }
        $PassfileContent = "${Container}:5432:${Database}:${User}:$Password`n"
        $EscapedPassword = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($PassfileContent))
        & docker run --rm --network $Network --volume $DatabaseMount --env "DATARIS_PGPASS_B64=$EscapedPassword" --env "DATARIS_DATABASE=$Database" --env "DATARIS_DATABASE_USER=$User" --env "DATARIS_DATABASE_HOST=$Container" --env "DATARIS_DUMP_NAME=$Name" --entrypoint sh 'postgres:17-alpine' -ec 'umask 077; printf %s "$DATARIS_PGPASS_B64" | base64 -d > /tmp/pgpass; PGPASSFILE=/tmp/pgpass pg_dump -Fc -h "$DATARIS_DATABASE_HOST" -U "$DATARIS_DATABASE_USER" -d "$DATARIS_DATABASE" -f "/recovery/$DATARIS_DUMP_NAME.dump"; rm -f /tmp/pgpass; unset DATARIS_PGPASS_B64'
        $Password = $null
        $PassfileContent = $null
        $EscapedPassword = $null
        if ($LASTEXITCODE -ne 0) { throw "pg_dump failed for $Name." }
    }
    $Sources = if ($VerificationProject) { @((Join-Path $StorageRoot 'storage'), (Join-Path $StorageRoot 'logs'), $ConfigRoot, (Join-Path $VerificationRoot 'compose.env'), (Join-Path $VerificationRoot 'realm'), (Join-Path $VerificationRoot 'secrets')) } else { @((Join-Path $StorageRoot 'storage'), (Join-Path $StorageRoot 'airflow-logs'), $ConfigRoot, $EnvironmentFile, $IdentityDirectory, (Join-Path $StorageRoot 'airflow-secrets')) }
    foreach ($Source in $Sources) {
        if (-not (Test-Path -LiteralPath $Source)) { throw "Required recovery input is missing: $Source" }
        $Destination = Join-Path $Files ([IO.Path]::GetFileName($Source))
        if ($VerificationProject -and [IO.Path]::GetFileName($Source) -in @('storage', 'logs')) {
            $Container = if ([IO.Path]::GetFileName($Source) -eq 'storage') { "$VerificationProject-application-api-1" } else { "$VerificationProject-airflow-api-server-1" }
            $ContainerPath = if ([IO.Path]::GetFileName($Source) -eq 'storage') { '/var/lib/dataris' } else { '/opt/airflow/logs' }
            if ([IO.Path]::GetFileName($Source) -eq 'logs') {
                $Scheduler = "$VerificationProject-airflow-scheduler-1"
                $LogDate = [DateTime]::UtcNow.ToString('yyyy-MM-dd')
                New-Item -ItemType Directory -Path $Destination -Force | Out-Null
                & docker cp "${Scheduler}:/opt/airflow/logs/dag_processor/$LogDate" (Join-Path $Destination 'dag_processor')
                if ($LASTEXITCODE -ne 0) { throw 'Could not copy dated execution-owned Airflow DAG processor logs.' }
            } else {
                & docker cp "${Container}:$ContainerPath" $Destination
                if ($LASTEXITCODE -ne 0) { throw "Could not copy execution-owned recovery content from $Container`:$ContainerPath." }
            }
        } elseif ((Get-Item -LiteralPath $Source).PSIsContainer) {
            & robocopy.exe $Source $Destination /E /COPY:DAT /DCOPY:DAT /R:1 /W:1 /XJ /NFL /NDL /NJH /NJS /NP *> $null
            if ($LASTEXITCODE -ge 8) { throw "Recovery file copy failed for $Source (robocopy $LASTEXITCODE)." }
        } else { Copy-Item -LiteralPath $Source -Destination $Destination }
    }
    $Entries = @(Get-ChildItem -LiteralPath $SetPath -File -Recurse | ForEach-Object { [pscustomobject]@{ path=$_.FullName.Substring($SetPath.Length + 1).Replace('\','/'); bytes=$_.Length; sha256=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() } })
    $ComposeProject = if ($VerificationProject) { $VerificationProject } else { $DeploymentProjectName }
    $ImageContainers = @( & docker ps -aq --filter "label=com.docker.compose.project=$ComposeProject" )
    if ($LASTEXITCODE -ne 0 -or -not $ImageContainers.Count) { throw 'Could not inspect runtime image identities for the selected backup target.' }
    $Images = @($ImageContainers | ForEach-Object {
        $Inspection = & docker inspect $_ | ConvertFrom-Json
        [pscustomobject]@{ ContainerName=$Inspection[0].Name.TrimStart('/'); ID=$Inspection[0].Image; Service=$Inspection[0].Config.Labels.'com.docker.compose.service' }
    })
    $ImageByService = @{}
    foreach ($Image in $Images) {
        if ($Image.Service) { $ImageByService[$Image.Service] = $Image.ID }
    }
    $ApplicationImageId = if ($VerificationProject) { if ($ImageByService['api']) { $ImageByService['api'] } else { $ImageByService['application-api'] } } else { $ImageByService['api'] }
    $ExecutionImages = @{}
    foreach ($ServiceName in @('airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')) {
        $ExecutionImages[$ServiceName] = $ImageByService[$ServiceName]
    }
    $IdentityImageId = if ($VerificationProject) { ( $Images | Where-Object { $_.Service -in @('keycloak', 'recovery-keycloak') } | Select-Object -First 1 -ExpandProperty ID ) } else { $ImageByService['keycloak'] }
    if (-not $ApplicationImageId -or -not $IdentityImageId -or @($ExecutionImages.Values | Where-Object { -not $_ }).Count) {
        throw 'Recovery compatibility metadata requires application and all Airflow execution image identities.'
    }
    $RegistryContainer = if ($VerificationProject) { "$VerificationProject-registry-postgres-1" } else { 'postgres' }
    $RegistryUser = if ($VerificationProject) { 'dataris_verify' } else { Get-DeploymentValue -Name 'DATARIS_POSTGRES_USER' }
    $RegistryDatabase = if ($VerificationProject) { 'dataris_verify' } else { Get-DeploymentValue -Name 'DATARIS_POSTGRES_DB' }
    $RegistryRevision = (& docker exec $RegistryContainer psql -U $RegistryUser -d $RegistryDatabase -Atc 'SELECT version_num FROM dataris_alembic_version' 2>$null).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $RegistryRevision) { throw 'Could not capture registry migration revision.' }
    $PostgreSQLVersion = (& docker exec $RegistryContainer psql -U $RegistryUser -d $RegistryDatabase -Atc 'SHOW server_version' 2>$null).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $PostgreSQLVersion) { throw 'Could not capture PostgreSQL version.' }
    $AirflowImageId = $ExecutionImages['airflow-api-server']
    $AirflowVersion = (& docker run --rm --network none --entrypoint airflow $AirflowImageId version 2>$null).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $AirflowVersion) { throw 'Could not capture Airflow version.' }
    $ApplicationConfigurationVersion = if ($VerificationProject) { '0.1.0' } else { Get-DeploymentValue -Name 'DATARIS_APPLICATION_VERSION' }
    if (-not $ApplicationConfigurationVersion) { $ApplicationConfigurationVersion = '0.1.0' }
    $Compatibility = [ordered]@{
        application_image_id = $ApplicationImageId
        identity_image_id = $IdentityImageId
        execution_image_ids = $ExecutionImages
        registry_revision = $RegistryRevision
        postgresql_version = $PostgreSQLVersion
        airflow_version = $AirflowVersion
        application_configuration_version = $ApplicationConfigurationVersion
        identity_configuration_version = 'realm-dataris-v1'
        prerequisites = @('PostgreSQL 17', 'CPython 3.12', "Dataris application $ApplicationConfigurationVersion", "Apache Airflow $AirflowVersion")
        consistency_method = if ($VerificationProject) { 'explicitly owned verification application and Airflow writers quiesced; PostgreSQL custom-format dumps; managed files copied and SHA-256 inventoried' } else { 'canonical application writers quiesced; PostgreSQL custom-format dumps; managed files copied and SHA-256 inventoried' }
        backup_scope = @('registry PostgreSQL database', 'Airflow metadata PostgreSQL database', 'managed storage', 'Airflow logs and secrets', 'application configuration', 'identity configuration')
    }
    $Manifest = [ordered]@{ captured_at_utc=$Timestamp; image_ids=@($Images | ForEach-Object {$_.ID}); files=$Entries }
    $Manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $SetPath 'manifest.json') -Encoding utf8
    $Compatibility | ConvertTo-Json -Compress -Depth 8 | & uv run --locked --no-sync --group test python -m dataris.recovery_manifest (Join-Path $SetPath 'manifest.json')
    if ($LASTEXITCODE -ne 0) { throw 'Recovery compatibility metadata validation failed.' }
    Write-Host "Recovery set captured: $SetPath"
}

function Test-RecoverySet {
    $Root = if ($VerificationBackupRoot) { [System.IO.Path]::GetFullPath($VerificationBackupRoot) } else { Get-BackupRoot }
    $Sets = @(
        Get-ChildItem -LiteralPath $Root -Directory -Filter 'Dataris-Recovery-*' |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'manifest.json') } |
            Sort-Object Name -Descending
    )
    if (-not $Sets.Count) { throw 'No recovery sets found.' }
    $SetPath = $Sets[0].FullName
    $Manifest = Get-Content -LiteralPath (Join-Path $SetPath 'manifest.json') -Raw | ConvertFrom-Json
    $ManifestPath = Join-Path $SetPath 'manifest.json'
    & uv run --locked --no-sync --group test python -c "import json,sys; from dataris.recovery_manifest import validate_recovery_manifest; validate_recovery_manifest(json.load(open(sys.argv[1], encoding='utf-8-sig')))" $ManifestPath
    if ($LASTEXITCODE -ne 0) { throw 'Recovery compatibility manifest is invalid.' }
    foreach ($Entry in $Manifest.files) {
        $Path = Join-Path $SetPath $Entry.path.Replace('/', '\')
        if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Recovery file missing: $($Entry.path)" }
        $Item = Get-Item -LiteralPath $Path
        $Hash = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($Item.Length -ne $Entry.bytes -or $Hash -ne $Entry.sha256) { throw "Recovery checksum mismatch: $($Entry.path)" }
    }
    foreach ($DumpName in @('postgres.dump', 'airflow-postgres.dump')) {
        $Dump = Join-Path (Join-Path $SetPath 'databases') $DumpName
        $DatabaseMount = "$((Join-Path $SetPath 'databases')):/recovery:ro"
        $List = & docker run --rm --network none --volume $DatabaseMount --entrypoint pg_restore 'postgres:17-alpine' --list "/recovery/$DumpName" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $List) { throw "PostgreSQL dump is unreadable: $DumpName" }
    }
    Write-Host "Recovery set verified: $SetPath"
}

switch ($Action) {
    'doctor' {
        & uv run --locked --no-sync --group test python scripts/verify.py --profile $Profile doctor
        if ($LASTEXITCODE -ne 0) { throw "Environment preflight reported unavailable $Profile prerequisites." }
    }
    'backup' { New-RecoverySet }
    'verify-backup' { Test-RecoverySet }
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
    'validate-ingress-config' {
        $PublicOrigin = Get-DeploymentValue -Name 'DATARIS_PUBLIC_ORIGIN'
        $Issuer = Get-DeploymentValue -Name 'DATARIS_OIDC_ISSUER'
        $Redirect = Get-DeploymentValue -Name 'DATARIS_OIDC_REDIRECT_URI'
        $WebOrigin = Get-DeploymentValue -Name 'DATARIS_WEB_ORIGIN'
        $AllowedOrigins = Get-DeploymentValue -Name 'DATARIS_ALLOWED_ORIGINS'
        foreach ($Pair in @(@('DATARIS_PUBLIC_ORIGIN', $PublicOrigin), @('DATARIS_OIDC_ISSUER', $Issuer), @('DATARIS_OIDC_REDIRECT_URI', $Redirect), @('DATARIS_WEB_ORIGIN', $WebOrigin))) { if (-not $Pair[1] -or -not $Pair[1].StartsWith('https://', [StringComparison]::OrdinalIgnoreCase)) { throw "Ingress mode requires $($Pair[0]) to use HTTPS." } }
        foreach ($Origin in $AllowedOrigins.Split(',')) { if (-not $Origin.Trim().StartsWith('https://', [StringComparison]::OrdinalIgnoreCase)) { throw 'Ingress mode requires every DATARIS_ALLOWED_ORIGINS entry to use HTTPS.' } }
        if ((Get-DeploymentValue -Name 'DATARIS_COOKIE_SECURE') -ne 'true') { throw 'Ingress mode requires DATARIS_COOKIE_SECURE=true.' }
        $BindAddress = Get-DeploymentValue -Name 'DATARIS_BIND_ADDRESS'
        if ($BindAddress -and $BindAddress -notin @('127.0.0.1', '::1', 'localhost')) { throw 'Ingress mode must not publish backend service ports on a public interface.' }
        $IngressBindAddress = Get-DeploymentValue -Name 'DATARIS_INGRESS_BIND_ADDRESS'
        if ($IngressBindAddress -and $IngressBindAddress -notin @('127.0.0.1', '::1', 'localhost')) { throw 'This supported single-host profile requires a loopback ingress binding.' }
        foreach ($Name in @('DATARIS_TLS_CERTIFICATE', 'DATARIS_TLS_PRIVATE_KEY')) {
            $Path = Get-DeploymentValue -Name $Name
            if (-not $Path -or $Path -match '^replace-') { throw "Ingress mode requires $Name to reference an operator-managed TLS file." }
            $Resolved = [System.IO.Path]::GetFullPath($Path, $RepositoryRoot)
            if (-not (Test-Path -LiteralPath $Resolved -PathType Leaf)) { throw "$Name does not reference a readable file." }
        }
        if ((Get-DeploymentValue -Name 'DATARIS_KEYCLOAK_ADMIN_PASSWORD') -match '^replace-' -or (Get-DeploymentValue -Name 'DATARIS_SESSION_SECRET').Length -lt 32) { throw 'Ingress mode requires initialized strong identity and session secrets.' }
        Invoke-DeploymentCompose -ComposeArguments @('config', '--quiet')
    }
    'start-ingress' {
        & $PSCommandPath validate-ingress-config
        if ($LASTEXITCODE -ne 0) { throw 'Hardened ingress configuration validation failed.' }
        Invoke-DeploymentCompose -ComposeArguments @('--profile', 'ingress', 'up', '-d', '--wait', '--wait-timeout', '60', 'ingress')
    }
    'stop-ingress' {
        Invoke-DeploymentCompose -ComposeArguments @('--profile', 'ingress', 'stop', 'ingress')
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
    'verify-focused' { & uv run --locked --no-sync --group test python scripts/verify.py offline -k registry; if ($LASTEXITCODE -ne 0) { throw 'Focused verification failed.' } }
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
    'verify-full' { & uv run --locked --no-sync --group test python scripts/verify.py full; if ($LASTEXITCODE -ne 0) { throw 'FULL verification failed.' } }
    'recover-verification' { & uv run --locked --no-sync --group test python scripts/verify.py recover; if ($LASTEXITCODE -ne 0) { throw 'Owned verification recovery failed.' } }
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
    'activate-backend' {
        Initialize-AirflowPasswordFile
        Invoke-DeploymentCompose -ComposeArguments @('--profile', 'operations', 'build', 'api', 'airflow-init')
        Invoke-DeploymentCompose -ComposeArguments @('up', '-d', '--no-deps', '--force-recreate', '--wait', '--wait-timeout', '300', 'api', 'airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')
    }
}
