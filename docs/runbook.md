# Runbook for AWS

Everything runs in AWS CloudShell in Mumbai, from the repository folder.

## Before a demo, at least one day earlier

1. `./scripts/aws.sh models` - both lines must say OK.
2. `./scripts/aws.sh deploy` - confirm the cost. With an email address after `deploy`, alarms go there.
3. Open the address, read the password in Secrets Manager, sign in.
4. Run one scan with `review-rule-lost`, so that there is a result to show.

## After the demo

`./scripts/aws.sh destroy`, then look at Billing the next day. Scans and users are gone.

## Problems

| Sign | Look at | Usual reason |
|---|---|---|
| Deploy fails | CloudFormation > AgentCrash > Events, the first red line | account not verified, or a limit |
| The page does not open | `./scripts/aws.sh logs`, ECS service events | API task did not start; database stopped |
| Scan stays "queued" | logs of the worker | worker not running |
| Scan failed with "Bedrock refused the call" | the code in the message | `AccessDenied`: no access to the model. `Throttling`: account limit, wait |
| Alarm FailedScans | logs around that time | fix the cause, then start a new scan. The message is only evidence |
| Alarm OldestScan | logs of the worker | worker stopped or models very slow |

After changing code, run `deploy` again. It replaces the servers one by one and goes back to the
old version if the new one does not start. Database changes are not rolled back.

## Data

The database keeps automatic backups for one day while it exists. `destroy` deletes them too.
