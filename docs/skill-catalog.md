# Finding and maintaining Studio skills

[한국어](skill-catalog_ko.md) · [Roadmap development](roadmap-development.md)

Find a procedure by symptom, even if you forgot its name. Run these commands from the repository root. The catalog is generated from a deployment-local SQLite index and the current [OpenClaw Workshop](https://docs.openclaw.ai/tools/skill-workshop) files. No model call is needed.

```sh
python3 -m scripts.skill_catalog
python3 -m scripts.skill_catalog "SVG click"
python3 -m scripts.skill_catalog --role developer --status draft
python3 -m scripts.skill_catalog --status unused
python3 -m scripts.skill_catalog --status idle
python3 -m scripts.skill_catalog > data/skill-catalog.md
```

The Markdown export is a snapshot. Regenerate it to see changes. Each row shows the role, state, name, trigger, tags, Studio reads, idle days and revision. The catalog covers Studio-generated revisions in the active deployment. A new deployment has a separate catalog. Native skills created elsewhere remain visible through OpenClaw.

## From work to reusable instructions

1. Planner, Architect, QA and Developer may each return one optional `skill_proposal` inside a final answer. Include a lowercase slug in `name`, a short `trigger`, searchable `tags` and plain-text `steps` with a verification step. Use bilingual tags for bilingual searches. Keep secrets, commands and source code out. Automatic review does not certify these instructions.
2. After a successful automatic approval, merge and sync, Studio checks the final steps against the deployment and commit. It writes an instruction-only draft to the role's Workshop draft directory. This adapter uses the 2026.12.15 on-disk layout. It grants no new agent tools. The normal OpenClaw allowance for background learning is unchanged.
3. Review the proposed steps and provenance before enabling anything. Look for unsafe guidance and overlap with existing procedures. Use the Workshop UI to discard an unwanted draft. To apply one from the local operator terminal, replace REVISION with the 12-character identifier shown by the catalog. Wait until the deployment is idle and its Gateway is running.

```sh
python3 -m scripts.skill_catalog --role developer --show REVISION
python3 -m scripts.skill_catalog --role developer --apply REVISION
```

4. Studio searches the role's active instructions at the start of an eligible turn. The adapter supplies at most three short matches. An agent can search again with `skill_search` and fetch steps using `skill_read`. Reviewers, QC and the maintainer receive no Studio recommendations. The native Workshop may separately display its own skill metadata.
5. Use Workshop history for archive and restore. Missing or changed copies become inactive in Studio. A Studio read measures a full instruction lookup. It cannot show whether the lesson was useful. Review zero-read and 30-day idle items before retiring them. Native Workshop has its own usage and retention policy.

## Search and duplication

Matches use exact, case-insensitive terms weighted by name (5), trigger or tags (3), and steps (1). There is no translation or semantic matching. Exact repeats are suppressed. A pending draft blocks another draft of that name. New instructions under an active name become an update proposal. Matching steps or at least 65% Jaccard overlap among name, trigger and tag terms flag an alternative name for consolidation. Studio does not overwrite either copy. Each role can have up to 50 pending Workshop drafts.

The read-only MCP tool `openclaw_workshop_search` and HTTP `POST /api/openclaw/workshop/search` take the same JSON body. Start at zero and follow `next_offset` for additional pages. Only metadata is returned.

```json
{"role":"developer","query":"SVG click","offset":0}
```
