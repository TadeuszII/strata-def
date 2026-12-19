# Deploying strata-def to LocalStack with CloudFormation

The whole environment is described by three CloudFormation stacks. They are tried on LocalStack, an
emulated AWS account on your computer. The templates contain nothing specific to LocalStack; only
`localstack.compose.yaml` and `deploy-localstack.sh` do. Run every command from the repository root.

> **Before deploying these templates to real AWS:** add the API key and request limit (step C11) and
> HTTPS on the load balancer. Without them the API is open to the whole internet, unprotected.

> **Until step C9 the API service always has exactly 1 task.** Scans are kept in the memory of the
> process: with 2 tasks, a scan started in one is unknown to the other.

## Requirements

- Docker Desktop; on Windows with WSL integration turned on for your distribution.
- Docker Desktop → Settings → Resources → Network → Port binding behavior set to **Localhost only**.
  LocalStack publishes the ports of ECS tasks without a host address, so with the default setting the
  API is visible in your local network. How to check it: see [Check](#check).
- A LocalStack plan that includes ECS, ECR and ELB (the student plan does) and its auth token.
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

The script creates the network and registry stacks, builds the image and pushes it to ECR, creates
the application stack and prints the address of the load balancer. Set `OWNER` to change the `Owner`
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

Check the templates with cfn-lint:

```bash
uvx cfn-lint deploy/cloudformation/network.yaml deploy/cloudformation/registry.yaml deploy/cloudformation/app.yaml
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
| `strata-def-app` | `app.yaml` | ECS cluster, log group, execution role, task definition, security groups, load balancer, ECS service |

ECR is a stack of its own because the image must be in the repository before the ECS service is
created. The application stack uses the exported outputs of the other two.

A deployment of a new version stops the old task before it starts the new one (0-100 %), so two tasks
never run at once. The reason is that scans are kept in the memory of the process. The cost is a short
break and the loss of those scans. After step C9, when scans are in the database, the service returns
to a normal deployment without a break.

## Limits of LocalStack

CloudFormation:

- Unsupported resource types are skipped silently, so `CREATE_COMPLETE` proves nothing. Check each
  resource with its own `describe` command.
- `Fn::Cidr` and `Fn::GetAZs` are not supported, so zones and address ranges are parameters.
- Stack updates are limited, so stacks are always created from zero.
- Inbound rules written inside a security group are dropped silently. `app.yaml` defines them as
  separate `AWS::EC2::SecurityGroupIngress` resources, which are recorded.
- Tags of the NAT gateway and the Elastic IP are dropped.

Recorded, but without effect:

- Security groups, encryption, subnets, routes and the NAT gateway. The task runs in the Docker
  network of LocalStack and has an address from that network.
- IAM permissions: a user without any policy can call every service.
- `ReadonlyRootFilesystem` and the `/tmp` volume: the container has a writable root file system.
  The user, the dropped capabilities, the health check, and the CPU and memory limits are applied.

Different from AWS:

- The load balancer answers on port 4566, not on the listener port 80.
- The port of the ECS task is also published directly on your computer, on a random port. The port
  binding setting from the requirements keeps it on the loopback address.

## Differences between Fargate and docker compose

- Fargate has no `no-new-privileges` option.
- Fargate has no `tmpfs`; `/tmp` is a volume on the ephemeral storage of the task. On AWS such a
  volume may belong to root and not be writable by user 10001. The API does not write to `/tmp`.
