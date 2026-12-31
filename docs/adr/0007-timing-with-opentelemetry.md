# 7. Timing with OpenTelemetry, stored in our database

Status: accepted, 29 December 2026

## Problem

A scan takes minutes and calls models many times. The page showed that a step was running, but not
which part was slow, and logs do not show which call belonged to which test.

## Options

- **Log lines with durations.** Easy, but nobody sees what ran inside what or at the same time.
- **Our own timing table and code.** Little code, but a format that no other tool understands.
- **OpenTelemetry with Jaeger, X-Ray or Langfuse.** Good search across scans, but one more service to
  run, pay for and protect, for a question that is always about one scan.
- **OpenTelemetry with our own exporter to PostgreSQL.** Standard spans in the code, and the scan page
  shows them to the person who may see the scan.

## Decision

OpenTelemetry in the worker, with a small exporter that writes to a `spans` table. Model calls use the
attribute names that OpenTelemetry defines for generative AI. The scan ID travels as baggage, so
every span inside a scan carries it, in other threads as well.

Spans hold names, models, times and token counts. They never hold messages, prompts or replies.

## Consequences

- Moving to X-Ray or Langfuse means another exporter, not new code in every step.
- Spans are sent in groups in the background. If the database refuses them, the scan goes on and
  only timing is lost. A worker that is killed loses the spans that were not written yet.
- There is no search over many scans, and no automatic deletion of old spans.
- Only the worker is traced. API requests are not, because no question needed it yet.
