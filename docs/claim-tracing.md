# Trace a claim to its sources

[한국어](claim-tracing_Ko.md) · [Execution views](execution-views.md)

Leave **Trace claims** unchecked for normal work. Turn it on before a run when someone will need to review the basis of a conclusion. It saves reported statements and references in the local Studio database. Anyone with access to this Studio service can read them. Keep confidential material out of text and locations. Agent instructions and parent evidence can consume extra tokens.

## Try a review without a model

1. Check **Trace claims** in the simulation dialog and run a sample path. Choose **Execution views → Claims → Add entry**.
2. Add the following example entries in order. In each new entry, select the relevant earlier statements and how they relate to the new one. Supply an event number if you want to jump to a recorded step.

| Type | Statement | Location or relation |
|---|---|---|
| Source | Five orders, two units each | orders.csv v1, batch 7 |
| Calculation | 5 × 2 = 10 units | The source was used to derive this |
| Inference | The warehouse can fill the batch if all ten units are available | The calculation supports this |
| Source | Two of the ten units are reserved | inventory.csv v3, batch 7 |
| Claim | The batch can ship today | The inference supports this. The inventory entry contradicts it |

3. Select the claim. Follow **Evidence and objections** back through the calculation to the original reference. Select a source to inspect **Downstream impact**. Use Refresh for newly submitted entries. The graph spans the run. Jumping to a linked event moves the replay cursor. Switch to Timeline to see its context.

A source records what someone reported. Studio does not open the file or verify the arithmetic. A missing supporting path is flagged. Review the assumptions and objections before relying on a conclusion. Entries are append-only. Record corrections as new statements referencing earlier ones.

## OpenClaw

In ordinary sequential and parallel jobs, Studio requests an optional structured evidence list alongside the answer. The next agent can cite up to 32 direct-parent records using their IDs and short excerpts. The viewer distinguishes agent submissions from manual entries. Click an underlined claim in a finished job to open its graph. The statement must match a unique, non-overlapping passage in its author's output. The Claims tab also lists entries without a unique text match.

Models may omit records. Invalid batches are discarded. Delegation, automatic team workflows and review loops use manual entries only. Simulations support manual entries and never call a model. Each run has a separate graph. Existing files and old runs are not automatically annotated.

## API and MCP

Set `trace_claims` to true on the normal run request or in `simulate_path`, `openclaw_run` or `openclaw_workflow`. Use GET and POST on `/api/claims/{simulation|job}/{id}`. MCP provides `get_claims` and `add_claim` with kind and run id. For the write tool, put one entry in the claim argument. These two example POST bodies must be submitted in order.

```json
{"id":"orders","kind":"source","text":"Five orders of two units","locator":"orders.csv v1","refs":[]}
```

```json
{"id":"total","kind":"calculation","text":"5 × 2 = 10 units","refs":[{"id":"orders","relation":"derived"}]}
```

Kinds are `source`, `calculation`, `inference` and `claim`. Each earlier entry can be referenced once with `derived`, `supports` or `contradicts`. Optional `seq` refers to a recorded event in this run. Limits are 200 entries per run, 16 references per entry and 16 entries per agent turn. The structural execution endpoint excludes claim text.

## Compare views

In **Execution views → Claims**, choose an entry and switch views to keep following it.

- **Evidence flow** draws arrows from cited records to the statements that cite them. Select a card to highlight its paths, drag the background to pan or use the zoom controls. **Downstream** counts distinct later entries reached through references, including objections. These are candidates for review if a source changes. The viewer does not monitor the underlying files.
- **Document** displays recorded OpenClaw outputs beside the evidence. **Paste text** also works with simulations. The pasted text stays in the browser until cleared or the execution viewer closes. Only unique, non-overlapping verbatim matches are highlighted. An exact text match alone does not verify the claim.
- **Hierarchy** groups agent reports by recorded team and author. Shared agents appear once with their group paths. Manual entries use their location labels. Expand a branch and select an entry to inspect its evidence, objections and downstream references.

These views show the whole run. The event link moves the replay cursor without filtering the claims.
