#!/usr/bin/env bash
set -euo pipefail

# Amazon Linux 2023 bootstrap for the Nexus-AI single-instance starter topology.
# The instance profile must include AmazonSSMManagedInstanceCore.
dnf install -y docker git
systemctl enable --now docker
systemctl enable --now amazon-ssm-agent || true
usermod -aG docker ec2-user
install -d -m 0750 -o ec2-user -g ec2-user /opt/nexus-ai

# Production secrets are deliberately not created here. The deployment must
# provide /opt/nexus-ai/.env.production through the approved secret workflow.
