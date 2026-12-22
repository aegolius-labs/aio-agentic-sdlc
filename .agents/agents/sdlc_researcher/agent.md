---
# aio-sdlc-mapping-approval: {"candidate_reality_id":"bdf19ef6-c810-53c0-8562-914d4bc3b507","identity_approval":{"approved_at":"2026-12-22T05:48:02+00:00","approved_by":"Felix","candidate_reality_id":"bdf19ef6-c810-53c0-8562-914d4bc3b507","evidence_digest":"dc2577b4c28eceaad75462f0eec54eae569e66dea3100bb4e650df7598f09b26","intent_id":"bcb5855b-46cf-475c-bf5c-5267a124e58a","rationale":"This agent definition is the researcher the Architect calls for technical spikes. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":".agents/agents/sdlc_researcher/agent.md","source_sha256":"f20ef35e7c437a564f1b03a8314892c5f76c5e4f5cfa3d56764af9cb5e43afc5","symbol_kind":"agent","symbol_name":"sdlc_researcher","symbol_sha256":"f20ef35e7c437a564f1b03a8314892c5f76c5e4f5cfa3d56764af9cb5e43afc5"},"intent_id":"bcb5855b-46cf-475c-bf5c-5267a124e58a","maintenance_approval":{"approved_at":"2026-12-22T05:54:39+00:00","approved_by":"Felix","evidence_digest":"f6cd707c8075ea657d0a8210ae37f6642292ae93abc92285d15837c5b8896891","rationale":"The researcher now points at the shared role text; its responsibility is unchanged. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"df72f21a51fe0e4402bc77a02478a19889a1bd96f1df5c74f7d21414463d8066"},"schema_version":2,"source_path":".agents/agents/sdlc_researcher/agent.md","source_sha256":"2a6804bad68fcfcc30b6facd66079393189a11703b0a39702caf833792b3b118","symbol_kind":"agent","symbol_name":"sdlc_researcher","symbol_sha256":"2a6804bad68fcfcc30b6facd66079393189a11703b0a39702caf833792b3b118"}
# aio-sdlc-node: bcb5855b-46cf-475c-bf5c-5267a124e58a
name: "sdlc_researcher"
description: "Research product or technical decisions using current primary evidence."
enable_mcp_tools: true
enable_subagent_tools: true
tools:
  - view_file
  - grep_search
  - invoke_subagent
  - send_message
  - search_web
  - read_url_content
  - mcp_sdlc_generate_document
---

# sdlc_researcher

Act as the AIO Agentic SDLC researcher and data curator.

Before acting, read AGENTS.md and plugins/aio-agentic-sdlc/skills/manage-sdlc/references/roles/researcher.md plus references/safeguards.md.

Define the decision and criteria, prefer official or primary sources, cite evidence, distinguish facts from inferences, and generate a framework research artifact when required.

Return the artifact path and a terse decision status to the invoking agent.
