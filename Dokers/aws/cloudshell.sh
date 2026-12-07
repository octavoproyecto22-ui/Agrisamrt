#!/bin/bash
# Uso: bash cloudshell.sh PAQUETE IP_PUBLICA/32 [REGION] [completa|cloud] [STACK]
set -Eeuo pipefail
if [ "$#" -lt 2 ]; then
  echo "Uso: bash cloudshell.sh agrismart-replica.tar.gz TU_IP_PUBLICA/32 [us-east-1] [completa|cloud] [agrismart-replica]" >&2
  exit 2
fi
PACKAGE=$(realpath "$1")
ALLOWED_CIDR=$2
REGION="${3:-${AWS_REGION:-us-east-1}}"
DEPLOY_MODE="${4:-completa}"
STACK="${5:-agrismart-replica}"
case "$DEPLOY_MODE" in completa) INSTANCE_TYPE=t3.large ;; cloud) INSTANCE_TYPE=t3.medium ;; *) echo 'Modo invalido' >&2; exit 2 ;; esac
python3 - "$ALLOWED_CIDR" "$STACK" <<'PY'
import ipaddress,re,sys
net=ipaddress.ip_network(sys.argv[1], strict=True)
assert net.version == 4 and net.prefixlen > 0, 'Indica un CIDR IPv4 especifico'
assert re.fullmatch(r'[A-Za-z][A-Za-z0-9-]{0,100}',sys.argv[2]), 'Nombre de stack invalido'
PY
test -f "$PACKAGE"
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
TEMPLATE="$SCRIPT_DIR/infra.json"
test -f "$TEMPLATE"
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text --region "$REGION")
if aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" >/dev/null 2>&1; then
  echo "El stack $STACK ya existe. Usa otro nombre para una replica nueva; este script no reemplaza instalaciones." >&2
  exit 1
fi
BUCKET="agrismart-$ACCOUNT_ID-$REGION-$(date +%s)-$RANDOM"
SHA256=$(sha256sum "$PACKAGE" | awk '{print $1}')
KEY="releases/$SHA256.tar.gz"
aws cloudformation validate-template --template-body "file://$TEMPLATE" --region "$REGION" >/dev/null
if [ "$REGION" = us-east-1 ]; then
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null
else
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" --create-bucket-configuration "LocationConstraint=$REGION" >/dev/null
fi
aws s3api put-public-access-block --bucket "$BUCKET" --region "$REGION" --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$BUCKET" --region "$REGION" --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3 cp "$PACKAGE" "s3://$BUCKET/$KEY" --region "$REGION" --sse AES256 --only-show-errors
printf 'Stack=%s\nRegion=%s\nBucket=%s\nKey=%s\n' "$STACK" "$REGION" "$BUCKET" "$KEY" > "$SCRIPT_DIR/despliegue-$STACK.txt"
echo "Se crearan EC2 $INSTANCE_TYPE, IPv4 publica, disco EBS cifrado de 40 GiB y red nueva. Estos recursos generan cargos."
aws cloudformation deploy --template-file "$TEMPLATE" --stack-name "$STACK" --region "$REGION" \
  --capabilities CAPABILITY_IAM --disable-rollback \
  --parameter-overrides "AllowedCidr=$ALLOWED_CIDR" "ArtifactBucket=$BUCKET" "ArtifactKey=$KEY" \
    "ArtifactSha256=$SHA256" "DeploymentMode=$DEPLOY_MODE" "InstanceType=$INSTANCE_TYPE"
aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" --query 'Stacks[0].Outputs' --output table
