# 1. LangGraph for the scan workflow

Status: accepted, 28 December 2026

## Problem

A scan must stop until a person approves or rejects a fix. That can take hours, and
the process may restart meanwhile. Steps before the pause cost money and must not run again.

## Options

- **LangGraph:** saves state after every step and can pause for a person.
- **Plain Python with our own state table:** fewer dependencies, but we must write and
  test the pause, resume and crash recovery ourselves.

## Decision

LangGraph, used only for the scan workflow. The bot, judges and API stay plain Python.

## Consequences

- A stopped scan continues from the last finished step.
- LangGraph owns its checkpoint tables, separate from our migrations.
- Upgrades need care, because old saved scans must stay readable.
