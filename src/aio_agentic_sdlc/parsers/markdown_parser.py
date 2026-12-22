import hashlib
import os
from pathlib import Path

import yaml

from aio_agentic_sdlc.dag_models import EdgeType, NodeType
from aio_agentic_sdlc.source_locations import SourceLocation
from aio_agentic_sdlc.source_markers import (
    canonical_node_marker,
    frontmatter_leading_comments,
)

from .base import BaseFileParser


# aio-sdlc-mapping-approval: {"candidate_reality_id":"a4114ac7-09b1-5a58-ae83-45acdaff1884","identity_approval":{"approved_at":"2026-11-08T19:08:23+00:00","approved_by":"Felix","candidate_reality_id":"a4114ac7-09b1-5a58-ae83-45acdaff1884","evidence_digest":"26b71cb95a38245614b5184811d5ef6b0a0e5f19d39198298d338c98a8c5ebd8","intent_id":"a937dc0f-c261-461a-975f-03950289be88","rationale":"Felix approved the 2026-11-08 mapping and triage packet on its decision card: MarkdownAgentParser is the implementation identity of 'Markdown Parser'. Evidence digest unchanged since the packet. Identity only; it does not approve intent or prove acceptance.","schema_version":1,"source_path":"src/aio_agentic_sdlc/parsers/markdown_parser.py","source_sha256":"57b1e6742d70dc10cdc9443f2ed0d3d1c00fe23dfbdad3e5f56b3868eda7f9ed","symbol_kind":"class","symbol_name":"MarkdownAgentParser"},"intent_id":"a937dc0f-c261-461a-975f-03950289be88","maintenance_approval":{"approved_at":"2026-12-22T05:46:27+00:00","approved_by":"Felix","evidence_digest":"dca4afbcae5911f22c99d0a0e83fbf1ab086cb10fef2c3bd1ed152187ba80b4f","rationale":"The class still parses the same files and now also reports where a whole-file mapping goes. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"df258d8f56c700996b11e9c7509bc9563569b7e8b79d4739a0a988457790aa42"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/parsers/markdown_parser.py","source_sha256":"a1e84d5e042b72dae8cce34f1c44576dcfdfeb8984764edd4c0bc33ae68f38ab","symbol_kind":"class","symbol_name":"MarkdownAgentParser","symbol_sha256":"19f532a257038568b9a6c8fd9f8f51d04f54a0f2d21a96871d03d9e58f7ca499"}
# aio-sdlc-node: a937dc0f-c261-461a-975f-03950289be88
class MarkdownAgentParser(BaseFileParser):
    def parse(self, generator, file_path: str):
        rel_path = os.path.relpath(file_path, generator.root_dir)
        normalized_rel = rel_path.replace(os.sep, "/")
        if not normalized_rel.startswith(".agents/agents/"):
            return

        try:
            raw_content = Path(file_path).read_bytes()
            content = raw_content.decode("utf-8")
        except UnicodeDecodeError:
            return

        if not content.startswith("---"):
            return

        parts = content.split("---", 2)
        if len(parts) >= 3:
            frontmatter = parts[1]
            try:
                data = yaml.safe_load(frontmatter)
                if data and isinstance(data, dict):
                    name = data.get("name")
                    obj_type = data.get("type")
                    tools = data.get("tools")
                    desc = data.get("description", f"Agent {name}")

                    is_agent = False
                    if obj_type == "agent":
                        is_agent = True
                    elif obj_type is None and (name or tools is not None):
                        is_agent = True

                    if name and is_agent:
                        agent_id = name

                        # Extract Node ID from metadata (if present)
                        if "metadata" in data and isinstance(data["metadata"], dict):
                            node_id = data["metadata"].get("node_id")
                            if node_id:
                                agent_id = node_id

                        # An approved mapping claims the whole file with a
                        # comment above the first frontmatter key.
                        marker_line = 2
                        marked = False
                        for row, comment in frontmatter_leading_comments(content):
                            marker = canonical_node_marker(comment)
                            if marker is not None:
                                agent_id = marker
                                marker_line = row + 1
                                marked = True
                                break

                        generator._add_node(
                            id=agent_id,
                            node_type=NodeType.AGENT,
                            name=name,
                            description=desc,
                            explicit_identity=marked,
                            source_location=SourceLocation(
                                path=normalized_rel,
                                symbol_kind="agent",
                                symbol_name=name,
                                definition_line=1,
                                marker_line=marker_line,
                                source_sha256=hashlib.sha256(raw_content).hexdigest(),
                            ),
                        )
                        generator._add_edge("system_root", agent_id, EdgeType.CONTAINS)
            except yaml.YAMLError:
                pass
