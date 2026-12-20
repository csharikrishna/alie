# v0.12.1 adversarial six-pillar audit

Base: supplied ALIE_v0.12_Research_Knowledge_Engine.zip. Changes are targeted to the existing ALIE integration code; no new external package or inference engine was added. Original bundled core and sqlite-vec source archives are unchanged. Scope: selected cross-pillar boundaries, not exhaustive line-by-line or penetration-test certification.

## Reproduced defects and fixes

1. Cross-role DB initialization silently created unrelated tables. `db_scope.py` now validates file type/links, allowed tables and required storage-domain objects before initialization or access. Ledger checks precede journal-mode changes; legacy separate stores remain supported. Mixed or incomplete stores fail closed.
2. A stale knowledge object could read after its workspace identity was changed. Revalidate identity on connection.
3. An agent could record `DONE` after output ended for length, unlocking a dependent agent. Require normal stop and a completed assistant turn; continuation remains possible.
4. Tool identities present only in compacted raw history were forgotten. Verify archived payload hash against its event and reject duplicate historical call IDs.
5. Search and symbol lookup verified extracted content, but not the original raw bytes. Check original bytes before returning evidence; use a per-query set to avoid repeated raw hashing for the same source in search.
6. A tool result write could fail outside the bridge's uncertainty handler. Include the commit within the guarded operation and preserve the first exception. If the uncertainty write fails, the existing in-flight intent still prevents blind retry.
7. HTTP Content-Encoding ambiguity could bypass the research response check when the first header was identity. Reject repeated encoding headers.
8. An invalid ledger control row, wrong active plan, or foreign schema could produce a misleading health result or an unhandled exception. Validate control identity and route storage-domain faults into the independent fail-closed latch and containment.

## Verification evidence

`v0121-original-faults.txt`: 15 reproducible failing witnesses on the unmodified v0.12 tree (excluding the new workflow test). `v0121-regression.txt`: sequential runner first six modules completed successfully; its overall run was interrupted by the tool execution limit. Remaining original modules were run in two isolated batches; all passed. The new fault/wiring module was run separately. The native sqlite-vec extension was supplied to the knowledge tests from the previous reviewed compilation. Windows-only containment test skipped. No claim of a successful uninterrupted sequential installer run.

`v0121-native-prefix-cache.json`: current code re-tested with the already compiled pinned native Linux CPU server and both tiny random-weight fixtures. Actual token-count parity, idle checks, and cache observations; no full model quality or CUDA claim.

`tests/test_six_pillars.py`: targeted defect witnesses and two end-to-end managed HTTP workflows. The search provider uses actual loopback HTTP; the public webpage acquisition and model outputs are fixtures. Tests verify approval, evidence persistence, citations, model switch, dependency handoff and journal/lease outcomes. No live SearXNG, MCP, FastEmbed, Trafilatura or ZCode execution was performed.

Remaining physical and optional adapter qualification is enumerated in `docs/SIX_PILLARS.md`. There is no evidence that the 35B fits the workstation or that this system is best-in-class. Do not remove these gates or overstate simulated workflow results.
