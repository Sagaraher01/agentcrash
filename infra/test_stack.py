"""Check the parts of the AWS setup that matter for security and cost.

Run: pytest infra
"""

import json

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template
from stack import AgentCrashStack


@pytest.fixture(scope="module")
def template():
    env = cdk.Environment(account="111122223333", region="ap-south-1")
    return Template.from_stack(AgentCrashStack(cdk.App(), "Test", env=env))


def test_nothing_expensive_is_created(template):
    for kind in ("AWS::EC2::NatGateway", "AWS::ElasticLoadBalancingV2::LoadBalancer",
                 "AWS::ElastiCache::CacheCluster"):
        template.resource_count_is(kind, 0)
    template.has_resource_properties("AWS::RDS::DBInstance", {
        "DBInstanceClass": "db.t4g.micro", "MultiAZ": False, "AllocatedStorage": "20"})


def test_database_is_private_and_encrypted(template):
    template.has_resource_properties("AWS::RDS::DBInstance", {
        "PubliclyAccessible": False, "StorageEncrypted": True})
    template.has_resource_properties("AWS::RDS::DBParameterGroup", {
        "Parameters": {"rds.force_ssl": "1"}})


def test_no_port_is_open_to_the_internet(template):
    for group in template.find_resources("AWS::EC2::SecurityGroup").values():
        assert not group["Properties"].get("SecurityGroupIngress")
    for rule in template.find_resources("AWS::EC2::SecurityGroupIngress").values():
        assert "SourceSecurityGroupId" in rule["Properties"]


def test_only_the_worker_can_call_bedrock_and_only_two_models(template):
    statements = [
        (name, statement)
        for name, policy in template.find_resources("AWS::IAM::Policy").items()
        for statement in policy["Properties"]["PolicyDocument"]["Statement"]
        if "bedrock" in json.dumps(statement["Action"])
    ]
    assert len(statements) == 1
    name, statement = statements[0]
    assert name.startswith("WorkerTask") and statement["Action"] == "bedrock:InvokeModel"
    assert len(statement["Resource"]) == 2 and '"*"' not in json.dumps(statement["Resource"])


def test_secrets_are_not_plain_environment_values(template):
    for task in template.find_resources("AWS::ECS::TaskDefinition").values():
        for container in task["Properties"]["ContainerDefinitions"]:
            plain = {item["Name"] for item in container["Environment"]}
            assert not plain & {"AGENTCRASH_DB_PASSWORD", "AGENTCRASH_JWT_SECRET"}
            assert {"AGENTCRASH_DB_PASSWORD", "AGENTCRASH_JWT_SECRET"} <= {
                item["Name"] for item in container["Secrets"]}


def test_failed_scans_go_to_the_dead_letter_queue(template):
    template.has_resource_properties("AWS::SQS::Queue", {
        "VisibilityTimeout": 180, "RedrivePolicy": Match.object_like({"maxReceiveCount": 3})})


def test_the_gateway_sets_the_caller_address(template):
    template.has_resource_properties("AWS::ApiGatewayV2::Integration", {
        "RequestParameters": {
            "overwrite:header.x-client-address": "$context.identity.sourceIp"}})
