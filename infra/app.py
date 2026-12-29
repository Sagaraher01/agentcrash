"""Deploy with scripts/aws.sh. It asks before it creates anything that costs money."""

import os

import aws_cdk as cdk
from stack import AgentCrashStack

app = cdk.App()
AgentCrashStack(
    app, "AgentCrash",
    env=cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region="ap-south-1"),
    alarm_email=app.node.try_get_context("email"),
)
cdk.Tags.of(app).add("project", "agentcrash")
app.synth()
