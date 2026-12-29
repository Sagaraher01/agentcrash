"""Everything that AgentCrash needs on AWS.

    Browser -> API Gateway -> API (Fargate) -> SQS -> worker (Fargate) -> Bedrock
                                  |                       |
                                  +---- PostgreSQL (RDS) -+

Choices that keep the cost low, for one learner and a demo: no NAT gateway, no load
balancer, one small database without a standby, and one task per service.
"""

from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_apigatewayv2 as apigw
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as actions
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecr_assets as assets
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_iam as iam
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_secretsmanager as secrets
from aws_cdk import aws_servicediscovery as discovery
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subscriptions
from aws_cdk import aws_sqs as sqs
from constructs import Construct

ROOT = Path(__file__).parents[1]
BOT_MODEL = "openai.gpt-oss-20b-1:0"
HELPER_MODEL = "openai.gpt-oss-120b-1:0"  # A stronger model judges the weaker one.
PORT = 8000
FIRST_USER = "sagar"
MAX_DELIVERIES = 3


class AgentCrashStack(cdk.Stack):
    def __init__(self, scope: Construct, name: str, *, alarm_email: str | None = None,
                 **options) -> None:
        super().__init__(scope, name, **options)
        self.vpc = self._network()
        self.database = self._database()
        self.queue, self.dead_letters = self._queue()
        self.jwt_secret = self._random_secret("JwtSecret", 64)
        self.first_password = self._random_secret("FirstPassword", 24)
        self.image = ecs.ContainerImage.from_asset(
            str(ROOT), file="docker/Dockerfile", platform=assets.Platform.LINUX_AMD64)
        self.cluster = ecs.Cluster(
            self, "Cluster", vpc=self.vpc,
            default_cloud_map_namespace=ecs.CloudMapNamespaceOptions(name="agentcrash.local"),
        )
        self.api = self._api_service()
        self.worker = self._worker_service()
        gateway = self._gateway()
        self._alarms(alarm_email)
        for label, value in {
            "Url": gateway.api_endpoint, "ClusterName": self.cluster.cluster_name,
            "ApiName": self.api.service_name, "WorkerName": self.worker.service_name,
            "DatabaseId": self.database.instance_identifier,
            "PasswordSecret": self.first_password.secret_name,
        }.items():
            cdk.CfnOutput(self, label, value=value)

    def _random_secret(self, name: str, length: int) -> secrets.Secret:
        """AWS makes the value, so no person or file ever holds it."""
        return secrets.Secret(
            self, name, removal_policy=cdk.RemovalPolicy.DESTROY,
            generate_secret_string=secrets.SecretStringGenerator(
                password_length=length, exclude_punctuation=True),
        )

    def _network(self) -> ec2.Vpc:
        # Tasks sit in public subnets to reach AWS services without a NAT gateway. Their
        # security groups accept nothing from the internet. The database has no route out.
        return ec2.Vpc(
            self, "Vpc", max_azs=2, nat_gateways=0,
            subnet_configuration=[
                ec2.SubnetConfiguration(name="tasks", subnet_type=ec2.SubnetType.PUBLIC),
                ec2.SubnetConfiguration(
                    name="data", subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            ],
        )

    def _database(self) -> rds.DatabaseInstance:
        engine = rds.DatabaseInstanceEngine.postgres(version=rds.PostgresEngineVersion.VER_17)
        return rds.DatabaseInstance(
            self, "Database", engine=engine, database_name="agentcrash",
            credentials=rds.Credentials.from_generated_secret("agentcrash"),
            instance_type=ec2.InstanceType("t4g.micro"),
            vpc=self.vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            allocated_storage=20, storage_type=rds.StorageType.GP3, storage_encrypted=True,
            parameters={"rds.force_ssl": "1"},
            backup_retention=cdk.Duration.days(1), multi_az=False, publicly_accessible=False,
            # A demo must leave nothing behind that costs money. For real data, use SNAPSHOT.
            removal_policy=cdk.RemovalPolicy.DESTROY, delete_automated_backups=True,
        )

    def _queue(self) -> tuple[sqs.Queue, sqs.Queue]:
        dead = sqs.Queue(self, "DeadLetters", enforce_ssl=True,
                         retention_period=cdk.Duration.days(14))
        queue = sqs.Queue(
            self, "Scans", enforce_ssl=True, visibility_timeout=cdk.Duration.seconds(180),
            dead_letter_queue=sqs.DeadLetterQueue(queue=dead, max_receive_count=MAX_DELIVERIES),
        )
        return queue, dead

    def _container_options(self) -> dict:
        login = self.database.secret
        return {
            "image": self.image,
            "environment": {
                "AGENTCRASH_PROVIDER": "bedrock",
                "AGENTCRASH_AWS_REGION": self.region, "AWS_DEFAULT_REGION": self.region,
                "AGENTCRASH_QUEUE_URL": self.queue.queue_url,
                "AGENTCRASH_MAX_DELIVERIES": str(MAX_DELIVERIES),
                "AGENTCRASH_BOT_MODEL": BOT_MODEL, "AGENTCRASH_HELPER_MODEL": HELPER_MODEL,
                "AGENTCRASH_CLIENT_ADDRESS_HEADER": "x-client-address",
            },
            "secrets": {
                "AGENTCRASH_DB_HOST": ecs.Secret.from_secrets_manager(login, "host"),
                "AGENTCRASH_DB_USER": ecs.Secret.from_secrets_manager(login, "username"),
                "AGENTCRASH_DB_PASSWORD": ecs.Secret.from_secrets_manager(login, "password"),
                "AGENTCRASH_JWT_SECRET": ecs.Secret.from_secrets_manager(self.jwt_secret),
            },
        }

    def _task(self, name: str) -> ecs.FargateTaskDefinition:
        return ecs.FargateTaskDefinition(self, name, cpu=256, memory_limit_mib=512)

    def _logs(self, name: str) -> ecs.LogDriver:
        group = logs.LogGroup(self, f"{name}Logs", retention=logs.RetentionDays.ONE_WEEK,
                              removal_policy=cdk.RemovalPolicy.DESTROY)
        return ecs.LogDriver.aws_logs(stream_prefix=name.lower(), log_group=group)

    def _service(self, name: str, task: ecs.FargateTaskDefinition, **options):
        service = ecs.FargateService(
            self, name, cluster=self.cluster, task_definition=task, desired_count=1,
            assign_public_ip=True, min_healthy_percent=100, max_healthy_percent=200,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
            circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
            **options,
        )
        self.database.connections.allow_default_port_from(service)
        service.node.default_child.add_resource_dependency(self.database.node.default_child)
        return service

    def _api_service(self) -> ecs.FargateService:
        task = self._task("ApiTask")
        log = self._logs("Api")
        options = self._container_options()
        options["environment"]["AGENTCRASH_FIRST_USER"] = FIRST_USER
        options["secrets"]["AGENTCRASH_FIRST_PASSWORD"] = (
            ecs.Secret.from_secrets_manager(self.first_password))
        migrate = task.add_container(
            "Migrate", **options, logging=log, essential=False,
            command=["python", "-m", "agentcrash.server.admin", "migrate"],
        )
        check = (f"import urllib.request as r; r.urlopen('http://localhost:{PORT}/health',"
                 " timeout=3)")
        api = task.add_container(
            "Api", **self._container_options(), logging=log,
            port_mappings=[ecs.PortMapping(container_port=PORT)],
            health_check=ecs.HealthCheck(
                command=["CMD", "python", "-c", check],
                start_period=cdk.Duration.seconds(30),
            ),
        )
        # New code never runs before its database tables exist.
        api.add_container_dependencies(ecs.ContainerDependency(
            container=migrate, condition=ecs.ContainerDependencyCondition.SUCCESS))
        self.queue.grant_send_messages(task.task_role)
        return self._service(
            "ApiService", task,
            cloud_map_options=ecs.CloudMapOptions(
                name="api", container=api, container_port=PORT,
                dns_record_type=discovery.DnsRecordType.SRV,
                dns_ttl=cdk.Duration.seconds(10)),
        )

    def _worker_service(self) -> ecs.FargateService:
        task = self._task("WorkerTask")
        task.add_container(
            "Worker", **self._container_options(), logging=self._logs("Worker"),
            command=["python", "-m", "agentcrash.server.worker"],
            stop_timeout=cdk.Duration.seconds(60),
        )
        self.queue.grant_consume_messages(task.task_role)
        task.add_to_task_role_policy(iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=[self.format_arn(service="bedrock", account="", resource="foundation-model",
                                       resource_name=model)
                       for model in (BOT_MODEL, HELPER_MODEL)],
        ))
        service = self._service("WorkerService", task)
        # The API task creates the tables.
        service.node.default_child.add_resource_dependency(self.api.node.default_child)
        return service

    def _gateway(self) -> apigw.HttpApi:
        link_group = ec2.SecurityGroup(self, "GatewayLink", vpc=self.vpc)
        self.api.connections.allow_from(link_group, ec2.Port.tcp(PORT))
        link = apigw.VpcLink(
            self, "VpcLink", vpc=self.vpc, security_groups=[link_group],
            subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
        )
        # Overwrite the header, so a caller cannot invent an address.
        mapping = apigw.ParameterMapping().overwrite_header(
            "x-client-address", apigw.MappingValue.context_variable("identity.sourceIp"))
        gateway = apigw.HttpApi(
            self, "Gateway", create_default_stage=False,
            default_integration=integrations.HttpServiceDiscoveryIntegration(
                "Api", self.api.cloud_map_service, vpc_link=link, parameter_mapping=mapping),
        )
        gateway.add_stage(
            "Stage", stage_name="$default", auto_deploy=True,
            throttle=apigw.ThrottleSettings(rate_limit=20, burst_limit=40),
        )
        return gateway

    def _alarms(self, email: str | None) -> None:
        topic = sns.Topic(self, "Alarms", enforce_ssl=True)
        if email:
            topic.add_subscription(subscriptions.EmailSubscription(email))
        for name, metric, about in (
            ("FailedScans", self.dead_letters.metric_approximate_number_of_messages_visible(),
             "A scan failed three times and is in the dead-letter queue"),
            ("OldestScan", self.queue.metric_approximate_age_of_oldest_message(),
             "Scans wait for more than 15 minutes: check the worker"),
        ):
            metric.with_(statistic="Maximum").create_alarm(
                self, name, alarm_description=about, evaluation_periods=1,
                threshold=900 if name == "OldestScan" else 1,
                comparison_operator=(
                    cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD),
                treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
            ).add_alarm_action(actions.SnsAction(topic))
