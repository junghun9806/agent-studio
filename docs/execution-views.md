# Execution views — implementation plan

[한국어](execution-views_Ko.md)

1. Capture ordered, versioned, sanitized events and organization snapshots for simulations and OpenClaw jobs. Preserve old records. Retain references to existing authorized content without copying raw prompts. Use the same read-only history for the web, API and MCP.
2. Project the organization at a selected event. Deduplicate shared agents, account for ungrouped members, retain directed handoffs and show boundary edges during drill-down. Test nested groups, membership changes and ambiguous evidence.
3. Build a linked flow diagram, collapsible timeline, evidence explorer and metric heatmap with one replay cursor. Support live updates, zoom-dependent detail, navigation by keyboard and localized controls. Keep playback separate from real execution.
4. Independently review privacy, history and aggregation. Run isolated backend, browser and synthetic scale checks. Record actual coverage and limits.
