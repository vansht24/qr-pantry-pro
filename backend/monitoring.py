"""Keep telemetry independent of request bodies, URLs and exception messages."""

import os
from typing import Any, cast

import sentry_sdk
from prometheus_client import Counter, Histogram
from sentry_sdk.types import Event

labels = ("method", "route", "status")
requests = Counter("http_requests_total", "HTTP response count", labels)
duration = Histogram("http_request_duration_seconds", "Time to response headers", labels)


def safe_event(event: Event, hint: dict[str, Any]) -> Event:
    data = dict(event)
    return cast(
        Event,
        {
            k: data[k]
            for k in ("event_id", "timestamp", "platform", "level", "environment", "message")
            if k in data
        },
    )


def configure() -> None:
    if os.getenv("SENTRY_DSN") and os.getenv("APP_ENV") != "test":
        sentry_sdk.init(
            dsn=os.environ["SENTRY_DSN"],
            environment=os.getenv("APP_ENV", "development"),
            default_integrations=False,
            auto_enabling_integrations=False,
            before_send=safe_event,
        )


def report_failure(exc: Exception) -> None:
    if os.getenv("SENTRY_DSN") and os.getenv("APP_ENV") != "test":
        sentry_sdk.capture_message(type(exc).__name__, level="error")
