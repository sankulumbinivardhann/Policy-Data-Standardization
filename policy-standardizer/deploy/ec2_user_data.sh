#!/bin/bash
# Owner: Member 3 | Layer: deployment | Purpose: EC2 first-boot setup (paste as "User data" when launching).
# Replace every <...> placeholder before use. Runs once, as root, on Amazon Linux 2023.
set -euxo pipefail
exec > /var/log/policy-setup.log 2>&1

dnf install -y git python3.11 cronie
systemctl enable --now crond

sudo -u ec2-user bash <<'EOS'
set -eux
cd /home/ec2-user
git clone https://github.com/sankulumbinivardhann/Policy-Data-Standardization.git
cd Policy-Data-Standardization/policy-standardizer
python3.11 -m venv venv
venv/bin/pip install -q -r requirements.txt

# No AWS_PROFILE and no password: the instance's IAM role signs S3/Secrets Manager calls.
cat > .env <<'ENV'
STORAGE_MODE=s3
S3_BUCKET=<your-bucket-name>
AWS_REGION=ap-south-1
DB_MODE=postgres
DB_HOST=<your-rds-endpoint>
DB_PORT=5432
DB_NAME=policydb
DB_USER=policyadmin
DB_SECRET_ID=<arn-of-the-rds-managed-secret>
SCHEMA_CONFIG_PATH=config/schema_config.json
RULES_CONFIG_PATH=config/rules_config.json
ENV

mkdir -p /home/ec2-user/incoming
cat > /home/ec2-user/run_pipeline.sh <<'SH'
#!/bin/bash
# Copy new regional files from S3 landing/ and run the pipeline on them.
set -e
cd /home/ec2-user/Policy-Data-Standardization/policy-standardizer
aws s3 sync s3://<your-bucket-name>/landing/ /home/ec2-user/incoming/ --delete --region ap-south-1
venv/bin/python -m src.pipeline --input /home/ec2-user/incoming
SH
chmod +x /home/ec2-user/run_pipeline.sh

# Every night at 02:00 India time (server clock is UTC, so 20:30 UTC)
echo "30 20 * * * /home/ec2-user/run_pipeline.sh >> /home/ec2-user/pipeline.log 2>&1" | crontab -
EOS

touch /home/ec2-user/SETUP_DONE
