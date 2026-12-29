from .base import BaseFileParser
from .markdown_parser import MarkdownAgentParser
from .python_parser import PYTHON_LANGUAGE, TreeSitterParser
from .typescript_parser import TypeScriptParser
from .visitors import TreeSitterVisitor


# aio-sdlc-mapping-approval: {"candidate_reality_id":"a7278b66-0ac6-5e6b-91d7-0604d42cc40f","identity_approval":{"approved_at":"2026-08-13T19:29:14.286017-04:00","approved_by":"Felix","candidate_reality_id":"a7278b66-0ac6-5e6b-91d7-0604d42cc40f","evidence_digest":"1c322789fdfb8510307391326e0f9c8b16eb36833922846aaaf460b2c857b854","intent_id":"d0307d83-371e-4bb6-925d-84a4b70beb6b","rationale":"Approved the ParserFactory source identity; extension-based parser selection responsibility and public API match.","schema_version":1,"source_path":"src/aio_agentic_sdlc/parsers/factory.py","source_sha256":"532714443f9a88c178c6e666de53447ca1c017f0525941802b4bdbe2ef088b03","symbol_kind":"class","symbol_name":"ParserFactory"},"intent_id":"d0307d83-371e-4bb6-925d-84a4b70beb6b","maintenance_approval":{"approved_at":"2026-12-29T06:03:24.975442+00:00","approved_by":"Felix","evidence_digest":"4767fc7ddf0aa84328d123b7b4d9c3b4301d5dd17842742834515c0120dd912f","rationale":"The same factory now also hands JavaScript files to the TypeScript parser. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"855f3a8254fa72b0c5804f2e53b5cf5e638f590c35036fcd606ebe860f06b4d7"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/parsers/factory.py","source_sha256":"1992faf1236693ceb125eb6bd8b6f26b79818e502ccf340ce5ffe7c818e7c999","symbol_kind":"class","symbol_name":"ParserFactory","symbol_sha256":"6b44d4b55b3a56ccbdc7a14a3f6b0d2f22ccffe6d0ef438f4b98b7b605a05cca"}
# aio-sdlc-node: d0307d83-371e-4bb6-925d-84a4b70beb6b
class ParserFactory:
    def __init__(self):
        self.parsers = {
            ".py": TreeSitterParser(PYTHON_LANGUAGE, TreeSitterVisitor),
            ".md": MarkdownAgentParser(),
        }
        typescript = TypeScriptParser()
        self.parsers.update(dict.fromkeys(typescript.parsers, typescript))

    def get_parser(self, ext: str) -> BaseFileParser | None:
        return self.parsers.get(ext)
