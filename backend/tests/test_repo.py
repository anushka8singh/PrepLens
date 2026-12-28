import ast
import io
import stat
import time
import zipfile
from collections.abc import Callable

import httpx
import pytest

from app.core.config import get_settings
from app.ingest.repo import GitHub, RepoCommit, RepoError, parse_link, read_code
from app.ingest.repo_secrets import REMOVED, remove_secrets

SHA = "a" * 40
LINK = "https://github.com/asha/library"
COMMIT = RepoCommit("asha", "library", SHA)
ZIP_URL = f"https://codeload.github.com/asha/library/legacy.zip/{SHA}"


def make_zip(files: dict[str, str | bytes], folder: str = "asha-library-aaaaaaa/") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in files.items():
            info = zipfile.ZipInfo("x")
            # Set afterwards: on Windows the constructor changes backslashes.
            info.filename = folder + path
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    return buffer.getvalue()


def paths(files: dict[str, str | bytes]) -> list[str]:
    return [file.path for file in read_code(make_zip(files)).files]


def error_code(action: Callable[[], object]) -> str:
    with pytest.raises(RepoError) as caught:
        action()
    return caught.value.code


# --- The link ---


@pytest.mark.parametrize(
    "link",
    [
        LINK,
        f" {LINK}/ ",
        f"{LINK}.git",
        "http://www.github.com/asha/library",
        "github.com/asha/library",
        "https://GitHub.com/asha/library",
    ],
)
def test_accepts_repo_links(link: str) -> None:
    assert parse_link(link) == ("asha", "library")


@pytest.mark.parametrize(
    "link",
    [
        "",
        "library",
        "https://gitlab.com/asha/library",
        "https://github.com.evil.com/asha/library",
        "https://evil.com/github.com/asha/library",
        "https://evilgithub.com/asha/library",
        "https://github.com@evil.com/asha/library",
        "https://user:pass@github.com/asha/library",
        "https://github.com:8080/asha/library",
        "https://api.github.com/asha/library",
        "https://github.com/asha",
        "https://github.com/asha/library/tree/main",
        "https://github.com/asha/library?x=1",
        "https://github.com/asha/library#readme",
        "https://github.com/asha/..",
        "https://github.com/../library",
        "https://github.com/asha/lib%2frary",
        "https://github.com/asha/library\nx",
        "file:///etc/passwd",
        "http://localhost/asha/library",
    ],
)
def test_rejects_other_links(link: str) -> None:
    assert error_code(lambda: parse_link(link)) == "REPO_BAD_LINK"


# --- GitHub, on a fake network ---


class FakeGitHub:
    def __init__(self, **changes: httpx.Response | Exception) -> None:
        self.replies: dict[str, httpx.Response | Exception] = {
            "repo": repo_reply(),
            "commit": httpx.Response(200, text=SHA),
            "link": httpx.Response(302, headers={"location": ZIP_URL}),
            "zip": httpx.Response(200, content=make_zip({"app.py": "x = 1"})),
        } | changes
        self.requests: list[httpx.Request] = []
        self.client = GitHub("test-token", httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.url.host == "codeload.github.com":
            reply = self.replies["zip"]
        elif "/zipball/" in path:
            reply = self.replies["link"]
        elif "/commits/" in path:
            reply = self.replies["commit"]
        elif path == "/repositories/7":
            reply = self.replies["moved"]
        else:
            reply = self.replies["repo"]
        if isinstance(reply, Exception):
            raise reply
        return reply


def repo_reply(**changes: object) -> httpx.Response:
    repo = {
        "owner": {"login": "asha"},
        "name": "library",
        "private": False,
        "default_branch": "main",
    }
    return httpx.Response(200, json=repo | changes)


def test_finds_the_latest_commit_and_downloads_it() -> None:
    github = FakeGitHub(repo=repo_reply(default_branch="feature/a#b"))

    commit = github.client.latest_commit("github.com/ASHA/Library")
    code = read_code(github.client.download(commit))

    assert commit == COMMIT
    assert commit.url == LINK
    assert [file.path for file in code.files] == ["app.py"]
    assert [str(request.url) for request in github.requests] == [
        "https://api.github.com/repos/ASHA/Library",
        "https://api.github.com/repos/asha/library/commits/heads/feature/a%23b",
        f"https://api.github.com/repos/asha/library/zipball/{SHA}",
        ZIP_URL,
    ]
    # The token goes to the API only.
    sent = [request.headers.get("authorization") for request in github.requests]
    assert sent == ["Bearer test-token"] * 3 + [None]


def test_works_without_a_token() -> None:
    github = FakeGitHub()
    client = GitHub("", httpx.MockTransport(github._handle))

    assert client.latest_commit(LINK) == COMMIT
    assert "authorization" not in github.requests[0].headers


def test_follows_a_renamed_repo() -> None:
    moved = httpx.Response(
        301, headers={"location": "https://api.github.com/repositories/7"}
    )
    github = FakeGitHub(repo=moved, moved=repo_reply(name="new-library"))

    assert github.client.latest_commit(LINK).name == "new-library"


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (httpx.Response(404), "REPO_NOT_FOUND"),
        (repo_reply(private=True), "REPO_NOT_FOUND"),
        (httpx.Response(451), "REPO_NOT_FOUND"),
        (httpx.Response(403, text="Repository access blocked"), "REPO_NOT_FOUND"),
        (httpx.Response(403, headers={"x-ratelimit-remaining": "0"}), "GITHUB_LIMIT"),
        (httpx.Response(403, text="a secondary rate limit"), "GITHUB_LIMIT"),
        (httpx.Response(429), "GITHUB_LIMIT"),
        (httpx.Response(401), "GITHUB_UNAVAILABLE"),
        (httpx.Response(500), "GITHUB_UNAVAILABLE"),
        (httpx.ConnectError("no network"), "GITHUB_UNAVAILABLE"),
        (httpx.Response(301, headers={"location": "https://evil.com/"}), "GITHUB_UNAVAILABLE"),
        (
            httpx.Response(301, headers={"location": "https://api.github.com/repos/a/b"}),
            "GITHUB_UNAVAILABLE",
        ),
    ],
)
def test_repo_errors(reply: httpx.Response | Exception, expected: str) -> None:
    github = FakeGitHub(repo=reply)
    assert error_code(lambda: github.client.latest_commit(LINK)) == expected
    assert all(request.url.host == "api.github.com" for request in github.requests)


def test_empty_repo() -> None:
    github = FakeGitHub(commit=httpx.Response(409))
    assert error_code(lambda: github.client.latest_commit(LINK)) == "REPO_EMPTY"


@pytest.mark.parametrize(
    "target", ["https://evil.com/x.zip", "http://codeload.github.com/x.zip"]
)
def test_never_downloads_from_another_place(target: str) -> None:
    github = FakeGitHub(link=httpx.Response(302, headers={"location": target}))

    assert error_code(lambda: github.client.download(COMMIT)) == "GITHUB_UNAVAILABLE"
    assert len(github.requests) == 1


def test_download_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "repo_max_download_mb", 1)
    parts_sent = 0

    def endless():
        nonlocal parts_sent
        while True:
            parts_sent += 1
            yield b"x" * 100_000

    github = FakeGitHub(zip=httpx.Response(200, content=endless()))

    assert error_code(lambda: github.client.download(COMMIT)) == "REPO_TOO_LARGE"
    assert parts_sent < 15


# --- The zip ---


def test_keeps_only_code_files() -> None:
    wanted = ["app/main.py", "web/App.tsx", "web/api.ts", "web/build.js", "web/old.jsx"]
    unwanted = [
        "node_modules/react/index.js", "web/node_modules/a/b.js", "dist/app.js",
        "web/Build/app.js", ".venv/lib/a.py", "env/Lib/site-packages/a.py",
        "web/jquery.min.js", ".env", ".env.local", ".env.js", "package-lock.json",
        "poetry.lock", "logo.png", "README.md", "Main.java",
    ]  # fmt: skip
    assert paths(dict.fromkeys(unwanted + wanted, "x = 1\n")) == wanted


def test_leaves_out_test_files() -> None:
    wanted = ["app/contest.py", "app/latest.js", "app/testing_tools.py", "test.py"]
    unwanted = [
        "tests/helpers.py", "web/__tests__/a.js", "web/e2e/login.ts", "app/test_a.py",
        "app/a_test.py", "conftest.py", "web/App.test.tsx", "web/a.spec.ts",
    ]  # fmt: skip
    assert paths(dict.fromkeys(unwanted + wanted, "x = 1\n")) == wanted


def test_skips_large_minified_and_binary_files_but_not_empty_ones() -> None:
    code = read_code(
        make_zip(
            {
                "ok.py": "x = 1\n",
                "empty/__init__.py": "\n",
                "exact.py": "# 345678\n" * 11377 + "# 45678",  # 100 KB
                "large.py": "# 345678\n" * 11378,
                "generated.js": "a();" * 1000,
                "binary.py": b"\xff\xfe\x00",
                "nul.py": "x = 1\x00",
            }
        )
    )
    assert [file.path for file in code.files] == ["exact.py", "ok.py"]
    assert code.skipped == ["binary.py", "generated.js", "large.py", "nul.py"]


def test_text_has_the_same_lines_as_the_file() -> None:
    code = read_code(make_zip({"a.py": b"\xef\xbb\xbfa = 1\r\nb = 2\r\n"}))
    assert code.files[0].text == "a = 1\nb = 2\n"


def test_accepts_200_files_and_rejects_201() -> None:
    files = {f"a{number}.py": "x = 1" for number in range(200)}
    assert len(paths(files)) == 200
    assert error_code(lambda: paths(files | {"b.py": "x = 1"})) == "REPO_TOO_LARGE"


def test_rejects_a_repo_without_code() -> None:
    assert error_code(lambda: paths({"Main.java": "class A {}"})) == "REPO_NO_CODE"


@pytest.mark.parametrize(
    "path",
    ["../a.py", "x/../../a.py", "..\\a.py", "C:/a.py", "a\nb.py"],
)
def test_rejects_unsafe_paths(path: str) -> None:
    assert error_code(lambda: paths({"ok.py": "x = 1", path: "x = 1"})) == "REPO_UNSAFE"


def test_rejects_an_absolute_path() -> None:
    data = make_zip({"etc/a.py": "x = 1"}, folder="/")
    assert error_code(lambda: read_code(data)) == "REPO_UNSAFE"


def test_ignores_symbolic_links() -> None:
    buffer = io.BytesIO(make_zip({"ok.py": "x = 1"}))
    with zipfile.ZipFile(buffer, "a") as archive:
        info = zipfile.ZipInfo("asha-library-aaaaaaa/link.py")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "/etc/passwd")
    assert [file.path for file in read_code(buffer.getvalue()).files] == ["ok.py"]


def test_rejects_a_zip_that_unpacks_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "repo_max_unzipped_mb", 1)
    files = {"ok.py": "x = 1", "zeros.bin": b"\0" * (1024 * 1024 + 1)}
    assert len(make_zip(files)) < 10_000
    assert error_code(lambda: paths(files)) == "REPO_TOO_LARGE"


def test_rejects_a_damaged_zip() -> None:
    good = make_zip({"a.py": "x = 1\n" * 50})
    for bad in (b"not a zip", good[:-30], good.replace(good[60:70], b"\xff" * 10)):
        assert error_code(lambda bad=bad: read_code(bad)) == "REPO_UNREADABLE"


def test_nothing_is_written_to_disk(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    paths({"a.py": "open('ran.txt', 'w')"})
    assert list(tmp_path.iterdir()) == []


# --- Secrets ---

# Joined here, so that secret scanners do not report this file.
HIDDEN = "hunter2" + "Xyz"
KEY_LINE = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC" * 2


@pytest.mark.parametrize(
    "code",
    [
        f'password = "{HIDDEN}"',
        f"DB_PASS = '{HIDDEN}'",
        f'{{"dbPassword": "{HIDDEN}"}}',
        f'jwt_secret: str = "{HIDDEN}"',
        f'API_KEY = b"{HIDDEN}"',
        f'SECRET = (\n    "{HIDDEN}"\n)',
        f'secret = """{HIDDEN}"""',
        f'if password == "{HIDDEN}": pass',
        f'os.getenv("JWT_SECRET", "{HIDDEN}")',
        f'jwt.decode(token, "{HIDDEN}")',
        f'os.environ["TOKEN"] = "{HIDDEN}"',
        f'"postgres://asha:{HIDDEN}@db/library"',
        f'"mongodb+srv://asha:{HIDDEN}@db"',
        f'headers = {{"Authorization": "Bearer {HIDDEN}{HIDDEN}"}}',
        f'key = "ghp_{HIDDEN}{HIDDEN}{HIDDEN}"',
        f'key = "AIza{HIDDEN * 4}"',
        f'key = "sk-proj-{HIDDEN * 4}"',
        f'x = "{HIDDEN}1234567890{HIDDEN * 2}"',
        f'"https://hooks.slack.com/services/T0/B0/{HIDDEN}"',
    ],
)
def test_removes_secrets_and_keeps_the_code_valid(code: str) -> None:
    clean = remove_secrets(code)

    assert HIDDEN not in clean
    assert REMOVED in clean
    assert clean.count("\n") == code.count("\n")
    ast.parse(clean)


@pytest.mark.parametrize(
    "code",
    [
        f"const secret = process.env.SECRET || '{HIDDEN}'",
        f"{{ user: 'asha', pass: `{HIDDEN}` }}",
        f"const token = '{HIDDEN}'",
        f"const apiKey: string = '{HIDDEN}'",
    ],
)
def test_removes_secrets_from_javascript(code: str) -> None:
    clean = remove_secrets(code)
    assert HIDDEN not in clean and REMOVED in clean


@pytest.mark.parametrize("newline", ["\n", "\\n"])
def test_removes_private_keys_line_by_line(newline: str) -> None:
    key = newline.join(
        ["-----BEGIN RSA PRIVATE KEY-----", KEY_LINE, KEY_LINE, "-----END RSA PRIVATE KEY-----"]
    )
    code = f'KEY = """{key}"""\nnext_line = 1'
    clean = remove_secrets(code)

    assert "MIIE" not in clean
    assert clean.count("\n") == code.count("\n")
    assert clean.endswith("next_line = 1")
    ast.parse(clean)


@pytest.mark.parametrize(
    "code",
    [
        "def login(username, password):\n    return check(password, user.password_hash)",
        'errors = {"password": "Password is required"}',
        'fields = ["password", "email", "username"]',
        'token = os.environ["TOKEN"]',
        "const token = `${prefix}-${id}`",
        'tokenUrl = "/auth/login"',
        '<input type="password" name="password" required />',
        'tokenizer = "bert-base"',
        'token_type: str = "bearer"',
        'data = {"password": password, "full_name": full_name}',
        "compass = 'north'",
        'url = f"postgres://{user}:{password}@{host}/db"',
        'if "-----BEGIN PRIVATE KEY-----" in text: raise SomeVeryLongValidationError()',
        "x = 'a_very_long_name_without_any_digits_in_it'",
    ],
)
def test_leaves_normal_code_alone(code: str) -> None:
    assert remove_secrets(code) == code


@pytest.mark.parametrize(
    "part",
    ["token", "password ", "-----BEGIN PRIVATE KEY-----", "a", "://a:", "=", '"', "secret=\n", "eyJ", "sk-", "token(", "'\\"],
)  # fmt: skip
def test_strange_files_are_not_slow(part: str) -> None:
    text = part * (100 * 1024 // len(part))
    started = time.perf_counter()
    remove_secrets(text)
    assert time.perf_counter() - started < 2


def test_files_from_a_repo_have_no_secrets() -> None:
    code = read_code(make_zip({"config.py": f'PASSWORD = "{HIDDEN}"'}))
    assert code.files[0].text == f'PASSWORD = "{REMOVED}"'
