# Deploying strata-def to LocalStack with CloudFormation

The whole environment is described by four CloudFormation stacks. They are tried on LocalStack, an
emulated AWS account on your computer. The templates contain nothing specific to LocalStack; only
`localstack.compose.yaml` and `deploy-localstack.sh` do. Run every command from the repository root.

> **Before deploying these templates to real AWS:** add the API key and request limit (step C11) and
> HTTPS on the load balancer. Without them the API is open to the whole internet, unprotected.

> **The API service of this version does not start here until step 9d.** The API needs a database
> with the tables, but these templates do not give it the `DB_*` settings yet and do not run the
> migrations. The other stacks work.

> **The API service always has exactly 1 task.** Only the task that runs a scan knows that it is
> running, and a starting task marks all unfinished scans as failed.

## Requirements

- Docker Desktop; on Windows with WSL integration turned on for your distribution.
- Docker Desktop → Settings → Resources → Network → Port binding behavior set to **Localhost only**.
  LocalStack publishes the ports of ECS tasks without a host address, so with the default setting the
  API is visible in your local network. How to check it: see [Check](#check).
- A LocalStack plan that includes ECS, ECR, ELB, RDS, S3 and Secrets Manager (the student plan does)
  and its auth token.
- Internet access while deploying: LocalStack downloads PostgreSQL when the database is created.
- AWS CLI, installed as a user tool. It is not a dependency of this repository:

```bash
uv tool install awscli
```

The LocalStack documentation recommends its own CLI, `lstk`. It is not needed here: compose starts
LocalStack and the plain AWS CLI talks to it.

Set `LOCALSTACK_AUTH_TOKEN` in `.env` (see `.env.example`). Never commit `.env`.

## Start LocalStack

```bash
docker compose -f deploy/cloudformation/localstack.compose.yaml --env-file .env up -d --wait
```

**Warning:** the container gets the Docker socket, because LocalStack runs ECS tasks as containers.
This gives LocalStack full control over Docker on your computer.

## Deploy

```bash
deploy/cloudformation/deploy-localstack.sh
```

The script creates the network, registry and data stacks, builds the image and pushes it to ECR,
creates the application stack and prints the address of the load balancer. The data stack takes one to
two minutes, because LocalStack installs PostgreSQL for the database. Set `OWNER` to change the `Owner`
tag (default `TadeuszII`).

It works only on an empty LocalStack. When a `strata-def-*` stack exists, it stops with a message:
remove LocalStack and start it again, as described below.

## Check

Every address in the `PORTS` column must be `127.0.0.1` or `[::1]`, also for the ECS task (the
container named `ls-ecs-...`). If you see `0.0.0.0` or `[::]`, stop LocalStack and correct the port
binding setting of Docker Desktop:

```bash
docker ps --format 'table {{.Names}}\t{{.Ports}}'
```

Use the address printed by the script:

```bash
curl -s http://<load-balancer>:4566/health
```

```bash
curl -s -X POST http://<load-balancer>:4566/scan -H 'Content-Type: application/json' -d '{"url": "https://paypal.com@evil.com/login"}'
```

```bash
curl -s "http://<load-balancer>:4566/scan/<scan_id>?wait=true"
```

Logs of the API from CloudWatch:

```bash
AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test aws --endpoint-url http://localhost:4566 --region eu-central-1 logs filter-log-events --log-group-name /strata-def/api --query 'events[].message'
```

### Database

These commands log in with the password from Secrets Manager and print the version of the running
server. The password goes only into a variable of the shell, never to the screen; `docker run -e
PGPASSWORD` passes it on by name. `psql` comes from the `postgres:18` image and joins the network of
the LocalStack container, where the database listens. Paste the whole block at once:

```bash
(
  export AWS_ENDPOINT_URL=http://localhost:4566 AWS_DEFAULT_REGION=eu-central-1
  export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test
  output() {
    aws cloudformation describe-stacks --stack-name strata-def-data \
      --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
  }
  secret="$(aws secretsmanager get-secret-value --secret-id "$(output DatabaseSecretArn)" \
    --query SecretString --output text)"
  PGPASSWORD="$(printf '%s' "$secret" | python3 -c 'import json, sys; print(json.load(sys.stdin)["password"])')"
  export PGPASSWORD
  docker run --rm -e PGPASSWORD --network container:localstack-main postgres:18 \
    psql -h 127.0.0.1 -p "$(output DatabasePort)" -U strata -d strata -c 'select version();'
)
```

Do not rely on `EngineVersion` from `describe-db-instances`: LocalStack shows there the version that
was ordered, not the one that runs.

### Buckets

Write a file, read it back and delete it. Repeat with `strata-def-evidence-000000000000`:

```bash
(
  export AWS_ENDPOINT_URL=http://localhost:4566 AWS_DEFAULT_REGION=eu-central-1
  export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test
  file=s3://strata-def-snapshots-000000000000/check.txt
  echo "strata test" | aws s3 cp - "$file"
  aws s3 cp "$file" -
  aws s3 rm "$file"
)
```

### Templates

Check the templates with cfn-lint:

```bash
uvx cfn-lint deploy/cloudformation/network.yaml deploy/cloudformation/registry.yaml deploy/cloudformation/data.yaml deploy/cloudformation/app.yaml
```

## Remove

```bash
docker compose -f deploy/cloudformation/localstack.compose.yaml --env-file .env down -v
```

No state is kept, so the next deployment always starts from zero. `-v` removes the anonymous volume
of the LocalStack image. The stopped container of the ECS task stays behind; remove it with:

```bash
docker ps -aq --filter name=ls-ecs- --filter status=exited | xargs -r docker rm
```

## Stacks

| Stack | Template | Content |
|---|---|---|
| `strata-def-network` | `network.yaml` | VPC, 2 public and 2 private subnets in 2 zones, internet gateway, one NAT gateway, route tables |
| `strata-def-registry` | `registry.yaml` | ECR repository `strata-def-app` |
| `strata-def-data` | `data.yaml` | S3 buckets for snapshots and evidence, secret with the database password, PostgreSQL 18 database with its subnet group and security group |
| `strata-def-app` | `app.yaml` | ECS cluster, log group, execution role, task definition, security groups, load balancer, ECS service |

ECR is a stack of its own because the image must be in the repository before the ECS service is
created. The order is network, registry, data, image push, app. The data stack uses the exported
outputs of the network stack; the application stack uses those of the other three.

**The API uses the database, but these templates do not connect it yet.** `app.yaml` only opens the
network path from the API tasks to the database. The API gets its database settings in step 9d; until
then its task definition has no secret, its roles give no access to one, and the API stops at the start
with `DB_USER must be set`. Nothing uses the buckets yet.

A deployment of a new version stops the old task before it starts the new one (0-100 %), so two tasks
never run at once. The reason is that a starting task marks all unfinished scans as failed, also those
of another task. The cost is a short break and the loss of the running scans; finished ones stay in the
database.

## Limits of LocalStack

CloudFormation:

- Unsupported resource types are skipped silently, so `CREATE_COMPLETE` proves nothing. Check each
  resource with its own `describe` command.
- `Fn::Cidr` and `Fn::GetAZs` are not supported, so zones and address ranges are parameters.
- Stack updates are limited, so stacks are always created from zero.
- Rules written inside a security group are dropped silently. `app.yaml` defines the rules as separate
  resources, which are recorded. The outbound rule to `127.0.0.1/32`, which must be inside the group,
  is lost, so every group keeps the default rule that allows all outbound traffic. On AWS the rule
  inside the group removes that default.
- Separate security group rules get companions that are not in the templates: every inbound rule is
  repeated with the group itself as the source, and every rule that names another group is repeated
  for `127.0.0.1/32`.
- `DeletionPolicy: Snapshot` is ignored: deleting the data stack deletes the database without a
  snapshot.
- Tags of the NAT gateway and the Elastic IP are dropped.

Recorded, but without effect:

- Security groups, subnets, routes and the NAT gateway. The task runs in the Docker network of
  LocalStack and has an address from that network. The database accepts connections that its security
  group does not allow.
- Encryption of the buckets and of the database. Files of the buckets lie unencrypted in the container.
- The block on public access to the buckets: a request without credentials can list and read them.
- IAM permissions: a user without any policy can call every service.
- `ReadonlyRootFilesystem` and the `/tmp` volume: the container has a writable root file system.
  The user, the dropped capabilities, the health check, and the CPU and memory limits are applied.

Different from AWS:

- The database is a real PostgreSQL server, but it runs as a process inside the `localstack-main`
  container, not in a container of its own. It listens on a port from the range 4510-4559, not on
  5432. Logging in with a wrong password is refused.
- The LocalStack documentation lists PostgreSQL 13 to 17 and says that a newer version is replaced by
  17. LocalStack 2026.12.0 does install and run version 18 (18.7 when tested). Check it with
  `select version()` after changing the LocalStack version.
- The load balancer answers on port 4566, not on the listener port 80.
- The port of the ECS task is also published directly on your computer, on a random port. The port
  binding setting from the requirements keeps it on the loopback address.

## Differences between Fargate and docker compose

- Fargate has no `no-new-privileges` option.
- Fargate has no `tmpfs`; `/tmp` is a volume on the ephemeral storage of the task. On AWS such a
  volume may belong to root and not be writable by user 10001. The API does not write to `/tmp`.
