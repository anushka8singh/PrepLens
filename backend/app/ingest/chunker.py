"""Split code files into chunks: one per function, method or class.

Both parsers only answer "which lines belong to which symbol?" as a list of
spans. The rest is shared: every line gets one owner, and lines next to each
other with the same owner become a chunk. So chunks never overlap, and a chunk
is always an exact copy of its lines.
"""

import ast
import re
import warnings
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import groupby
from pathlib import PurePosixPath
from typing import NamedTuple

import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from app.core.config import get_settings
from app.ingest.repo import RepoError, RepoFile

MAX_CHUNK_LINES = 150
MAX_SYMBOL_CHARS = 200

_JAVASCRIPT = Language(tree_sitter_javascript.language())
_TYPESCRIPT = Language(tree_sitter_typescript.language_typescript())
_TSX = Language(tree_sitter_typescript.language_tsx())
_LANGUAGES = {
    ".js": _JAVASCRIPT, ".jsx": _JAVASCRIPT, ".mjs": _JAVASCRIPT, ".cjs": _JAVASCRIPT,
    ".ts": _TYPESCRIPT, ".mts": _TYPESCRIPT, ".cts": _TYPESCRIPT,
    ".tsx": _TSX,
}  # fmt: skip

# Python warns about odd code, such as "\d" in a string. That is not our code,
# and the warning would only fill the logs.
_FILE_NAME = "<repo file>"
warnings.filterwarnings("ignore", module=re.escape(_FILE_NAME))


@dataclass(frozen=True)
class Chunk:
    file_path: str
    # Both lines are included and count from 1, as on GitHub.
    start_line: int
    end_line: int
    # "UserService.login", or None for code outside functions and classes.
    symbol: str | None
    code: str


@dataclass(frozen=True)
class ChunkedCode:
    chunks: list[Chunk]
    # Files that could not be parsed.
    skipped: list[str]


class Span(NamedTuple):
    symbol: str
    start: int
    end: int


class _ParseError(Exception):
    pass


def chunk_files(files: Sequence[RepoFile]) -> ChunkedCode:
    max_chunks = get_settings().repo_max_chunks
    chunks: list[Chunk] = []
    skipped: list[str] = []
    for file in files:
        try:
            chunks += _chunk_file(file)
        except _ParseError:
            skipped.append(file.path)
        if len(chunks) > max_chunks:
            raise RepoError(
                "REPO_TOO_LARGE",
                f"This repo has too much code: more than {max_chunks} "
                "functions, classes and other parts.",
            )
    if not chunks:
        raise RepoError("REPO_NO_CODE", "No code in this repo could be read.")
    return ChunkedCode(chunks, skipped)


def _chunk_file(file: RepoFile) -> Iterator[Chunk]:
    # Not splitlines(): it also splits at characters that are not line ends here.
    lines = file.text.split("\n")
    suffix = PurePosixPath(file.path.lower()).suffix
    if suffix == ".py":
        spans = _python_spans(file.text, lines)
    else:
        spans = _script_spans(file.text, _LANGUAGES[suffix])

    # Inner spans come later, so a method takes its lines from the class.
    owners: list[Span | None] = [None] * len(lines)
    for span in spans:
        owners[span.start - 1 : span.end] = [span] * (span.end - span.start + 1)

    for owner, group in groupby(range(len(lines)), key=owners.__getitem__):
        numbers = list(group)
        for start, end in _split(lines, numbers[0], numbers[-1] + 1):
            code = "\n".join(lines[start:end])
            # Only closing brackets, such as the last "}" of a class.
            if re.search(r"\w", code):
                symbol = owner.symbol[:MAX_SYMBOL_CHARS] if owner else None
                yield Chunk(file.path, start + 1, end, symbol, code)


def _split(lines: list[str], start: int, end: int) -> Iterator[tuple[int, int]]:
    """Cut lines[start:end] into short parts, without blank lines at the ends."""
    while True:
        while start < end and not lines[start].strip():
            start += 1
        while start < end and not lines[end - 1].strip():
            end -= 1
        if start == end:
            return
        if end - start <= MAX_CHUNK_LINES:
            yield start, end
            return
        cut = _best_cut(lines, start)
        yield from _split(lines, start, cut)
        start = cut


def _best_cut(lines: list[str], start: int) -> int:
    """The new part starts after a blank line if possible, and at little indent."""

    def cost(cut: int) -> tuple[bool, int, int]:
        line = lines[cut]
        indent = len(line) - len(line.lstrip()) if line.strip() else 1000
        return bool(lines[cut - 1].strip()), indent, -cut

    return min(
        range(start + MAX_CHUNK_LINES // 2, start + MAX_CHUNK_LINES + 1), key=cost
    )


# --- Python ---


def _python_spans(text: str, lines: list[str]) -> list[Span]:
    try:
        tree = ast.parse(text, filename=_FILE_NAME)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise _ParseError from None

    spans = []
    # A list instead of recursion: a long chain of "elif" is nested very deep.
    todo: list[tuple[ast.AST, str]] = [(tree, "")]
    while todo:
        parent, prefix = todo.pop()
        for node in ast.iter_child_nodes(parent):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                symbol = prefix + node.name
                first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
                while first > 1 and lines[first - 2].lstrip().startswith("#"):
                    first -= 1
                spans.append(Span(symbol, first, node.end_lineno))
                if isinstance(node, ast.ClassDef):
                    todo.append((node, f"{symbol}."))
            elif isinstance(node, (ast.stmt, ast.ExceptHandler, ast.match_case)):
                # Functions can also sit inside "if", "try" and similar.
                todo.append((node, prefix))
    return spans


# --- JavaScript and TypeScript ---

_FUNCTIONS = {
    "function_declaration", "generator_function_declaration", "function_expression",
    "generator_function", "arrow_function", "method_definition",
}  # fmt: skip
_CLASSES = {"class_declaration", "abstract_class_declaration", "class"}
_NAMESPACES = {"internal_module", "module"}
# Places to look into for functions and classes.
_CONTAINERS = {
    "program", "export_statement", "expression_statement", "ambient_declaration",
    "lexical_declaration", "variable_declaration", "statement_block", "class_body",
    "if_statement", "else_clause", "try_statement",
}  # fmt: skip
_BELONGS_TO_NEXT = {"comment", "decorator"}


def _script_spans(text: str, language: Language) -> list[Span]:
    root = Parser(language).parse(text.encode()).root_node
    if root.has_error:
        raise _ParseError

    spans = []
    todo: list[tuple[Node, str]] = [(root, "")]
    while todo:
        parent, prefix = todo.pop()
        for node in parent.named_children:
            if node.type in _CONTAINERS:
                todo.append((node, prefix))
                continue
            name, value = _definition(node)
            if value is None:
                continue
            symbol = prefix + name
            if value.type in _NAMESPACES:
                todo.append((value.child_by_field_name("body") or value, f"{symbol}."))
                continue
            spans.append(Span(symbol, _first_line(node), node.end_point.row + 1))
            if value.type in _CLASSES:
                todo.append((value.child_by_field_name("body"), f"{symbol}."))
            elif value.type == "object":
                todo.append((value, f"{symbol}."))
    return spans


def _definition(node: Node) -> tuple[str, Node | None]:
    """The name and the function, class or object behind it, or None."""
    if node.type in _FUNCTIONS | _CLASSES | _NAMESPACES:
        return _text(node.child_by_field_name("name")) or "default", node
    if node.type == "variable_declarator":  # const login = () => {}
        name, value = node.child_by_field_name("name"), node.child_by_field_name("value")
    elif node.type == "assignment_expression":  # exports.login = function () {}
        name, value = node.child_by_field_name("left"), node.child_by_field_name("right")
    elif node.type == "pair":  # { login: () => {} }
        name, value = node.child_by_field_name("key"), node.child_by_field_name("value")
    elif node.type in ("field_definition", "public_field_definition"):
        name = node.child_by_field_name("property") or node.child_by_field_name("name")
        value = node.child_by_field_name("value")
    elif node.type in ("object", "call_expression"):  # export default { ... }
        name, value = None, node
        if node.parent.type != "export_statement":
            return "", None
    else:
        return "", None
    return _text(name) or "default", value if value and _holds_code(value) else None


def _holds_code(value: Node) -> bool:
    if value.type in _FUNCTIONS | _CLASSES:
        return True
    if value.type == "object":
        return any(_definition(child)[1] for child in value.named_children)
    if value.type == "call_expression":  # memo(() => {}), asyncHandler(async () => {})
        arguments = value.child_by_field_name("arguments")
        return bool(arguments) and any(
            argument.type in _FUNCTIONS for argument in arguments.named_children
        )
    return False


def _text(node: Node | None) -> str:
    return re.sub(r"\s+", " ", node.text.decode()) if node else ""


def _first_line(node: Node) -> int:
    """Include "export", decorators and the comments right above."""
    while node.parent.type in (
        "export_statement", "expression_statement", "lexical_declaration",
        "variable_declaration", "ambient_declaration",
    ) and node.start_point.row >= node.parent.start_point.row:  # fmt: skip
        # The second name in "const a = ..., b = ..." does not own the first.
        if node.prev_named_sibling and node.prev_named_sibling.type not in _BELONGS_TO_NEXT:
            break
        node = node.parent
    first = node.start_point.row
    above = node.prev_named_sibling
    while above and above.type in _BELONGS_TO_NEXT and above.end_point.row >= first - 1:
        before = above.prev_named_sibling
        if before and before.end_point.row == above.start_point.row:
            if before.type not in _BELONGS_TO_NEXT:
                break  # a comment at the end of another line of code
        first = min(first, above.start_point.row)
        above = before
    return first + 1
