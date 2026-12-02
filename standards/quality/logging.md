# Structured logging

Use this contract for application events in Flutter, services and jobs in both development modes. Configure the component's logger at its entry point. Services and jobs emit one UTF-8 JSON object per line to stdout. A CLI that returns machine-readable results on stdout uses stderr for logs. Flutter can send the same fields to its platform diagnostic console. Local development must work with the console alone.

## Record format

These are Discoveri's field names. A future collector can map them to the OpenTelemetry log data model. Keep each event name, attribute type and unit stable so saved queries continue to work. [OpenTelemetry Logs Data Model](https://opentelemetry.io/docs/specs/otel/logs/data-model/)

| Field | Presence | Meaning |
|---|---|---|
| `timestamp` | Always | Event time as a UTC RFC 3339 string ending in `Z`. |
| `severity` | Always | Uppercase level from the table below. Maps to SeverityText. |
| `event_name` | Always | Stable, dot-separated event name such as `search.request.completed`. Maps to EventName. |
| `message` | Always | Short human-readable description. Maps to Body. |
| `resource` | Always | Object with strings `service.name` and `deployment.environment.name`. Include `service.version` when the build version is available. |
| `attributes` | As needed | Event-specific object. Use numbers for counts and durations, explicit units such as `duration_ms`, and bounded values for outcomes and error categories. |
| `trace_id`, `span_id` | When available | Copy valid IDs from active trace context as lowercase hex strings. Include a span ID only with its trace ID. |

Example from a search service running locally after its dependency timed out. The same event can be queried by name, outcome or error category without parsing its message. [OpenTelemetry trace context in JSON logs](https://opentelemetry.io/docs/specs/otel/compatibility/logging_trace_context/)

```json
{"timestamp":"2026-12-01T18:42:10.215Z","severity":"ERROR","event_name":"search.request.completed","message":"Search timed out","resource":{"service.name":"search-api","deployment.environment.name":"development"},"attributes":{"outcome":"failure","error.type":"timeout","duration_ms":1200}}
```

## Events and severity

| Level | Use when |
|---|---|
| `DEBUG` | A developer needs a temporary diagnostic, such as which retrieval stage ran. |
| `INFO` | A meaningful expected transition occurred, such as an index build completing. |
| `WARN` | The operation recovered or continues with reduced functionality, such as serving a fallback. |
| `ERROR` | The operation failed. Record the failure once at the boundary that knows its final outcome. |
| `FATAL` | The process must exit because it cannot start or continue safely. |

Default to `INFO`. Allow the component's configuration to enable `DEBUG` locally. For an index build, record a start and one terminal event with elapsed time and document count. On a high-volume path, use metrics for routine totals and latency, and sample successful diagnostic events if needed. Keep terminal failures visible. Empty search results and cancellation of superseded keystrokes are expected outcomes.

## Privacy and future export

- Select fields explicitly. Exclude raw search text, request and response bodies, credentials, cookies, connection strings, signing material and personal identifiers. Exceptions and stack traces can contain the same data. Record a safe error category and sanitize any diagnostic detail before emission. Use a JSON encoder so embedded line breaks cannot forge additional records. Apply these rules at every level, including local debug output. [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)
- Keep the application independent of the destination. When export is introduced, route structured records through a collector and map fields there. Keep delivery off the request path and bound any buffering so a sink outage cannot stall search or exhaust memory.
- For Prometheus-style monitoring, expose counters for requests and failures and a histogram for duration in seconds. Choose a small, bounded set of metric labels such as operation and outcome. Keep trace IDs, MBIDs and free text out of metric labels. Alert on error rates or latency over a window and use logs to investigate individual events. [Prometheus instrumentation practices](https://prometheus.io/docs/practices/instrumentation/)

## Verify a logging change

Exercise the changed boundary locally with a normal outcome and a representative failure. Inspect the emitted records for parseability, required fields, severity and a single terminal failure event. Supply a recognizable dummy query or secret to the failure path and check that it is absent from the entire output.
