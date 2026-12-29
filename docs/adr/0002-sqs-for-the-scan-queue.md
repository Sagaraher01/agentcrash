# 2. Amazon SQS for the scan queue

Status: accepted, 28 December 2026

## Problem

A scan takes minutes, so the API cannot run it inside a request. Work must survive a
worker crash, and a scan that keeps failing must not block the others.

## Options

- **SQS:** pay per use, redelivers unfinished work, has a dead-letter queue.
- **Redis:** fast and also useful as a cache, but on AWS it is a server that costs money
  while idle, and we do not need a cache now.

## Decision

SQS. Locally, Moto stands in for it.

## Consequences

- SQS can deliver a message twice. A database lock allows one worker per scan, and the
  saved workflow state shows what is left to do.
- The worker extends a message while it works. After a crash, another worker gets the
  scan within about three minutes.
- After three failed tries the message moves to the dead-letter queue.
- The local queue is kept in memory, so restarting it loses waiting messages.
