from __future__ import annotations

from opentelemetry.sdk.logs.export import ConsoleLogRecordExporter
from opentelemetry.sdk.metrics.export import (
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.trace.export import ConsoleSpanExporter

from hiresense.shared.observability import (
    build_log_exporter,
    build_metric_reader,
    build_span_exporter,
)


def test_console_fallback_when_endpoint_empty():
    assert isinstance(build_span_exporter(""), ConsoleSpanExporter)
    assert isinstance(build_log_exporter(""), ConsoleLogRecordExporter)
    reader = build_metric_reader("")
    assert isinstance(reader, PeriodicExportingMetricReader)


def test_otlp_exporters_when_endpoint_set():
    from opentelemetry.exporter.otlp.proto.grpc.log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

    endpoint = "http://localhost:4317"
    assert isinstance(build_span_exporter(endpoint), OTLPSpanExporter)
    assert isinstance(build_log_exporter(endpoint), OTLPLogExporter)
    reader = build_metric_reader(endpoint)
    assert isinstance(reader, PeriodicExportingMetricReader)
