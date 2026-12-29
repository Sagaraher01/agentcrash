"""The SQS queue between the API and the worker."""

import json
import uuid
from functools import lru_cache

import boto3
from botocore.config import Config

from agentcrash.server.config import get_settings

VISIBLE_AFTER = 180  # Seconds before SQS gives an unfinished message to another worker.


@lru_cache
def get_client():
    settings = get_settings()
    return boto3.client(
        "sqs", region_name=settings.aws_region, endpoint_url=settings.aws_endpoint_url,
        config=Config(connect_timeout=5, read_timeout=30,
                      retries={"max_attempts": 3, "mode": "standard"}),
    )


def send(scan_id: uuid.UUID, action: str, attempt: int = 0) -> None:
    """The message holds only an ID and an action. All data stays in the database."""
    get_client().send_message(
        QueueUrl=get_settings().queue_url,
        MessageBody=json.dumps(
            {"scan_id": str(scan_id), "action": action, "attempt": attempt}
        ),
    )


def receive(wait: int = 20) -> dict | None:
    messages = get_client().receive_message(
        QueueUrl=get_settings().queue_url, MaxNumberOfMessages=1, WaitTimeSeconds=wait,
        VisibilityTimeout=VISIBLE_AFTER,
        MessageSystemAttributeNames=["ApproximateReceiveCount"],
    ).get("Messages", [])
    return messages[0] if messages else None


def extend(message: dict, seconds: int = VISIBLE_AFTER) -> None:
    get_client().change_message_visibility(
        QueueUrl=get_settings().queue_url, ReceiptHandle=message["ReceiptHandle"],
        VisibilityTimeout=seconds,
    )


def delete(message: dict) -> None:
    get_client().delete_message(
        QueueUrl=get_settings().queue_url, ReceiptHandle=message["ReceiptHandle"]
    )


def create_local_queues(name: str) -> str:
    """Create the queue and its dead-letter queue in the local stand-in for SQS."""
    client = get_client()
    dead = client.create_queue(QueueName=f"{name}-dead")["QueueUrl"]
    arn = client.get_queue_attributes(QueueUrl=dead, AttributeNames=["QueueArn"])
    redrive = {"deadLetterTargetArn": arn["Attributes"]["QueueArn"],
               "maxReceiveCount": get_settings().max_deliveries}
    return client.create_queue(
        QueueName=name, Attributes={"RedrivePolicy": json.dumps(redrive)}
    )["QueueUrl"]
