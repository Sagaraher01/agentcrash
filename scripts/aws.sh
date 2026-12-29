#!/usr/bin/env bash
# Run this in AWS CloudShell. It uses your console sign-in, so no access key is needed.
#   aws.sh models          one test call to each model (less than 1 US cent)
#   aws.sh deploy [email]  create or update everything; asks first; the email gets alarms
#   aws.sh status          address, user name and where to find the password
#   aws.sh logs            what the API and the worker did in the last 30 minutes
#   aws.sh stop | start    stop or start the servers and the database
#   aws.sh destroy         remove everything, including the data; asks first
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_REGION=ap-south-1 AWS_DEFAULT_REGION=ap-south-1 AWS_PAGER=""
STACK=AgentCrash
VENV=/tmp/agentcrash-venv  # The home folder of CloudShell holds only 1 GB.

tools() {
  [ -f "$VENV/ready" ] && return
  echo "Preparing the tools (1-2 minutes) ..."
  python3 -m venv /tmp/agentcrash-uv
  /tmp/agentcrash-uv/bin/pip install -q --no-cache-dir uv
  export UV_CACHE_DIR=/tmp/uv-cache UV_PYTHON_INSTALL_DIR=/tmp/uv-python
  /tmp/agentcrash-uv/bin/uv venv -q --clear --python 3.12 "$VENV"
  /tmp/agentcrash-uv/bin/uv pip install -q --python "$VENV/bin/python" \
    -r infra/requirements.txt "$(grep '^boto3==' requirements.txt)"
  touch "$VENV/ready"
}

cdk_run() {
  (cd infra && PATH="$VENV/bin:$PATH" npx -y aws-cdk@2 "$@")
}

output() {
  aws cloudformation describe-stacks --stack-name "$STACK" --output text \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue"
}

confirm() {
  read -r -p "Type yes to continue: " answer
  [ "$answer" = yes ] || { echo "Nothing was changed"; exit 1; }
}

servers() {
  for name in ApiName WorkerName; do
    aws ecs update-service --cluster "$(output ClusterName)" --service "$(output $name)" \
      --desired-count "$1" --query 'service.[serviceName,desiredCount]' --output text
  done
}

status() {
  echo "Open:      $(output Url)"
  echo "User:      sagar"
  echo "Password:  AWS console > Secrets Manager > $(output PasswordSecret) > Retrieve secret value"
}

case "${1:-}" in
  models)
    tools
    PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 "$VENV/bin/python" scripts/check_models.py
    ;;
  deploy)
    cat <<'TEXT'
This creates a network, a database, a queue, two small servers and an HTTPS address in Mumbai.
Estimated cost while it runs: about 1.5 US dollars a day (45 a month), plus model calls.
Your free credits pay first. "aws.sh stop" lowers the cost, "aws.sh destroy" ends it.
TEXT
    confirm
    tools
    # A new account does not have this role yet, and the first cluster can fail without it.
    aws iam create-service-linked-role --aws-service-name ecs.amazonaws.com >/dev/null 2>&1 || true
    account="$(aws sts get-caller-identity --query Account --output text)"
    cdk_run bootstrap "aws://$account/$AWS_REGION"
    echo "Creating everything takes 10-20 minutes. Keep this tab open."
    cdk_run deploy "$STACK" --require-approval never ${2:+-c "email=$2"}
    status
    ;;
  status) status ;;
  logs)
    for group in $(aws logs describe-log-groups --log-group-name-prefix "$STACK-" \
        --query 'logGroups[].logGroupName' --output text); do
      echo "== $group"
      aws logs tail "$group" --since 30m --format short
    done
    ;;
  stop)
    servers 0
    aws rds stop-db-instance --db-instance-identifier "$(output DatabaseId)" \
      --query 'DBInstance.DBInstanceStatus' --output text
    echo "Storage and secrets still cost a little. AWS starts the database again after 7 days."
    ;;
  start)
    id="$(output DatabaseId)"
    aws rds start-db-instance --db-instance-identifier "$id" \
      --query 'DBInstance.DBInstanceStatus' --output text
    echo "Waiting for the database (5-10 minutes) ..."
    aws rds wait db-instance-available --db-instance-identifier "$id"
    servers 1
    status
    ;;
  destroy)
    echo "This deletes AgentCrash on AWS with all scans and users. It cannot be undone."
    confirm
    tools
    cdk_run destroy "$STACK" --force
    echo "Only the CDK tool's own storage is left (stack CDKToolkit). It costs a few cents a month."
    ;;
  *) sed -n '2,8p' "$0"; exit 1 ;;
esac
