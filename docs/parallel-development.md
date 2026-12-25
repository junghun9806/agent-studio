# Parallel development plan

[한국어](parallel-development_Ko.md)

Use one integration worktree based on 79aaeee. Keep the live deployment and its saved jobs separate. Assign independent files to one writer at a time. Up to 40 workers can participate as demand changes. A coordinator owns shared interfaces and integration. Release idle workers and bring in independent reviewers once changes are testable.

1. Map ownership and test discovery. Implement 0.7 escalation, 0.8 targeted repairs and 0.9 reporting in that dependency order for shared controller edits. Develop the dependency report, board helper, canvas geometry and regression checks in parallel.
2. Use the resulting boundaries for canvas, membership and handoff work. Review permission changes and destructive operations separately.
3. Build skill routing and dynamic membership around explicit owner permissions, recorded decisions and simulated execution first. Leave external changes disabled until verified.
4. At each handoff record changed paths, tests and unresolved risks. Verify each candidate independently, rerun isolated tests and check privacy before publication. Keep pending items open until their acceptance criteria are met.
