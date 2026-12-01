import argparse
import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

SIZE_LIMIT_BYTES = 100_000
SIZE_EXEMPT = {"backend/uv.lock", "frontend/pnpm-lock.yaml"}
PINNED_IMAGES = {
    "backend/tests/fixtures/astronaut.jpg": "78831fd8952dbf1cf60e50d6749ac6af8fcd32f0056197b855df36404f889e48",
    "frontend/public/apple-touch-icon.png": "e55688a09af940e35d60e66abbedbd899bd0f167465019851d78a02de5a6c163",
    "frontend/public/favicon.ico": "df1a9fc946430914dc2e2485590e8326a8d3fbb3f2136b98cf1ab11bcdf472e7",
    "frontend/public/icon-192.png": "db49e49d692db8f6f436b26fc6ed8113961be2520c72ccc2fa28b21b1fd6b0c8",
    "frontend/public/icon-512.png": "0ca61627a4ce15ffd76c2380f3d07a6c1cfe4bcd1de4d5b8a78885bbc9d3aaea",
    "frontend/public/icon-maskable-512.png": "b6b8f28d9aad84a19795ef7689fda42225192d161541270541a68c5e81fc9663",
    "showcase/sample-result.png": "36706f564363a82978b61492d1f8cb613a6d5304b0810648b6defe4687046a86",
}
PINNED_MODELS = {
    "frontend/src/features/face-finder/assets/face_landmarker.task": "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
}
DATA_SUFFIXES = {
    ".npz",
    ".npy",
    ".csv",
    ".mp4",
    ".mov",
    ".webm",
    ".wav",
    ".task",
    ".tflite",
    ".onnx",
    ".sql",
    ".dump",
    ".backup",
}
MIGRATION_PATH = re.compile(r"supabase/migrations/[0-9]{14}_[a-z0-9_]+\.sql")
SQL_DUMP_MARKER = re.compile(r"Dumped from database version", re.IGNORECASE)
SQL_TOKENS = re.compile(
    r"(?P<keep>(?<![\w$])\$(?P<tag>(?:[A-Za-z_][A-Za-z_0-9]*)?)\$.*?\$(?P=tag)\$"
    r"|(?<![\w$])[Ee]'(?:[^'\\]|\\.|'')*'"
    r"|'(?:[^']|'')*'"
    r'|"(?:[^"]|"")*")'
    r"|--[^\n]*"
    r"|/\*.*?\*/",
    re.DOTALL,
)
SQL_DATA_MARKERS = re.compile(
    r"insert\s+into"
    r"|\bcopy\b[^;]*\b(?:from|to)\b"
    r"|\\copy"
    r"|values\s*\("
    r"|\bselect\b[^;]*\binto\b"
    r"|\bcreate\b[^;]*\b(?:table|materialized\s+view)\b[^;]*\bas\s*\(?\s*(?:select|values|table|with|execute)\b",
    re.IGNORECASE,
)
IMAGE_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".heic",
    ".heif",
    ".avif",
    ".bmp",
    ".tif",
    ".tiff",
    ".ico",
}
ENV_EXAMPLE = ".env.example"
DEFAULT_BRANCHES = ("origin/master", "master")
ZERO_SHA = re.compile(r"^0+$")
CONTENT_PATTERNS = [
    ("path", re.compile(r"\\?/user[s]\\?/[^/\s\\]+", re.IGNORECASE)),
    ("path", re.compile(r"-User[s]-[^-\s]+-")),
    ("path", re.compile(r"/hom[e]/(?!runner\b)")),
    ("path", re.compile(r"/privat[e]/(?:tmp|var)/")),
    ("path", re.compile(r"/va[r]/folders/")),
    ("path", re.compile(r"/Volume[s]/")),
    ("path", re.compile(r"\bclaude-\d+")),
    ("path", re.compile(r"personal(?:[ ]|\\[ ]|%20)projects", re.IGNORECASE)),
    ("path", re.compile(r"C:\\User[s]\\")),
    (
        "private IP",
        re.compile(r"(?<![\d.])(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}(?!\d|\.\d)"),
    ),
    ("private IP", re.compile(r"(?<![0-9a-f:])f[d][0-9a-f]{2}:[0-9a-f]{0,4}:", re.IGNORECASE)),
    ("link-local IP", re.compile(r"(?<![\d.])169\.254\.\d{1,3}\.\d{1,3}(?!\d|\.\d)")),
    ("link-local IP", re.compile(r"(?<![0-9a-f:])f[e][89ab][0-9a-f]:[0-9a-f]{0,4}:", re.IGNORECASE)),
    (
        "MAC address",
        re.compile(r"(?<![0-9A-Fa-f:-])[0-9A-Fa-f]{2}([:-])(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:-])"),
    ),
    ("key", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("key", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}")),
    ("key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("key", re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}")),
    ("key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("key", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("key", re.compile(r"-----BEGIN[A-Z ]*PRIVATE KEY")),
    ("key", re.compile(r"\bGH_TOKEN\s*[=:]")),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
WEB_MERGE_EMAIL = "noreply@github.com"
USERS_NOREPLY_SUFFIX = "@users.noreply.github.com"
DECORATOR_DOMAIN_PREFIX = "pytest."
DEPENDABOT_SIGNOFF = "Signed-off-by: dependabot[bot] <support" + "@github.com>"
PARAGRAPH_BREAK = "\n\n"
ATTRIBUTES_FILE = ".gitattributes"
BINARY_FILE = "binary file"
NUL = b"\0"
GITLINK_MODE = "160000"
FILE_NAME = "a file name"
DIFF_OPTIONS = (
    "-U0",
    "--text",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--no-renames",
    "--src-prefix=a/",
    "--dst-prefix=b/",
)
ALLOWED_HOSTS_PATH = ".github/allowed-hosts.txt"
ALLOWED_HOSTS_FILE = Path(__file__).resolve().parents[2] / ALLOWED_HOSTS_PATH
UNTRUSTED_HOST = "untrusted host"
SPECIAL_SCHEMES = frozenset({"http", "https", "ws", "wss", "ftp"})
URL_CONTROLS = str.maketrans("", "", "\t\r")
URL_AUTHORITY = re.compile(
    r"([A-Za-z][A-Za-z0-9+.-]{0,63})[:]//((?:[^\s/?#<]|(?<![/]{2})<(?![/]))*)([^\S\n][^\n/?#]*@)?"
)
SPECIAL_WITHOUT_SLASHES = re.compile(
    r"(?<![A-Za-z0-9+.-])(?:"
    + "|".join(map(re.escape, sorted(SPECIAL_SCHEMES)))
    + r")[:](?![/]{2})(?=[^\s)\]>\"'`])\S*",
    re.IGNORECASE,
)
GIT_REMOTE_HOST = re.compile(r"\bgit[@]([^\s:/]+):")
AUTHORITY_TRAILERS = re.compile(r"(?<![)\]>\"'`])[)\]>\"'`]+[,;]*\Z")
USER_INFO = re.compile(r"[A-Za-z0-9._~%!$&'()*+,;=:-]*")
HOST_FORM = re.compile(r"[a-z0-9.-]+")
EXAMPLE_HOST = re.compile(r"(?:[a-z0-9-]+\.)+example")
EXEMPT_HOSTS = frozenset({"localhost", "host", "postgres"})
EVERY_SCHEME_EXEMPT_HOSTS = frozenset({"localhost"})
LS_TREE_FIELDS = 3


class ScanError(Exception):
    pass


@dataclass(frozen=True)
class Finding:
    kind: str
    path: str

    def line(self) -> str:
        return f"{self.kind}: {self.path}"


@dataclass(frozen=True)
class Change:
    status: str
    path: str
    blob: str
    mode: str = ""


class Git:
    def __init__(self, repo: str) -> None:
        self.repo = repo

    def output(self, *args: str) -> bytes:
        argv = ["git", "-C", self.repo, "-c", "core.quotepath=false", *args]
        try:
            done = subprocess.run(argv, capture_output=True, check=False)
        except OSError as error:
            raise ScanError(f"git {args[0]} could not start: {error.strerror}") from error
        if done.returncode != 0:
            detail = done.stderr.decode(errors="replace").strip().splitlines()
            raise ScanError(f"git {args[0]} failed: {detail[-1] if detail else done.returncode}")
        return done.stdout

    def text(self, *args: str) -> str:
        return self.output(*args).decode(errors="replace")

    def succeeds(self, *args: str) -> bool:
        argv = ["git", "-C", self.repo, *args]
        try:
            return subprocess.run(argv, capture_output=True, check=False).returncode == 0
        except OSError as error:
            raise ScanError(f"git {args[0]} could not start: {error.strerror}") from error


def text_email_allowed(email: str) -> bool:
    lowered = email.lower()
    domain = lowered.partition("@")[2]
    return (
        lowered == WEB_MERGE_EMAIL
        or lowered.endswith(USERS_NOREPLY_SUFFIX)
        or domain.startswith(DECORATOR_DOMAIN_PREFIX)
    )


def role_email_allowed(email: str, authors: set[str]) -> bool:
    return email.lower() in authors or text_email_allowed(email)


def text_findings(text: str, where: str) -> list[Finding]:
    findings = [Finding(kind, where) for kind, pattern in CONTENT_PATTERNS if pattern.search(text)]
    if any(not text_email_allowed(match.group(0)) for match in EMAIL.finditer(text)):
        findings.append(Finding("email", where))
    return findings


def parse_allowed_hosts(data: bytes, source: str) -> frozenset[str]:
    try:
        return frozenset(data.decode("ascii").splitlines())
    except UnicodeDecodeError as error:
        raise ScanError(f"allowed hosts list {source} is not ASCII") from error


def load_allowed_hosts(path: Path) -> frozenset[str]:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ScanError(f"allowed hosts list could not be read: {error.strerror}") from error
    return parse_allowed_hosts(data, "in the tree")


def start_list_blob(git: Git, start: str) -> str | None:
    listed = git.text("ls-tree", "-z", start, "--", ALLOWED_HOSTS_PATH).rstrip("\0")
    if not listed:
        return None
    fields = listed.partition("\t")[0].split()
    if len(fields) != LS_TREE_FIELDS or fields[1] != "blob":
        raise ScanError(f"allowed hosts list at commit {start[:7]} is not a file")
    return fields[2]


def allowed_hosts_at(git: Git, start: str) -> frozenset[str]:
    blob = start_list_blob(git, start)
    if blob is None:
        return load_allowed_hosts(ALLOWED_HOSTS_FILE)
    return parse_allowed_hosts(git.output("cat-file", "blob", blob), f"at commit {start[:7]}")


def host_of(authority: str) -> str:
    user_info, at_sign, host_port = AUTHORITY_TRAILERS.sub("", authority).rpartition("@")
    if at_sign and USER_INFO.fullmatch(user_info) is None:
        return authority
    if host_port.count(":") > 1:
        return host_port
    return host_port.partition(":")[0]


def url_hosts(text: str) -> list[tuple[str, str]]:
    hosts = []
    for match in URL_AUTHORITY.finditer(text):
        scheme = match.group(1).lower()
        host = host_of(match.group(2) + (match.group(3) or ""))
        if host or scheme in SPECIAL_SCHEMES:
            hosts.append((scheme, host))
    return hosts


def scheme_hosts(text: str) -> list[tuple[str, str]]:
    cleaned = text.translate(URL_CONTROLS)
    hosts = url_hosts(cleaned)
    hosts += [("", match.group(0)) for match in SPECIAL_WITHOUT_SLASHES.finditer(cleaned)]
    return hosts + [("", match.group(1)) for match in GIT_REMOTE_HOST.finditer(cleaned)]


def host_exempt(host: str) -> bool:
    return host in EXEMPT_HOSTS or EXAMPLE_HOST.fullmatch(host) is not None


def host_trusted(host: str, hosts: frozenset[str]) -> bool:
    return HOST_FORM.fullmatch(host) is not None and (host in hosts or host_exempt(host))


def scheme_allows(scheme: str, host: str, hosts: frozenset[str]) -> bool:
    special_only = host in EXEMPT_HOSTS and host not in EVERY_SCHEME_EXEMPT_HOSTS and host not in hosts
    return scheme not in SPECIAL_SCHEMES or not special_only


def host_findings(text: str, where: str, hosts: frozenset[str]) -> list[Finding]:
    found = scheme_hosts(text)
    if any(not host_trusted(host, hosts) or not scheme_allows(scheme, host, hosts) for scheme, host in found):
        return [Finding(UNTRUSTED_HOST, where)]
    return []


def without_dependabot_signoff(message: str) -> str:
    body, separator, trailers = message.rstrip("\n").rpartition(PARAGRAPH_BREAK)
    if not separator:
        return message
    kept = [line for line in trailers.split("\n") if line != DEPENDABOT_SIGNOFF]
    return body + separator + "\n".join(kept)


def place(path: str) -> str:
    return FILE_NAME if text_findings(path, FILE_NAME) else path


def is_env_file(name: str) -> bool:
    return (name == ".env" or name.startswith(".env.")) and name != ENV_EXAMPLE


def is_pinned(change: Change, data: bytes) -> bool:
    expected = PINNED_IMAGES.get(change.path, PINNED_MODELS.get(change.path))
    return expected is not None and hashlib.sha256(data).hexdigest() == expected


def sql_token_kept(match: re.Match[str]) -> str:
    return match.group(0) if match.group("keep") else " "


def is_schema_migration(change: Change, data: bytes) -> bool:
    if MIGRATION_PATH.fullmatch(change.path) is None or len(data) > SIZE_LIMIT_BYTES:
        return False
    text = data.decode(errors="replace")
    lexed = SQL_TOKENS.sub(sql_token_kept, text)
    return SQL_DUMP_MARKER.search(text) is None and SQL_DATA_MARKERS.search(lexed) is None


def type_findings(change: Change, data: bytes, where: str) -> list[Finding]:
    path = PurePosixPath(change.path)
    suffix = path.suffix.lower()
    if is_env_file(path.name):
        return [Finding("env file", where)]
    if suffix in DATA_SUFFIXES and not is_schema_migration(change, data):
        return [] if is_pinned(change, data) else [Finding("data file", where)]
    if suffix in IMAGE_SUFFIXES:
        return [] if is_pinned(change, data) else [Finding("image", where)]
    if change.status == "A" and change.path not in SIZE_EXEMPT and len(data) > SIZE_LIMIT_BYTES:
        return [Finding("large file", where)]
    return []


def file_findings(change: Change, data: bytes) -> list[Finding]:
    if PurePosixPath(change.path).name == ATTRIBUTES_FILE:
        return [Finding("attributes file change", place(change.path))]
    if change.status == "D":
        return []
    where = place(change.path)
    findings = type_findings(change, data, where)
    if NUL in data and not is_pinned(change, data):
        findings.append(Finding(BINARY_FILE, where))
    return findings


def name_findings(changes: list[Change]) -> list[Finding]:
    findings = []
    for change in changes:
        if change.status != "D":
            findings += text_findings(change.path, FILE_NAME)
    return findings


def added_lines(patch: str) -> dict[str, list[str]]:
    lines: dict[str, list[str]] = {}
    current: str | None = None
    in_hunk = False
    for line in patch.split("\n"):
        if line.startswith("diff --git "):
            current, in_hunk = None, False
        elif not in_hunk and line.startswith("+++ "):
            target = line[4:].rstrip("\t")
            current = target[2:] if target.startswith("b/") else None
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and current is not None and line.startswith("+"):
            lines.setdefault(current, []).append(line[1:])
    return lines


def raw_changes(raw: bytes) -> list[Change]:
    fields = raw.decode(errors="replace").split("\0")
    changes = []
    for index in range(0, len(fields) - 1, 2):
        meta, path = fields[index], fields[index + 1]
        parts = meta.lstrip(":").split()
        if len(parts) >= 5:
            changes.append(Change(parts[4][0], path, parts[3], parts[1]))
    return changes


def blob_content(git: Git, change: Change) -> bytes:
    if change.status == "D" or change.mode == GITLINK_MODE:
        return b""
    return git.output("cat-file", "blob", change.blob)


def commit_details(git: Git, sha: str) -> tuple[list[str], str, str, str]:
    meta = git.text("show", "-s", "--format=%P%x00%ae%x00%ce%x00%B", sha).split("\0", 3)
    if len(meta) < 4:
        raise ScanError(f"git show gave no details for commit {sha[:7]}")
    parents, author, committer, message = meta
    return parents.split(), author, committer, message


def commit_findings(git: Git, sha: str, allowed: set[str], hosts: frozenset[str]) -> list[Finding]:
    short = sha[:7]
    parents, author, committer, message = commit_details(git, sha)
    where, kept = f"commit {short} message", without_dependabot_signoff(message)
    findings = text_findings(kept, where) + host_findings(kept, where, hosts)
    for role, email in (("author", author), ("committer", committer)):
        if email and not role_email_allowed(email, allowed):
            findings.append(Finding("email", f"commit {short} {role}"))
    trees = [parents[0], sha] if parents else ["--root", sha]
    changes = raw_changes(git.output("diff-tree", "-r", "-z", "--no-commit-id", "--raw", "--no-renames", *trees))
    findings += name_findings(changes)
    for change in changes:
        findings += file_findings(change, blob_content(git, change))
    patch = git.text("diff-tree", "-p", "--no-commit-id", *DIFF_OPTIONS, *trees)
    for path, lines in added_lines(patch).items():
        added, where = "\n".join(lines), place(path)
        findings += text_findings(added, where) + host_findings(added, where, hosts)
    return findings


def history_emails(git: Git, start: str | None) -> set[str]:
    if start is None:
        return set()
    listed = git.text("log", "--format=%ae%n%ce", start)
    return {line.strip().lower() for line in listed.splitlines() if line.strip()}


def merge_base_with_default(git: Git, head: str) -> str:
    for branch in DEFAULT_BRANCHES:
        if git.succeeds("rev-parse", "--verify", "--quiet", f"{branch}^{{commit}}"):
            return git.text("merge-base", branch, head).strip()
    raise ScanError("no base commit and no master branch to measure a new branch from")


def resolve_base(git: Git, base: str, head: str) -> str:
    if ZERO_SHA.match(base) or not git.succeeds("cat-file", "-e", f"{base}^{{commit}}"):
        return merge_base_with_default(git, head)
    return base


def unique(findings: list[Finding]) -> list[Finding]:
    return list(dict.fromkeys(findings))


def scan_range(repo: str, base: str, head: str) -> list[Finding]:
    git = Git(repo)
    start = resolve_base(git, base, head)
    hosts = allowed_hosts_at(git, start)
    allowed = history_emails(git, start)
    commits = git.text("rev-list", "--reverse", f"{start}..{head}").split()
    findings: list[Finding] = []
    for sha in commits:
        findings += commit_findings(git, sha, allowed, hosts)
    return unique(findings)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="privacy_scan")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    try:
        findings = scan_range(args.repo, args.base, args.head)
    except ScanError as error:
        print(f"privacy scan could not run: {error}", file=sys.stderr)
        return 2
    for finding in findings:
        print(finding.line())
    if findings:
        print(f"privacy scan: {len(findings)} finding(s); remove them or extend the allowlist with a reviewed reason")
        return 1
    print("privacy scan: clean")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
