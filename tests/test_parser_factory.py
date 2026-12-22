"""The Parser Factory picks a parser by file extension."""

import pytest

from aio_agentic_sdlc.parsers.factory import ParserFactory
from aio_agentic_sdlc.parsers.markdown_parser import MarkdownAgentParser
from aio_agentic_sdlc.parsers.python_parser import TreeSitterParser
from aio_agentic_sdlc.parsers.typescript_parser import TypeScriptParser


@pytest.mark.parametrize(
    ("extension", "parser"),
    [
        (".py", TreeSitterParser),
        (".md", MarkdownAgentParser),
        (".ts", TypeScriptParser),
        (".tsx", TypeScriptParser),
    ],
)
def test_each_supported_extension_has_its_parser(extension, parser):
    assert isinstance(ParserFactory().get_parser(extension), parser)


def test_an_unsupported_extension_has_no_parser():
    assert ParserFactory().get_parser(".rs") is None
