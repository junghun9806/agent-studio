# B · Which failure needs attention?

## Two challenges

**C1.** A reviewer forwards an empty evidence section. The editor receives the message and every edge looks healthy. Forking a delegation here wastes time and may implicate the manager. Check what crossed the edge before asking who chose the route.

**E2.** A revised brief retains every field but silently changes the measurement unit from pixels to inches. Requiring exact sample values would also reject legitimate changes in screen width. Consumers need to distinguish fixed units from variable measurements.

## P-B · Trace a broken promise

Combine E2’s consumer expectations, B1’s pinned facts and C1’s backward trace.

In a synthetic Research Handoffs rehearsal, the chart consumer pins a sample ID and requires width in pixels. When the chart fails that expectation, the operator clicks the width to open a strip of paired sender outputs and recipient inputs. Scrubbing backward reveals the last confirmed pixel value. The operator selects the first broken transition and records whether delivery failed or content changed.

**Pilot** — Replay one two-hop route with a missing message, an empty field, a changed unit and a valid new width. Use fixed records and manual diagnosis.

**Prerequisite** — Pair each recorded input and output by run, hop and sample ID. Record delivery status separately.

**Guardrail** — Missing telemetry leaves the cause unknown. The rehearsal cannot reroute work or approve a release.

**Metric** — At least eight of ten operators correctly classify all four cases within two minutes.
