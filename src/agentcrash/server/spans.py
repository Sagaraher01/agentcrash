"""Save the spans of a scan in PostgreSQL and read them back for the page."""

import logging
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from opentelemetry import baggage, context
from opentelemetry.sdk.trace import ReadableSpan, Span, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import StatusCode
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from agentcrash import tracing
from agentcrash.server.access import find_scan
from agentcrash.server.db import get_session, new_session
from agentcrash.server.models import SpanRow, User
from agentcrash.server.security import current_user

SCAN_ID = "agentcrash.scan_id"
MOST_SPANS = 3000
log = logging.getLogger("agentcrash.spans")
router = APIRouter(tags=["scans"])


class ScanSpans(BatchSpanProcessor):
    """Writes the scan ID on every span. Baggage carries it from the outermost span inwards."""

    def on_start(self, span: Span, parent_context: context.Context | None = None) -> None:
        if scan_id := baggage.get_baggage(SCAN_ID, parent_context):
            span.set_attribute(SCAN_ID, str(scan_id))
        super().on_start(span, parent_context)


class DatabaseExporter(SpanExporter):
    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        rows = [_row(span) for span in spans if SCAN_ID in (span.attributes or {})]
        if not rows:
            return SpanExportResult.SUCCESS
        try:
            with new_session() as session:
                session.execute(insert(SpanRow).values(rows).on_conflict_do_nothing())
                session.commit()
        except Exception:  # Missing timing must never stop a scan.
            log.exception("could not save %s spans", len(rows))
            return SpanExportResult.FAILURE
        return SpanExportResult.SUCCESS


def _row(span: ReadableSpan) -> dict:
    attributes = dict(span.attributes or {})
    return {
        "span_id": f"{span.context.span_id:016x}", "trace_id": f"{span.context.trace_id:032x}",
        "parent_id": f"{span.parent.span_id:016x}" if span.parent else None,
        "scan_id": uuid.UUID(attributes.pop(SCAN_ID)), "name": span.name[:120],
        "started_at": datetime.fromtimestamp(span.start_time / 1e9, UTC),
        "duration_ms": (span.end_time - span.start_time) // 1_000_000,
        "failed": span.status.status_code == StatusCode.ERROR, "attributes": attributes,
    }


def start_tracing() -> TracerProvider:
    provider = TracerProvider()
    provider.add_span_processor(ScanSpans(DatabaseExporter(), schedule_delay_millis=2000))
    tracing.use(provider)
    return provider


@contextmanager
def scan_span(scan_id: uuid.UUID, action: str) -> Iterator[None]:
    token = context.attach(baggage.set_baggage(SCAN_ID, str(scan_id)))
    try:
        with tracing.span(f"scan {action}"):
            yield
    finally:
        context.detach(token)


class SpanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    span_id: str
    trace_id: str
    parent_id: str | None
    name: str
    started_at: datetime
    duration_ms: int
    failed: bool
    attributes: dict


@router.get("/scans/{scan_id}/trace")
def read_trace(
    scan_id: uuid.UUID, user: Annotated[User, Depends(current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[SpanOut]:
    find_scan(session, scan_id, user)
    rows = session.scalars(select(SpanRow).where(SpanRow.scan_id == scan_id)
                           .order_by(SpanRow.started_at).limit(MOST_SPANS))
    return [SpanOut.model_validate(row) for row in rows]
