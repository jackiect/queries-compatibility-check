#!/usr/bin/env bash

mkdir -p "$HOME/.local/queries-cdk-cli"
npm install \
  --prefix "$HOME/.local/queries-cdk-cli" \
  aws-cdk@2.1149.0
export PATH="$HOME/.local/queries-cdk-cli/node_modules/.bin:$PATH"
pip install --upgrade pip

# env and toos check
python3 --version;
pip3 --version;
node --version;
cdk --version;
aws sts get-caller-identity;
aws configure get region;
aws ec2 describe-key-pairs --key-names <used-keypair> --query 'KeyPairs[0].{Name:KeyName,Fingerprint:KeyFingerprint}';

aws ec2 describe-subnets \
  --subnet-ids subnet-xxxxx \
  --query 'Subnets[].{
    SubnetId:SubnetId,
    AvailabilityZone:AvailabilityZone,
    CidrBlock:CidrBlock,
    AvailableIpv4:AvailableIpAddressCount
  }' \
  --output table

# project requirements
cd ~/queries-compatibility-check
pip3 install -r requirements.txt

# query_validation requirements pre for cdk
cd ~/queries-compatibility-check/infrastructure/query_validation/lambda_function/
mkdir -p lambda_layer/python && cd lambda_layer/python/
pip3 install -t . pymysql

# query_collection requirements pre for cdk
cd ~/queries-compatibility-check/infrastructure/query_collection/lambda_function/
mkdir -p lambda_layer/dnspython/python && cd lambda_layer/dnspython/python
pip3 install -t . dnspython


cd ~/queries-compatibility-check

# pre cdk resources check
export JSII_RUNTIME_PACKAGE_CACHE=disabled
cdk synth -c env=adsqlmirxx \
  -c vpc=vpc-xxxx \
  -c private_subnets=subnet-xxxxx,subnet-yyyyyy,... \
  -c public_subnets=subnet-xxxxx \
  -c keypair=<used-keypair>

cdk diff -c env=adsqlmirxx \
  -c vpc=vpc-xxxx \
  -c private_subnets=subnet-xxxxx,subnet-yyyyyy,... \
  -c public_subnets=subnet-xxxxx \
  -c keypair=<used-keypair>

## cdk
### bootstrap only need on first time
cdk bootstrap -c env=adsqlmirxx \
  -c vpc=vpc-xxxx \
  -c private_subnets=subnet-xxxxx,subnet-yyyyyy,... \
  -c public_subnets=subnet-xxxxx \
  -c keypair=<used-keypair>

cdk deploy -c env=adsqlmirxx \
  -c vpc=vpc-xxxx \
  -c private_subnets=subnet-xxxxx,subnet-yyyyyy,... \
  -c public_subnets=subnet-xxxxx \
  -c keypair=<used-keypair> \
--require-approval broadening  # 首次执行 deploy 时，--require-approval never

### suffix deploy. 必需！！否则持续计费。destroy 后，下次可以再重新 deploy
cdk destroy -c env=adsqlmirxx \
  -c vpc=vpc-xxxx \
  -c private_subnets=subnet-xxxxx,subnet-yyyyyy,... \
  -c public_subnets=subnet-xxxxx \
  -c keypair=<used-keypair>

### cdk bootstrap → cdk deploy → 创建新的验证与采集基础设施 → 发起采集任务 → 采集结束 → cdk synth → cdk diff → cdk deploy → ... → cdk destroy

# 获取部署后的 API 调用凭证
aws apigateway get-api-keys --include-value --query 'items[].{Name:name,Value:value,Id:id,Enabled:enabled,CreatedDate:createdDate,Description:description}'
