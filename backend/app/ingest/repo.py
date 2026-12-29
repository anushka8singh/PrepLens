"""Fetch a public GitHub repo and return its code files as text.

Everything stays in memory: repo files are never written to disk and never run.
"""

import io
import logging
import re
import stat
import time
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import quote, urljoin

import httpx

from app.core.config import get_settings
from app.ingest.repo_secrets import remove_secrets

logger = logging.getLogger(__name__)

API_HOST = "api.github.com"
DOWNLOAD_HOST = "codeload.github.com"
API_VERSION = "2022-11-28"
TIMEOUT = httpx.Timeout(10, read=30)
MAX_DOWNLOAD_SECONDS = 120
MAX_REDIRECTS = 3

# Lock files, images, .env and everything else are left out by not being here.
CODE_SUFFIXES = {
    ".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts",
}  # fmt: skip
SKIPPED_FOLDERS = {
    "node_modules", "bower_components", "vendor", "dist", "build", ".next",
    "coverage", "venv", ".venv", "site-packages", "__pycache__", ".git",
}  # fmt: skip
# Questions should be about the app itself, and tests can be half of a repo.
TEST_FOLDERS = {"test", "tests", "__tests__", "__mocks__", "spec", "e2e", "cypress"}
_TEST_FILE = re.compile(r"(?:test_.*|.*_test|conftest)\.py|.*\.(?:test|spec)\.\w+")
# Hand-written code has short lines. Minified and generated code does not.
MAX_AVERAGE_LINE = 300

_MANIFEST = re.compile(r"(?:.*/)?(?:package\.json|requirements[^/]*\.txt|pyproject\.toml)")
MAX_MANIFESTS = 20

_LINK = re.compile(
    r"(?:https?://)?(?:www\.)?github\.com"
    r"/(?P<owner>[a-z0-9][a-z0-9_-]{0,60})/(?P<name>[a-z0-9._-]{1,100}?)(?:\.git)?/?",
    re.IGNORECASE | re.ASCII,
)
_SHA = re.compile(r"[0-9a-f]{40,64}")


class RepoError(Exception):
    """The repo cannot be used. `message` is safe to show to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class RepoCommit:
    """The latest commit of the default branch, with GitHub's own spelling."""

    owner: str
    name: str
    sha: str

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.name}"


@dataclass(frozen=True)
class RepoFile:
    path: str
    # Without secrets. The line numbers are the same as on GitHub.
    text: str


@dataclass(frozen=True)
class RepoCode:
    files: list[RepoFile]
    # Code files left out because they are too large, minified or not text.
    skipped: list[str]
    # For the summary: every path outside the skipped folders, the files that
    # list packages, and the start page of the repo.
    paths: list[str]
    manifests: list[RepoFile]
    readme: str


def parse_link(link: str) -> tuple[str, str]:
    """Return owner and name. The link itself is never opened."""
    match = _LINK.fullmatch(link.strip())
    if not match or match["name"] in (".", ".."):
        raise RepoError(
            "REPO_BAD_LINK",
            "Please enter a GitHub repo link like https://github.com/owner/repo.",
        )
    return match["owner"], match["name"]


class GitHub:
    """The few GitHub requests we need. Only two fixed hosts are ever called."""

    def __init__(
        self, token: str = "", transport: httpx.BaseTransport | None = None
    ) -> None:
        self._headers = {"X-GitHub-Api-Version": API_VERSION}
        if token:
            self._headers["Authorization"] = f"Bearer {token}"
        self._transport = transport

    def latest_commit(self, link: str) -> RepoCommit:
        owner, name = parse_link(link)
        with self._open() as client:
            repo = self._get(client, f"/repos/{owner}/{name}").json()
            # A token with too many rights must not open private repos to users.
            if repo["private"]:
                raise _not_found()
            owner, name = repo["owner"]["login"], repo["name"]
            branch = quote(repo["default_branch"])
            sha = self._get(
                client,
                f"/repos/{owner}/{name}/commits/heads/{branch}",
                accept="application/vnd.github.sha",
            ).text.strip()
        if not _SHA.fullmatch(sha):
            raise _unavailable()
        return RepoCommit(owner, name, sha)

    def download(self, commit: RepoCommit) -> bytes:
        """Return the zip of exactly this commit."""
        max_mb = get_settings().repo_max_download_mb
        path = f"/repos/{commit.owner}/{commit.name}/zipball/{commit.sha}"
        with self._open() as client:
            target = httpx.URL(self._get(client, path, zip_link=True).headers["location"])
            if target.scheme != "https" or target.host != DOWNLOAD_HOST:
                raise _unavailable()

            # No token here: a public zip does not need it.
            deadline = time.monotonic() + MAX_DOWNLOAD_SECONDS
            data = bytearray()
            headers = {"Accept-Encoding": "identity"}
            try:
                with client.stream("GET", target, headers=headers) as response:
                    if response.status_code == 404:
                        raise _not_found()
                    if response.status_code != 200:
                        raise _unavailable()
                    for part in response.iter_bytes():
                        data += part
                        if len(data) > max_mb * 1024 * 1024:
                            raise RepoError(
                                "REPO_TOO_LARGE",
                                f"This repo is larger than {max_mb} MB to download.",
                            )
                        if time.monotonic() > deadline:
                            raise _unavailable()
            except httpx.HTTPError:
                raise _unavailable() from None
        return bytes(data)

    def _open(self) -> httpx.Client:
        return httpx.Client(
            transport=self._transport, timeout=TIMEOUT, follow_redirects=False
        )

    def _get(
        self,
        client: httpx.Client,
        path: str,
        accept: str = "application/vnd.github+json",
        zip_link: bool = False,
    ) -> httpx.Response:
        """Ask the API. With `zip_link` the answer is the redirect to the zip."""
        url = f"https://{API_HOST}{path}"
        for _ in range(MAX_REDIRECTS):
            try:
                response = client.get(url, headers={**self._headers, "Accept": accept})
            except httpx.HTTPError:
                raise _unavailable() from None
            if response.status_code == 200 and not zip_link:
                return response
            if response.status_code not in (301, 302, 307, 308):
                raise _api_error(response)
            target = httpx.URL(urljoin(url, response.headers.get("location", "")))
            if zip_link and target.host != API_HOST:
                return response
            # A renamed repo: GitHub sends us to another address of its API.
            if target.scheme != "https" or target.host != API_HOST:
                raise _unavailable()
            url = str(target)
        raise _unavailable()


def get_github() -> GitHub:
    return GitHub(get_settings().github_token.get_secret_value().strip())


def read_code(data: bytes) -> RepoCode:
    """Return the useful code files of a GitHub zip, without secrets."""
    settings = get_settings()
    max_bytes = settings.repo_max_file_kb * 1024
    files: list[RepoFile] = []
    skipped: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = dict(_checked_entries(archive))

            def read(path: str) -> str | None:
                # The size in the zip's index may be a lie, so the read is capped.
                with archive.open(entries[path]) as file:
                    content = file.read(max_bytes + 1)
                return _decode(content) if len(content) <= max_bytes else None

            for path in filter(_is_wanted, entries):
                text = read(path)
                if text is None or _is_minified(text):
                    skipped.append(path)
                elif text.strip():
                    files.append(RepoFile(path, remove_secrets(text)))
                if len(files) > settings.repo_max_files:
                    raise RepoError(
                        "REPO_TOO_LARGE",
                        f"This repo has more than {settings.repo_max_files} code files.",
                    )

            manifests = [path for path in entries if _MANIFEST.fullmatch(path.lower())]
            # Files near the top first: they describe the whole project.
            manifests.sort(key=lambda path: (path.count("/"), path))
            manifests = [
                RepoFile(path, read(path) or "") for path in manifests[:MAX_MANIFESTS]
            ]
            readme = next((p for p in sorted(entries) if p.lower() == "readme.md"), None)
            readme = remove_secrets(read(readme) or "") if readme else ""
    except (
        zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError, ValueError,
    ):  # fmt: skip
        raise RepoError(
            "REPO_UNREADABLE", "The code of this repo could not be read."
        ) from None

    if not files:
        raise RepoError(
            "REPO_NO_CODE",
            "No usable code was found. "
            "Python, JavaScript and TypeScript are supported.",
        )
    return RepoCode(
        files=sorted(files, key=lambda file: file.path),
        skipped=sorted(skipped),
        paths=sorted(entries),
        manifests=manifests,
        readme=readme,
    )


def _checked_entries(
    archive: zipfile.ZipFile,
) -> Iterator[tuple[str, zipfile.ZipInfo]]:
    """Check the whole zip, then yield the files outside the skipped folders."""
    max_mb = get_settings().repo_max_unzipped_mb
    entries = archive.infolist()
    # orig_filename: on Windows, `filename` already has its backslashes changed.
    if any(_is_unsafe(entry.orig_filename) for entry in entries):
        raise RepoError("REPO_UNSAFE", "This repo has unsafe file names.")
    if sum(entry.file_size for entry in entries) > max_mb * 1024 * 1024:
        raise RepoError(
            "REPO_TOO_LARGE", f"This repo is larger than {max_mb} MB when unpacked."
        )
    for entry in entries:
        # GitHub puts everything into one folder: "owner-repo-commit/".
        _, _, path = entry.filename.partition("/")
        is_link = stat.S_ISLNK(entry.external_attr >> 16)
        folders = PurePosixPath(path.lower()).parts[:-1]
        if (
            path
            and not entry.is_dir()
            and not is_link
            and (SKIPPED_FOLDERS | TEST_FOLDERS).isdisjoint(folders)
        ):
            yield path, entry


def _is_unsafe(path: str) -> bool:
    return (
        path.startswith("/")
        or ".." in path.split("/")
        or "\\" in path
        or bool(re.search(r"(?:^|/)[A-Za-z]:|[\x00-\x1f\x7f]", path))
    )


def _is_wanted(path: str) -> bool:
    file = PurePosixPath(path.lower())
    return (
        file.suffix in CODE_SUFFIXES
        and not file.name.startswith(".env")
        and not file.stem.endswith((".min", ".bundle"))
        and not _TEST_FILE.fullmatch(file.name)
    )


def _decode(content: bytes) -> str | None:
    """None if this is not text."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return None if "\x00" in text else text


def _is_minified(text: str) -> bool:
    return len(text) > MAX_AVERAGE_LINE * (text.count("\n") + 1)


def _api_error(response: httpx.Response) -> RepoError:
    status = response.status_code
    if status == 401:
        logger.error("GitHub did not accept GITHUB_TOKEN")
        return _unavailable()
    if status == 429 or (
        status == 403
        and (
            response.headers.get("x-ratelimit-remaining") == "0"
            or "retry-after" in response.headers
            or "rate limit" in response.text.lower()
        )
    ):
        logger.warning("GitHub limit reached")
        return RepoError(
            "GITHUB_LIMIT", "GitHub's limit is reached. Please try again in a while."
        )
    if status == 409:
        return RepoError("REPO_EMPTY", "This repo is empty.")
    # 403 and 451: GitHub has blocked the repo.
    if status in (403, 404, 422, 451):
        return _not_found()
    return _unavailable()


def _not_found() -> RepoError:
    return RepoError("REPO_NOT_FOUND", "Repo not found or private.")


def _unavailable() -> RepoError:
    return RepoError(
        "GITHUB_UNAVAILABLE", "GitHub could not be reached. Please try again."
    )
