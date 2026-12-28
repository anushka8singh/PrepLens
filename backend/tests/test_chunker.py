import subprocess
import sys
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.ingest.chunker import MAX_CHUNK_LINES, Chunk, chunk_files
from app.ingest.repo import RepoError, RepoFile


def chunks_of(path: str, text: str) -> list[Chunk]:
    """Chunk one file and check the rules that hold for every file."""
    chunks = chunk_files([RepoFile(path, text)]).chunks
    lines = text.split("\n")
    seen: set[int] = set()
    for chunk in chunks:
        numbers = range(chunk.start_line, chunk.end_line + 1)
        assert chunk.file_path == path
        assert chunk.code == "\n".join(lines[chunk.start_line - 1 : chunk.end_line])
        assert lines[chunk.start_line - 1].strip() and lines[chunk.end_line - 1].strip()
        assert 1 <= len(numbers) <= MAX_CHUNK_LINES
        assert seen.isdisjoint(numbers), "chunks overlap"
        seen.update(numbers)
    for number, line in enumerate(lines, 1):
        assert number in seen or not any(c.isalnum() for c in line), f"lost: {line}"
    return chunks


def symbols(path: str, text: str) -> list[tuple[str | None, int, int]]:
    return [(c.symbol, c.start_line, c.end_line) for c in chunks_of(path, text)]


PYTHON = '''"""About."""
import os

LIMIT = 5

# Checks the login.
@route("/login")
@limited
async def login(name):
    def inner():
        return 1

    return inner


class User(Base):
    """A user."""

    name = "x"

    def save(self):
        pass

    @property
    def age(self):
        return 1

    class Meta:
        def order(self): ...


if os.name == "nt":
    def path():
        return 1
elif LIMIT:
    def path():
        return 2

app = User()
'''


def test_python() -> None:
    assert symbols("a.py", PYTHON) == [
        (None, 1, 4),
        ("login", 6, 13),
        ("User", 16, 19),
        ("User.save", 21, 22),
        ("User.age", 24, 26),
        ("User.Meta", 28, 28),
        ("User.Meta.order", 29, 29),
        (None, 32, 32),
        ("path", 33, 34),
        (None, 35, 35),
        ("path", 36, 37),
        (None, 39, 39),
    ]


JAVASCRIPT = """import x from 'x'

/** Adds. */
// Twice.
export async function add(a) {
  function inner() {}
  return a
}

const LIMIT = 5 // not about Card

const Card = memo(({ name }) => {
  return <p>{name}</p>
})
export const sub = (a) => a,
  other = function () { return 1 }

exports.handler = asyncHandler(async (req, res) => {
  res.send()
})

const api = {
  url: '/x',
  get() { return 1 },
  post: async () => 2,
}

module.exports = { add, LIMIT }

app.get('/', (req, res) => {
  res.send()
})

export default function () {}
"""


def test_javascript() -> None:
    expected = [
        (None, 1, 1),
        ("add", 3, 8),
        (None, 10, 10),
        ("Card", 12, 14),
        ("sub", 15, 15),
        ("other", 16, 16),
        ("exports.handler", 18, 20),
        ("api", 22, 23),
        ("api.get", 24, 24),
        ("api.post", 25, 25),
        (None, 28, 32),
        ("default", 34, 34),
    ]
    assert symbols("a.jsx", JAVASCRIPT) == expected
    assert symbols("a.js", JAVASCRIPT) == expected
    assert symbols("a.tsx", JAVASCRIPT) == expected


TYPESCRIPT = """interface Item { id: number }
type Id = Item['id']

@Injectable()
export abstract class Store<T> extends Base<T> {
  private items: T[] = []

  // Finds one.
  @Get(':id')
  static async find(id: Id): Promise<T> {
    return <T>items[id]
  }

  save = async (item: T): Promise<void> => {
    this.items.push(item)
  }

  abstract clear(): void
}

export namespace Tools {
  export function run(): void {}
}
"""


def test_typescript() -> None:
    # "<T>items" is a cast in .ts files, but JSX in .tsx files.
    assert symbols("a.ts", TYPESCRIPT) == [
        (None, 1, 2),
        ("Store", 4, 6),
        ("Store.find", 8, 12),
        ("Store.save", 14, 16),
        ("Store", 18, 19),
        (None, 21, 21),
        ("Tools.run", 22, 22),
    ]


def test_long_function_is_split_at_blank_lines() -> None:
    body = "".join(f"    x{n} = {n}\n" + "\n" * (n % 40 == 0) for n in range(1, 400))
    parts = chunks_of("a.py", f"def long():\n{body}")

    assert len(parts) > 2
    assert {part.symbol for part in parts} == {"long"}
    # Every part but the last ends right before a blank line.
    lines = f"def long():\n{body}".split("\n")
    assert all(not lines[part.end_line].strip() for part in parts[:-1])


def test_long_code_without_blank_lines_is_split_too() -> None:
    assert len(chunks_of("a.py", "x = 1\n" * 301)) == 3
    assert len(chunks_of("a.py", "x = 1\n" * 150)) == 1
    assert len(chunks_of("a.py", "x = 1\n" * 151)) == 2


@pytest.mark.parametrize("path", ["a.py", "a.js"])
def test_strange_line_ends_do_not_move_the_numbers(path: str) -> None:
    text = 'x = "\u2028 \x85 \x0b \x0c हिंदी 🙂"\n\nclass A {\n}\n'
    if path == "a.py":
        text = text.replace("class A {\n}", "class A:\n    y = 1")
    assert symbols(path, text) == [(None, 1, 1), ("A", 3, 4)]


def test_files_that_do_not_parse_are_skipped_and_counted() -> None:
    result = chunk_files(
        [
            RepoFile("bad.py", "def x(:"),
            RepoFile("bad.js", "function ( {"),
            RepoFile("deep.py", "(" * 5000),
            RepoFile("ok.py", "x = 1"),
        ]
    )
    assert result.skipped == ["bad.py", "bad.js", "deep.py"]
    assert result.chunks == [Chunk("ok.py", 1, 1, None, "x = 1")]


def test_nothing_parses() -> None:
    with pytest.raises(RepoError) as caught:
        chunk_files([RepoFile("bad.py", "def x(:")])
    assert caught.value.code == "REPO_NO_CODE"


def test_chunk_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "repo_max_chunks", 2)
    two = "def a(): ...\ndef b(): ...\n"
    assert len(chunks_of("a.py", two)) == 2
    with pytest.raises(RepoError) as caught:
        chunk_files([RepoFile("a.py", two), RepoFile("b.py", "x = 1")])
    assert caught.value.code == "REPO_TOO_LARGE"


def test_very_deep_code_does_not_crash() -> None:
    chain = "if x:\n    pass\n" + "elif x:\n    pass\n" * 2000
    nested = "a(" * 5000 + ")" * 5000
    chunk_files(
        [RepoFile("a.py", "x = 1"), RepoFile("b.py", chain), RepoFile("c.js", nested)]
    )


def test_warnings_about_repo_code_are_not_printed() -> None:
    code = (
        "from app.ingest.chunker import chunk_files\n"
        "from app.ingest.repo import RepoFile\n"
        r"""chunk_files([RepoFile("a.py", 'x = "\\d"\nassert (1, "PRIVATE")')])"""
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True,
        cwd=Path(__file__).parents[1], check=True,
    )  # fmt: skip
    assert done.stderr == done.stdout == ""
