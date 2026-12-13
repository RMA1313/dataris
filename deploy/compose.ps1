param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('start', 'stop', 'status', 'logs', 'initialize-airflow', 'migrate-registry', 'recreate-airflow')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$RepositoryRoot = Split-Path -Parent $PSScriptRoot
$EnvironmentFile = Join-Path $RepositoryRoot 'airflow/.env'

if (-not (Test-Path -LiteralPath $EnvironmentFile -PathType Leaf)) {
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
    'start' {
        Initialize-AirflowPasswordFile
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('up', '-d', '--build', '--wait', '--wait-timeout', '180', 'postgres')
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('up', '-d', '--wait', '--wait-timeout', '180', 'airflow-postgres')
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('up', '-d', '--build', '--wait', '--wait-timeout', '300', 'airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')
    }
    'stop' {
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('stop', 'airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('stop', 'airflow-postgres')
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('stop', 'postgres')
    }
    'status' {
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('ps', '-a')
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('ps', '-a')
    }
    'logs' {
        Invoke-DeploymentCompose -Project 'dataris-public-pilot' -ComposeFile 'compose.yaml' -ComposeArguments @('logs', '--tail=100', 'postgres')
        Invoke-DeploymentCompose -Project 'airflow' -ComposeFile 'airflow/compose.yaml' -ComposeArguments @('logs', '--tail=100', 'airflow-postgres', 'airflow-api-server', 'airflow-scheduler', 'airflow-dag-processor')
    }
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
