#!/usr/bin/env bash
# Build, push and deploy the tokenomics demo to Amazon Bedrock AgentCore Runtime.
# Same behaviour, flags and output wording as deploy/publish.ps1. Run from the repository root.
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
NAME=""
REPO="tokenomics-demo"
ROLE_ARN=""
TAG=""
PRESET="optimized"
PROVIDER="bedrock"
LOCAL_ONLY=0
DRY_RUN=0
YES=0
ALLOW_ANTHROPIC=0

usage() {
  cat <<'EOT'
Usage: deploy/publish.sh --name <runtime_name> [options]

  --name <n>            AgentCore runtime name: [a-zA-Z][a-zA-Z0-9_]{0,47} (required)
  --region <r>          AWS region (default: $AWS_REGION or us-east-1)
  --repo <r>            ECR repository (default: tokenomics-demo)
  --role-arn <arn>      Existing execution role (default: create/reuse <name>-agentcore-role)
  --tag <t>             Image tag (default: git short hash, else timestamp)
  --preset <p>          baseline | optimized (default: optimized)
  --provider <p>        bedrock | anthropic (default: bedrock; anthropic needs --allow-anthropic-key)
  --allow-anthropic-key Allow an Anthropic API key in the runtime environment (discouraged)
  --local-only          Build and run the container locally on port 8080, curl /ping, no AWS writes
  --dry-run             Print every command, execute none
  --yes                 Do not ask for confirmation
  -h, --help            Show this help
EOT
}

die() { echo "ERROR: $*" >&2; exit 1; }
step() { echo "[$1/7] $2"; }
note() { echo "      $*"; }
quote() {
  local a="$1"
  if [[ "$a" =~ ^[A-Za-z0-9_./:=,@%+-]+$ ]]; then printf '%s' "$a"; else printf "'%s'" "${a//\'/\'\\\'\'}"; fi
}
show() { local out="+" a; for a in "$@"; do out="$out $(quote "$a")"; done; echo "$out"; }
show_raw() { echo "+ $*"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --region) REGION="${2:?--region needs a value}"; shift 2 ;;
    --name) NAME="${2:?--name needs a value}"; shift 2 ;;
    --repo) REPO="${2:?--repo needs a value}"; shift 2 ;;
    --role-arn) ROLE_ARN="${2:?--role-arn needs a value}"; shift 2 ;;
    --tag) TAG="${2:?--tag needs a value}"; shift 2 ;;
    --preset) PRESET="${2:?--preset needs a value}"; shift 2 ;;
    --provider) PROVIDER="${2:?--provider needs a value}"; shift 2 ;;
    --allow-anthropic-key) ALLOW_ANTHROPIC=1; shift ;;
    --local-only) LOCAL_ONLY=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --yes) YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
done

# ---- validation (before any AWS call) ----
[ -n "$NAME" ] || { usage >&2; die "--name is required"; }
[[ "$NAME" =~ ^[a-zA-Z][a-zA-Z0-9_]{0,47}$ ]] \
  || die "Invalid --name '$NAME': it must start with a letter and contain only letters, digits and underscores (max 48 characters). Hyphens are not allowed."
case "$PRESET" in baseline|optimized) ;; *) die "--preset must be baseline or optimized" ;; esac
case "$PROVIDER" in bedrock|anthropic) ;; *) die "--provider must be bedrock or anthropic" ;; esac
if [ "$PROVIDER" = "anthropic" ] && [ "$ALLOW_ANTHROPIC" -ne 1 ]; then
  die "Refusing to deploy with LLM_PROVIDER=anthropic: environment variables are visible to anyone who can describe the runtime. Use bedrock (default) or keep the key in AWS Secrets Manager. Pass --allow-anthropic-key to override."
fi
if [ -z "$TAG" ]; then TAG="$(git rev-parse --short HEAD 2>/dev/null || date -u +%Y%m%d%H%M%S)"; fi

ROLE_NAME="${NAME}-agentcore-role"
POLICY_NAME="${NAME}-agentcore-policy"
if [ "$PROVIDER" = "anthropic" ]; then
  ORCH_MODEL="${ORCHESTRATOR_MODEL:-claude-sonnet-5-5}"; WORK_MODEL="${WORKER_MODEL:-claude-haiku-5-5}"
else
  ORCH_MODEL="${ORCHESTRATOR_MODEL:-global.anthropic.claude-sonnet-5-5}"; WORK_MODEL="${WORKER_MODEL:-global.anthropic.claude-haiku-5-5}"
fi
TTL="${TOKENOMICS_PRICES_TTL_DAYS:-2}"
ENV_SHOWN="LLM_PROVIDER=${PROVIDER},AWS_REGION=${REGION},ORCHESTRATOR_MODEL=${ORCH_MODEL},WORKER_MODEL=${WORK_MODEL},TOKENOMICS_PRESET=${PRESET},TOKENOMICS_LOG_EVENTS=true,TOKENOMICS_PRICES_PATH=/tmp/tokenomics/prices.yaml,TOKENOMICS_PRICES_TTL_DAYS=${TTL}"
ENV_REAL="$ENV_SHOWN"
if [ "$PROVIDER" = "anthropic" ]; then
  ENV_SHOWN="${ENV_SHOWN},ANTHROPIC_API_KEY=***"
  ENV_REAL="${ENV_REAL},ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:?ANTHROPIC_API_KEY must be set in the environment}"
fi

echo "tokenomics-demo publish"
note "name=${NAME} region=${REGION} repo=${REPO} tag=${TAG} preset=${PRESET} provider=${PROVIDER}"

# ---- 1. prerequisites ----
step 1 "Checking prerequisites"
if [ "$DRY_RUN" -eq 1 ]; then
  ACCOUNT="<account-id>"
  show docker buildx version
  if [ "$LOCAL_ONLY" -eq 0 ]; then
    show aws --version
    show aws sts get-caller-identity --query Account --output text --region "$REGION"
  fi
else
  command -v docker >/dev/null || die "docker is not installed or not on PATH"
  docker buildx version >/dev/null 2>&1 || die "docker buildx is not available (needed for linux/arm64 builds)"
  if [ "$LOCAL_ONLY" -eq 0 ]; then
    command -v aws >/dev/null || die "aws CLI v2 is not installed or not on PATH"
    aws --version 2>&1 | grep -q 'aws-cli/2' || die "aws CLI v2 is required"
    ACCOUNT="$(aws sts get-caller-identity --query Account --output text --region "$REGION")" \
      || die "AWS credentials are not configured (try: aws configure, or aws sso login)"
    note "account ${ACCOUNT}, region ${REGION}"
  fi
fi
[ "$LOCAL_ONLY" -eq 1 ] && ACCOUNT="${ACCOUNT:-local}"
REGISTRY="${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"
IMAGE="${REGISTRY}/${REPO}:${TAG}"

if [ "$LOCAL_ONLY" -eq 0 ] && [ "$DRY_RUN" -eq 0 ] && [ "$YES" -ne 1 ]; then
  read -r -p "About to create or update resources in account ${ACCOUNT}, region ${REGION}. Continue? [y/N] " ans
  case "$ans" in y|Y|yes|YES) ;; *) die "aborted by user" ;; esac
fi

# ---- 2. ECR ----
if [ "$LOCAL_ONLY" -eq 1 ]; then
  step 2 "Ensuring ECR repository ${REPO}: skipped (--local-only)"
elif [ "$DRY_RUN" -eq 1 ]; then
  step 2 "Ensuring ECR repository ${REPO}"
  show aws ecr describe-repositories --repository-names "$REPO" --region "$REGION"
  show aws ecr create-repository --repository-name "$REPO" --image-scanning-configuration scanOnPush=true --region "$REGION"
  show_raw "aws ecr get-login-password --region ${REGION} | docker login --username AWS --password-stdin ${REGISTRY}"
else
  step 2 "Ensuring ECR repository ${REPO}"
  aws ecr describe-repositories --repository-names "$REPO" --region "$REGION" >/dev/null 2>&1 \
    || aws ecr create-repository --repository-name "$REPO" --image-scanning-configuration scanOnPush=true --region "$REGION" >/dev/null \
    || die "could not create ECR repository ${REPO} (check ecr:CreateRepository permission)"
  aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null \
    || die "docker login to ECR failed"
fi

# ---- 3. build and push (or local build + /ping) ----
if [ "$LOCAL_ONLY" -eq 1 ]; then
  LOCAL_IMAGE="tokenomics-demo-local:${TAG}"
  CONTAINER="tokenomics-demo-local-${TAG}"
  step 3 "Building and running ${LOCAL_IMAGE} locally"
  if [ "$DRY_RUN" -eq 1 ]; then
    show docker build -f deploy/Dockerfile -t "$LOCAL_IMAGE" .
    show docker run -d --rm --name "$CONTAINER" -p 8080:8080 -e FAKE_LLM=true -e LLM_PROVIDER=anthropic "$LOCAL_IMAGE"
    show curl -fsS http://127.0.0.1:8080/ping
    show docker stop "$CONTAINER"
  else
    docker build -f deploy/Dockerfile -t "$LOCAL_IMAGE" . || die "docker build failed"
    docker run -d --rm --name "$CONTAINER" -p 8080:8080 -e FAKE_LLM=true -e LLM_PROVIDER=anthropic "$LOCAL_IMAGE" >/dev/null \
      || die "docker run failed (is port 8080 free?)"
    trap 'docker stop "$CONTAINER" >/dev/null 2>&1 || true' EXIT
    ok=0
    for _ in $(seq 1 30); do
      if out="$(curl -fsS http://127.0.0.1:8080/ping 2>/dev/null)"; then ok=1; break; fi
      sleep 2
    done
    [ "$ok" -eq 1 ] || { docker logs "$CONTAINER" 2>&1 | tail -20; die "/ping did not become healthy within 60 s"; }
    note "/ping -> ${out}"
  fi
  step 4 "Ensuring IAM role ${ROLE_NAME}: skipped (--local-only)"
  step 5 "Creating or updating AgentCore runtime ${NAME}: skipped (--local-only)"
  step 6 "Waiting for runtime to become READY: skipped (--local-only)"
  step 7 "Done"
  exit 0
fi

step 3 "Building and pushing image ${IMAGE}"
if [ "$DRY_RUN" -eq 1 ]; then
  show docker buildx build --platform linux/arm64 -f deploy/Dockerfile -t "$IMAGE" --push .
else
  docker buildx build --platform linux/arm64 -f deploy/Dockerfile -t "$IMAGE" --push . || die "image build or push failed"
fi

# ---- 4. IAM role ----
step 4 "Ensuring IAM role ${ROLE_NAME}"
if [ -n "$ROLE_ARN" ]; then
  note "using the supplied role ${ROLE_ARN}"
else
  RENDER_DIR="$(mktemp -d)"
  trap 'rm -rf "$RENDER_DIR"' EXIT
  for f in trust-policy permissions-policy; do
    sed -e "s/__ACCOUNT_ID__/${ACCOUNT}/g" -e "s/__REGION__/${REGION}/g" "deploy/iam/${f}.json" > "${RENDER_DIR}/${f}.json"
  done
  if [ "$DRY_RUN" -eq 1 ]; then
    show aws iam get-role --role-name "$ROLE_NAME"
    show aws iam create-role --role-name "$ROLE_NAME" --assume-role-policy-document "file://<rendered>/trust-policy.json"
    show aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name "$POLICY_NAME" --policy-document "file://<rendered>/permissions-policy.json"
    show sleep 10
    ROLE_ARN="arn:aws:iam::${ACCOUNT}:role/${ROLE_NAME}"
  else
    if ! aws iam get-role --role-name "$ROLE_NAME" >/dev/null 2>&1; then
      aws iam create-role --role-name "$ROLE_NAME" --assume-role-policy-document "file://${RENDER_DIR}/trust-policy.json" >/dev/null \
        || die "could not create role ${ROLE_NAME} (check iam:CreateRole permission)"
      note "created role, waiting for IAM propagation"
      sleep 10
    fi
    aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name "$POLICY_NAME" --policy-document "file://${RENDER_DIR}/permissions-policy.json" \
      || die "could not attach the permissions policy"
    ROLE_ARN="$(aws iam get-role --role-name "$ROLE_NAME" --query Role.Arn --output text)"
  fi
fi

# ---- 5. runtime create or update ----
step 5 "Creating or updating AgentCore runtime ${NAME}"
ARTIFACT="containerConfiguration={containerUri=${IMAGE}}"
if [ "$DRY_RUN" -eq 1 ]; then
  show aws bedrock-agentcore-control list-agent-runtimes --region "$REGION" --query "agentRuntimes[?agentRuntimeName=='${NAME}'].agentRuntimeId | [0]" --output text
  show aws bedrock-agentcore-control create-agent-runtime --region "$REGION" --agent-runtime-name "$NAME" --agent-runtime-artifact "$ARTIFACT" --role-arn "$ROLE_ARN" --network-configuration networkMode=PUBLIC --environment-variables "$ENV_SHOWN"
  RUNTIME_ID="<runtime-id>"
  RUNTIME_ARN="arn:aws:bedrock-agentcore:${REGION}:${ACCOUNT}:runtime/${RUNTIME_ID}"
else
  RUNTIME_ID="$(aws bedrock-agentcore-control list-agent-runtimes --region "$REGION" --query "agentRuntimes[?agentRuntimeName=='${NAME}'].agentRuntimeId | [0]" --output text)"
  if [ -z "$RUNTIME_ID" ] || [ "$RUNTIME_ID" = "None" ]; then
    RESP="$(aws bedrock-agentcore-control create-agent-runtime --region "$REGION" --agent-runtime-name "$NAME" --agent-runtime-artifact "$ARTIFACT" --role-arn "$ROLE_ARN" --network-configuration networkMode=PUBLIC --environment-variables "$ENV_REAL" --output json)" \
      || die "create-agent-runtime failed (if the role was just created, wait a minute and re-run)"
  else
    RESP="$(aws bedrock-agentcore-control update-agent-runtime --region "$REGION" --agent-runtime-id "$RUNTIME_ID" --agent-runtime-artifact "$ARTIFACT" --role-arn "$ROLE_ARN" --network-configuration networkMode=PUBLIC --environment-variables "$ENV_REAL" --output json)" \
      || die "update-agent-runtime failed"
  fi
  RUNTIME_ID="$(echo "$RESP" | python3 -c 'import json,sys; print(json.load(sys.stdin)["agentRuntimeId"])' 2>/dev/null || echo "$RESP" | sed -n 's/.*"agentRuntimeId": *"\([^"]*\)".*/\1/p')"
  RUNTIME_ARN="$(echo "$RESP" | sed -n 's/.*"agentRuntimeArn": *"\([^"]*\)".*/\1/p')"
fi

# ---- 6. wait for READY ----
step 6 "Waiting for runtime to become READY"
if [ "$DRY_RUN" -eq 1 ]; then
  show aws bedrock-agentcore-control get-agent-runtime --agent-runtime-id "$RUNTIME_ID" --region "$REGION" --query status --output text
else
  deadline=$(( $(date +%s) + 600 ))
  while :; do
    STATUS="$(aws bedrock-agentcore-control get-agent-runtime --agent-runtime-id "$RUNTIME_ID" --region "$REGION" --query status --output text)"
    note "status: ${STATUS}"
    case "$STATUS" in
      READY) break ;;
      *FAILED*) die "runtime ended in status ${STATUS}. Check the CloudWatch logs of the runtime." ;;
    esac
    [ "$(date +%s)" -lt "$deadline" ] || die "timed out after 10 minutes waiting for READY (last status: ${STATUS})"
    sleep 10
  done
fi

# ---- 7. summary ----
step 7 "Done"
echo "Runtime ARN: ${RUNTIME_ARN}"
echo "Log group:   /aws/bedrock-agentcore/runtimes/${RUNTIME_ID}-DEFAULT"
echo "Chat:"
echo "  aws bedrock-agentcore invoke-agent-runtime --region ${REGION} --agent-runtime-arn ${RUNTIME_ARN} --runtime-session-id tokenomics-demo-session-0000000000000001 --cli-binary-format raw-in-base64-out --payload '{\"action\":\"chat\",\"prompt\":\"Research the Sony WH-1000XM5 headphones\"}' chat-out.json"
echo "Tokenomics:"
echo "  aws bedrock-agentcore invoke-agent-runtime --region ${REGION} --agent-runtime-arn ${RUNTIME_ARN} --runtime-session-id tokenomics-demo-session-0000000000000001 --cli-binary-format raw-in-base64-out --payload '{\"action\":\"tokenomics\"}' tokenomics-out.json"
