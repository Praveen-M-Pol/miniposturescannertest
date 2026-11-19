# Deploying Mini Gauntlet on AWS

This is a design note only; nothing here has been deployed. I chose AWS because most of the check catalog targets AWS, and a live scanner would most likely run there first.

## Architecture

```
Route 53 ─► CloudFront (+ WAF) ─┬─► S3 (private, OAC)              static dashboard build
                                └─► ALB (HTTPS, ACM cert) ─► ECS Fargate "api"  (private subnets)
                                                                  │  enqueue scan
                                                                  ▼
                                                     SQS ─► ECS Fargate "scanner-worker"
                                                                  │ sts:AssumeRole (read-only, per customer account)
                                    RDS PostgreSQL (Multi-AZ) ◄───┘
```

- **Compute:**
  - **ECS on Fargate**, with two services built from the same API image.
  - `api` serves HTTP and puts scans on an **SQS** queue. That replaces the in-process `BackgroundTasks`, so a deploy or crash no longer loses a running scan.
  - `scanner-worker` consumes the queue with `MAX_WORKERS` threads.
  - Each service runs at least 2 tasks across 2 AZs. The worker auto-scales on queue depth.
- **Dashboard:** the Vite build goes to a private **S3** bucket served through **CloudFront** with Origin Access Control. CloudFront routes `/api/*` to the ALB, so the browser stays same-origin (no CORS, matching the local nginx setup). CloudFront response headers carry the same CSP.
- **Database:**
  - **RDS for PostgreSQL**, Multi-AZ, encrypted with KMS, automated backups with point-in-time recovery, and `DATABASE_URL=postgresql+psycopg://…`.
  - Schema changes move from `create_all` to Alembic migrations, run as a one-off ECS task before each deploy.
  - For a small tenant count, Aurora Serverless v2 is a cheaper alternative.
- **Networking:**
  - A VPC with public subnets (ALB only) and private subnets (tasks, RDS).
  - Security groups: ALB → api on 8000 only, tasks → RDS on 5432 only. RDS is not publicly accessible.
  - Egress from the tasks goes through NAT. VPC endpoints for SQS, Secrets Manager, ECR, CloudWatch Logs and STS keep that traffic off the internet.
  - AWS WAF on CloudFront handles rate limiting and the managed rule sets, replacing nginx's `limit_req`.
  - **User authentication:** the ALB's built-in OIDC authentication (Cognito or the company IdP) sits in front of the dashboard and the API. Locally, the dashboard is trusted because it's bound to localhost; in production every human user signs in.
  - `ENABLE_DOCS=false` in production.
- **Secrets:**
  - No secrets in images or task definitions.
  - The RDS credentials are RDS-managed in **Secrets Manager** with rotation.
  - The API key for `POST /api/scans` is also in Secrets Manager, passed as `API_KEY`, which replaces the generated key file used locally. Rotate it by updating the secret and redeploying.
  - ECS injects both through the task definition `secrets:` field. The task role can read only those two ARNs.
- **Logs and monitoring:**
  - Containers log JSON to **CloudWatch Logs** (awslogs driver, 30-day retention), with the scan ID on every line.
  - CloudWatch alarms cover ALB 5xx, unhealthy targets, SQS oldest-message age, a dead-letter queue (DLQ) that isn't empty, and RDS CPU and storage. Alarms go to SNS.
  - Container Insights for task metrics. CloudTrail for the audit trail of the scanner's role.
- **Customer accounts:** each scanned account has an IAM role `MiniGauntletReadOnly`. Its trust policy allows only the worker's task role, and only with a per-customer `sts:ExternalId`, which prevents the confused-deputy problem. The worker gets short-lived credentials with `sts:AssumeRole`, so no customer keys are ever stored.

## CI/CD without long-lived keys

1. GitHub Actions authenticates to AWS with **OIDC**:
   - An IAM OIDC provider for `token.actions.githubusercontent.com`.
   - A role `gha-deploy` whose trust policy requires `aud = sts.amazonaws.com` and `sub = repo:<org>/<repo>:environment:production`.
   - The workflow uses `aws-actions/configure-aws-credentials` with `role-to-assume`. There are no access keys in GitHub secrets.
2. On a push to `main`, after the existing lint, test and build jobs:
   1. Push the images to **ECR**, tagged with the git SHA. Scan-on-push is on, and tags are immutable.
   2. Run the migration task.
   3. Run `aws ecs update-service` with the new task definition, as a rolling deploy with the circuit breaker and automatic rollback.
   4. Run `aws s3 sync` for the dashboard and invalidate CloudFront.
3. `gha-deploy` may only:
   - push to the two ECR repositories;
   - register task definitions;
   - update the two ECS services;
   - `iam:PassRole` on the two task roles;
   - write to the dashboard bucket;
   - create CloudFront invalidations.

   The `production` GitHub environment requires a reviewer to approve each deploy.

## Least-privilege, read-only permissions for a live scanner

These go in the `MiniGauntletReadOnly` role in each customer AWS account. The scanner only lists and describes resources; it never reads object data or secrets.

| Check | IAM actions |
|---|---|
| AWS-S3-01 | `s3:ListAllMyBuckets`, `s3:GetBucketLocation`, `s3:GetBucketPublicAccessBlock`, `s3:GetAccountPublicAccessBlock` (account-level block) |
| AWS-EC2-01 | `ec2:DescribeRegions`, `ec2:DescribeSecurityGroups`, `ec2:DescribeSecurityGroupRules` |
| AWS-IAM-01 | `iam:ListUsers`, `iam:GetLoginProfile` (console access), `iam:ListMFADevices` |
| AWS-IAM-02 | `iam:ListUsers`, `iam:ListAccessKeys` (status and CreateDate; never the secret) |
| AWS-RDS-01 | `rds:DescribeDBInstances` |
| Caller identity | `sts:GetCallerIdentity` |

All of these support `Resource: "*"` only, or are list operations, so the policy restricts by action rather than by resource. Optionally, `iam:GenerateCredentialReport` with `iam:GetCredentialReport` can replace the per-user calls for large accounts.

**For the Azure and GCP checks** (when connectors are added), the equivalents are:

- **Azure:** a custom role with `Microsoft.Storage/storageAccounts/read` and `Microsoft.Network/networkSecurityGroups/read`, assigned at subscription scope to a workload-identity app registration (federated credentials, no client secret).
- **Google Cloud:** a custom role with `storage.buckets.list`, `storage.buckets.get`, `storage.buckets.getIamPolicy` and `compute.firewalls.list`, granted to a service account reached through Workload Identity Federation (no JSON keys).

## Rough cost (small deployment, us-east-1)

| Item | Approx. per month |
|---|---|
| 2 small Fargate API tasks and 1 worker | ~$30 |
| RDS db.t4g.micro, Multi-AZ | ~$30 |
| ALB | ~$20 |
| NAT gateway | ~$35 (one NAT; VPC endpoints reduce its traffic) |
| CloudFront, S3, SQS, CloudWatch | a few dollars |
| **Total** | **roughly $120 per month** |
