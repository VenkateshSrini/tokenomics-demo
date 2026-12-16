<#
.SYNOPSIS
  Build, push and deploy the tokenomics demo to Amazon Bedrock AgentCore Runtime.
.DESCRIPTION
  Same behaviour, parameters and output wording as deploy/publish.sh. Run from the repository root with PowerShell 7+.
.EXAMPLE
  ./deploy/publish.ps1 -Name demo_agent -Region us-east-1 -DryRun
#>
[CmdletBinding()]
param(
  [string]$Name = '',
  [string]$Region = $(if ($env:AWS_REGION) { $env:AWS_REGION } else { 'us-east-1' }),
  [string]$Repo = 'tokenomics-demo',
  [string]$RoleArn = '',
  [string]$Tag = '',
  [ValidateSet('baseline', 'optimized')][string]$Preset = 'optimized',
  [ValidateSet('bedrock', 'anthropic')][string]$Provider = 'bedrock',
  [switch]$AllowAnthropicKey,
  [switch]$LocalOnly,
  [switch]$DryRun,
  [switch]$Yes
)
$ErrorActionPreference = 'Stop'

function Step([int]$n, [string]$msg) { Write-Host "[$n/7] $msg" }
function Note([string]$msg) { Write-Host "      $msg" }
function Quote([string]$a) { if ($a -match '^[A-Za-z0-9_./:=,@%+-]+$') { $a } else { "'" + $a.Replace("'", "'\''") + "'" } }
function Show([string[]]$parts) { Write-Host ('+ ' + (($parts | ForEach-Object { Quote $_ }) -join ' ')) }
function ShowRaw([string]$line) { Write-Host "+ $line" }
function Fail([string]$msg) { throw $msg }
function Run([string]$exe, [string[]]$arguments, [string]$hint) {
  & $exe @arguments
  if ($LASTEXITCODE -ne 0) { Fail $hint }
}
function Capture([string]$exe, [string[]]$arguments, [string]$hint) {
  $out = & $exe @arguments
  if ($LASTEXITCODE -ne 0) { Fail $hint }
  return ($out -join "`n").Trim()
}

try {
  # ---- validation (before any AWS call) ----
  if (-not $Name) { Fail '--name is required (use -Name <runtime_name>)' }
  if ($Name -notmatch '^[a-zA-Z][a-zA-Z0-9_]{0,47}$') {
    Fail "Invalid --name '$Name': it must start with a letter and contain only letters, digits and underscores (max 48 characters). Hyphens are not allowed."
  }
  if ($Provider -eq 'anthropic' -and -not $AllowAnthropicKey) {
    Fail 'Refusing to deploy with LLM_PROVIDER=anthropic: environment variables are visible to anyone who can describe the runtime. Use bedrock (default) or keep the key in AWS Secrets Manager. Pass --allow-anthropic-key to override.'
  }
  if (-not $Tag) {
    $Tag = (& git rev-parse --short HEAD 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $Tag) { $Tag = (Get-Date).ToUniversalTime().ToString('yyyyMMddHHmmss') }
  }

  $RoleName = "$Name-agentcore-role"
  $PolicyName = "$Name-agentcore-policy"
  if ($Provider -eq 'anthropic') {
    $OrchModel = if ($env:ORCHESTRATOR_MODEL) { $env:ORCHESTRATOR_MODEL } else { 'claude-sonnet-5-5' }
    $WorkModel = if ($env:WORKER_MODEL) { $env:WORKER_MODEL } else { 'claude-haiku-5-5' }
  } else {
    $OrchModel = if ($env:ORCHESTRATOR_MODEL) { $env:ORCHESTRATOR_MODEL } else { 'global.anthropic.claude-sonnet-5-5' }
    $WorkModel = if ($env:WORKER_MODEL) { $env:WORKER_MODEL } else { 'global.anthropic.claude-haiku-5-5' }
  }
  $Ttl = if ($env:TOKENOMICS_PRICES_TTL_DAYS) { $env:TOKENOMICS_PRICES_TTL_DAYS } else { '2' }
  $EnvShown = "LLM_PROVIDER=$Provider,AWS_REGION=$Region,ORCHESTRATOR_MODEL=$OrchModel,WORKER_MODEL=$WorkModel,TOKENOMICS_PRESET=$Preset,TOKENOMICS_LOG_EVENTS=true,TOKENOMICS_PRICES_PATH=/tmp/tokenomics/prices.yaml,TOKENOMICS_PRICES_TTL_DAYS=$Ttl"
  $EnvReal = $EnvShown
  if ($Provider -eq 'anthropic') {
    if (-not $env:ANTHROPIC_API_KEY) { Fail 'ANTHROPIC_API_KEY must be set in the environment' }
    $EnvShown = "$EnvShown,ANTHROPIC_API_KEY=***"
    $EnvReal = "$EnvReal,ANTHROPIC_API_KEY=$($env:ANTHROPIC_API_KEY)"
  }

  Write-Host 'tokenomics-demo publish'
  Note "name=$Name region=$Region repo=$Repo tag=$Tag preset=$Preset provider=$Provider"

  # ---- 1. prerequisites ----
  Step 1 'Checking prerequisites'
  $Account = 'local'
  if ($DryRun) {
    $Account = '<account-id>'
    Show @('docker', 'buildx', 'version')
    if (-not $LocalOnly) {
      Show @('aws', '--version')
      Show @('aws', 'sts', 'get-caller-identity', '--query', 'Account', '--output', 'text', '--region', $Region)
    }
  } else {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail 'docker is not installed or not on PATH' }
    & docker buildx version *> $null
    if ($LASTEXITCODE -ne 0) { Fail 'docker buildx is not available (needed for linux/arm64 builds)' }
    if (-not $LocalOnly) {
      if (-not (Get-Command aws -ErrorAction SilentlyContinue)) { Fail 'aws CLI v2 is not installed or not on PATH' }
      if ((& aws --version 2>&1) -notmatch 'aws-cli/2') { Fail 'aws CLI v2 is required' }
      $Account = Capture 'aws' @('sts', 'get-caller-identity', '--query', 'Account', '--output', 'text', '--region', $Region) 'AWS credentials are not configured (try: aws configure, or aws sso login)'
      Note "account $Account, region $Region"
    }
  }
  $Registry = "$Account.dkr.ecr.$Region.amazonaws.com"
  $Image = "$Registry/${Repo}:$Tag"

  if (-not $LocalOnly -and -not $DryRun -and -not $Yes) {
    $ans = Read-Host "About to create or update resources in account $Account, region $Region. Continue? [y/N]"
    if ($ans -notmatch '^(y|yes)$') { Fail 'aborted by user' }
  }

  # ---- 2. ECR ----
  if ($LocalOnly) {
    Step 2 "Ensuring ECR repository ${Repo}: skipped (--local-only)"
  } elseif ($DryRun) {
    Step 2 "Ensuring ECR repository $Repo"
    Show @('aws', 'ecr', 'describe-repositories', '--repository-names', $Repo, '--region', $Region)
    Show @('aws', 'ecr', 'create-repository', '--repository-name', $Repo, '--image-scanning-configuration', 'scanOnPush=true', '--region', $Region)
    ShowRaw "aws ecr get-login-password --region $Region | docker login --username AWS --password-stdin $Registry"
  } else {
    Step 2 "Ensuring ECR repository $Repo"
    & aws ecr describe-repositories --repository-names $Repo --region $Region *> $null
    if ($LASTEXITCODE -ne 0) {
      Run 'aws' @('ecr', 'create-repository', '--repository-name', $Repo, '--image-scanning-configuration', 'scanOnPush=true', '--region', $Region) "could not create ECR repository $Repo (check ecr:CreateRepository permission)" | Out-Null
    }
    $pw = Capture 'aws' @('ecr', 'get-login-password', '--region', $Region) 'could not get an ECR login password'
    $pw | & docker login --username AWS --password-stdin $Registry | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail 'docker login to ECR failed' }
  }

  # ---- 3. build and push (or local build + /ping) ----
  if ($LocalOnly) {
    $LocalImage = "tokenomics-demo-local:$Tag"
    $Container = "tokenomics-demo-local-$Tag"
    Step 3 "Building and running $LocalImage locally"
    if ($DryRun) {
      Show @('docker', 'build', '-f', 'deploy/Dockerfile', '-t', $LocalImage, '.')
      Show @('docker', 'run', '-d', '--rm', '--name', $Container, '-p', '8080:8080', '-e', 'FAKE_LLM=true', '-e', 'LLM_PROVIDER=anthropic', $LocalImage)
      Show @('curl', '-fsS', 'http://127.0.0.1:8080/ping')
      Show @('docker', 'stop', $Container)
    } else {
      Run 'docker' @('build', '-f', 'deploy/Dockerfile', '-t', $LocalImage, '.') 'docker build failed'
      Run 'docker' @('run', '-d', '--rm', '--name', $Container, '-p', '8080:8080', '-e', 'FAKE_LLM=true', '-e', 'LLM_PROVIDER=anthropic', $LocalImage) 'docker run failed (is port 8080 free?)' | Out-Null
      try {
        $ok = $false
        for ($i = 0; $i -lt 30; $i++) {
          try { $resp = (Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8080/ping' -TimeoutSec 3).Content; $ok = $true; break } catch { Start-Sleep -Seconds 2 }
        }
        if (-not $ok) { & docker logs $Container 2>&1 | Select-Object -Last 20; Fail '/ping did not become healthy within 60 s' }
        Note "/ping -> $resp"
      } finally {
        & docker stop $Container *> $null
      }
    }
    Step 4 "Ensuring IAM role ${RoleName}: skipped (--local-only)"
    Step 5 "Creating or updating AgentCore runtime ${Name}: skipped (--local-only)"
    Step 6 'Waiting for runtime to become READY: skipped (--local-only)'
    Step 7 'Done'
    exit 0
  }

  Step 3 "Building and pushing image $Image"
  if ($DryRun) {
    Show @('docker', 'buildx', 'build', '--platform', 'linux/arm64', '-f', 'deploy/Dockerfile', '-t', $Image, '--push', '.')
  } else {
    Run 'docker' @('buildx', 'build', '--platform', 'linux/arm64', '-f', 'deploy/Dockerfile', '-t', $Image, '--push', '.') 'image build or push failed'
  }

  # ---- 4. IAM role ----
  Step 4 "Ensuring IAM role $RoleName"
  if ($RoleArn) {
    Note "using the supplied role $RoleArn"
  } else {
    $RenderDir = Join-Path ([System.IO.Path]::GetTempPath()) ("tokenomics-iam-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $RenderDir | Out-Null
    try {
      foreach ($f in 'trust-policy', 'permissions-policy') {
        (Get-Content -Raw "deploy/iam/$f.json").Replace('__ACCOUNT_ID__', $Account).Replace('__REGION__', $Region) |
          Set-Content -NoNewline -Encoding utf8NoBOM (Join-Path $RenderDir "$f.json")
      }
      $trustUri = 'file://' + ((Join-Path $RenderDir 'trust-policy.json') -replace '\\', '/')
      $permUri = 'file://' + ((Join-Path $RenderDir 'permissions-policy.json') -replace '\\', '/')
      if ($DryRun) {
        Show @('aws', 'iam', 'get-role', '--role-name', $RoleName)
        Show @('aws', 'iam', 'create-role', '--role-name', $RoleName, '--assume-role-policy-document', 'file://<rendered>/trust-policy.json')
        Show @('aws', 'iam', 'put-role-policy', '--role-name', $RoleName, '--policy-name', $PolicyName, '--policy-document', 'file://<rendered>/permissions-policy.json')
        Show @('sleep', '10')
        $RoleArn = "arn:aws:iam::${Account}:role/$RoleName"
      } else {
        & aws iam get-role --role-name $RoleName *> $null
        if ($LASTEXITCODE -ne 0) {
          Run 'aws' @('iam', 'create-role', '--role-name', $RoleName, '--assume-role-policy-document', $trustUri) "could not create role $RoleName (check iam:CreateRole permission)" | Out-Null
          Note 'created role, waiting for IAM propagation'
          Start-Sleep -Seconds 10
        }
        Run 'aws' @('iam', 'put-role-policy', '--role-name', $RoleName, '--policy-name', $PolicyName, '--policy-document', $permUri) 'could not attach the permissions policy'
        $RoleArn = Capture 'aws' @('iam', 'get-role', '--role-name', $RoleName, '--query', 'Role.Arn', '--output', 'text') 'could not read the role ARN'
      }
    } finally {
      Remove-Item -Recurse -Force $RenderDir -ErrorAction SilentlyContinue
    }
  }

  # ---- 5. runtime create or update ----
  Step 5 "Creating or updating AgentCore runtime $Name"
  $Artifact = "containerConfiguration={containerUri=$Image}"
  $ListQuery = "agentRuntimes[?agentRuntimeName=='$Name'].agentRuntimeId | [0]"
  if ($DryRun) {
    Show @('aws', 'bedrock-agentcore-control', 'list-agent-runtimes', '--region', $Region, '--query', $ListQuery, '--output', 'text')
    Show @('aws', 'bedrock-agentcore-control', 'create-agent-runtime', '--region', $Region, '--agent-runtime-name', $Name, '--agent-runtime-artifact', $Artifact, '--role-arn', $RoleArn, '--network-configuration', 'networkMode=PUBLIC', '--environment-variables', $EnvShown)
    $RuntimeId = '<runtime-id>'
    $RuntimeArn = "arn:aws:bedrock-agentcore:${Region}:${Account}:runtime/$RuntimeId"
  } else {
    $RuntimeId = Capture 'aws' @('bedrock-agentcore-control', 'list-agent-runtimes', '--region', $Region, '--query', $ListQuery, '--output', 'text') 'could not list agent runtimes'
    if (-not $RuntimeId -or $RuntimeId -eq 'None') {
      $json = Capture 'aws' @('bedrock-agentcore-control', 'create-agent-runtime', '--region', $Region, '--agent-runtime-name', $Name, '--agent-runtime-artifact', $Artifact, '--role-arn', $RoleArn, '--network-configuration', 'networkMode=PUBLIC', '--environment-variables', $EnvReal, '--output', 'json') 'create-agent-runtime failed (if the role was just created, wait a minute and re-run)'
    } else {
      $json = Capture 'aws' @('bedrock-agentcore-control', 'update-agent-runtime', '--region', $Region, '--agent-runtime-id', $RuntimeId, '--agent-runtime-artifact', $Artifact, '--role-arn', $RoleArn, '--network-configuration', 'networkMode=PUBLIC', '--environment-variables', $EnvReal, '--output', 'json') 'update-agent-runtime failed'
    }
    $resp = $json | ConvertFrom-Json
    $RuntimeId = $resp.agentRuntimeId
    $RuntimeArn = $resp.agentRuntimeArn
  }

  # ---- 6. wait for READY ----
  Step 6 'Waiting for runtime to become READY'
  if ($DryRun) {
    Show @('aws', 'bedrock-agentcore-control', 'get-agent-runtime', '--agent-runtime-id', $RuntimeId, '--region', $Region, '--query', 'status', '--output', 'text')
  } else {
    $deadline = (Get-Date).AddMinutes(10)
    while ($true) {
      $status = Capture 'aws' @('bedrock-agentcore-control', 'get-agent-runtime', '--agent-runtime-id', $RuntimeId, '--region', $Region, '--query', 'status', '--output', 'text') 'could not read the runtime status'
      Note "status: $status"
      if ($status -eq 'READY') { break }
      if ($status -like '*FAILED*') { Fail "runtime ended in status $status. Check the CloudWatch logs of the runtime." }
      if ((Get-Date) -ge $deadline) { Fail "timed out after 10 minutes waiting for READY (last status: $status)" }
      Start-Sleep -Seconds 10
    }
  }

  # ---- 7. summary ----
  Step 7 'Done'
  Write-Host "Runtime ARN: $RuntimeArn"
  Write-Host "Log group:   /aws/bedrock-agentcore/runtimes/$RuntimeId-DEFAULT"
  Write-Host 'Chat:'
  Write-Host "  aws bedrock-agentcore invoke-agent-runtime --region $Region --agent-runtime-arn $RuntimeArn --runtime-session-id tokenomics-demo-session-0000000000000001 --cli-binary-format raw-in-base64-out --payload '{`"action`":`"chat`",`"prompt`":`"Research the Sony WH-1000XM5 headphones`"}' chat-out.json"
  Write-Host 'Tokenomics:'
  Write-Host "  aws bedrock-agentcore invoke-agent-runtime --region $Region --agent-runtime-arn $RuntimeArn --runtime-session-id tokenomics-demo-session-0000000000000001 --cli-binary-format raw-in-base64-out --payload '{`"action`":`"tokenomics`"}' tokenomics-out.json"
} catch {
  [Console]::Error.WriteLine("ERROR: $($_.Exception.Message)")
  exit 1
}
