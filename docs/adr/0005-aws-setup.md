# 5. AWS setup: Fargate, API Gateway and CDK in Mumbai

Status: proposed, 29 December 2026. Deployment waits for the owner's approval of the cost.

## Problem

AgentCrash needs a public HTTPS address, a worker that runs for minutes, a database and a model,
for one learner and a demo. The budget is Rs 2,000 to 3,000 a month, and the account is a new
Free plan account that is fixed to the Mumbai Region.

## Options and decisions

**Servers: ECS Fargate.** The worker holds a scan for several minutes and renews its queue
message. Lambda stops after 15 minutes and would split the workflow. One EC2 machine with Docker
Compose is cheaper, but then patching, restarts and secrets are manual work.

**Entry: API Gateway HTTP API with a private link.** It gives HTTPS without buying a domain,
limits requests, and costs money only per request. A load balancer costs money every hour.

**No NAT gateway.** It costs more than both servers together. The servers have public addresses
for outgoing calls, and their security groups accept only the gateway link. The database sits in
subnets without any route to the internet. A company would use private subnets with a NAT gateway
or VPC endpoints.

**Database: one small RDS PostgreSQL without a standby.** Aurora costs more. If the zone fails,
the demo is down until it returns.

**Models: `gpt-oss-20b` for the bot, `gpt-oss-120b` for the planner, attacker, judge and fixer.**
AWS offers both inside Mumbai and through the Converse API. The judge is stronger than the bot
that it judges. `scripts/aws.sh models` checks tool use with a real call, because the AWS page
for these models does not promise it on this endpoint.

**Infrastructure code: AWS CDK in Python.** The owner chose it over Terraform: same language as
the application, and tests can check the result.

**First user:** AWS makes a random password in Secrets Manager. No shell access to the servers
is needed.

## Cost, always on (estimate, December 2026)

| Part | US dollars a month |
|---|---|
| 2 servers (0.25 vCPU, 0.5 GB) | 19 |
| Database db.t4g.micro with 20 GB | 18 |
| 2 public IPv4 addresses | 7 |
| Secrets and other small parts | 2 |
| **Total** | **about 46, or 1.5 a day** |

This is over the budget for a full month, so it runs for tests and demos only. Model calls are
extra. ARM servers cost about 45% less, but the image must then be built on an ARM machine.

## Consequences

- The tests in `infra/` fail if somebody adds a NAT gateway or load balancer, opens a port to the
  internet, or gives a service more Bedrock access.
- Deleting the stack deletes the data. That is right for a demo and wrong for real customers.
- Fixed costs dominate. More users would first need a second API task, then a larger database.
