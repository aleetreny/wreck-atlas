"""Offline pre-push checks. Report counts only, never matching strings or credentials."""

from pathlib import Path
import re
import subprocess

EXPECTED = b"https://github.com/aleetreny/wreck-atlas.git"
BLOCKED = set(
    ".parquet .pmtiles .duckdb .tif .tiff .pt .pth .safetensors .npy .npz .zip .tar .tar.gz .bag .gpkg .onnx .ckpt .pem .p12".split()
)
PATTERNS = [
    rb"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----",
    rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{36,})",
    rb"\b(?:AKIA|ASIA)[A-Z\d]{16}\b",
    rb"\b(?:sk-[A-Za-z0-9_-]{25,}|hf_[A-Za-z0-9]{30,}|xox[baprs]-[A-Za-z0-9-]{20,})",
    rb"(?i)https?://[^\s/@:]+:[^\s/@]{4,}@",
    rb"(?i)authorization:\s*(?:bearer|basic)\s+[\w+/=.-]{15,}",
    rb"(?i)(?:api_key|access_token|token_secret|password|secret_key)\s*[:=]\s*[\"'][\w+=./-]{15,}[\"']",
    rb"(?i)[?&](?:x-amz-signature|x-goog-signature|access_token)=[a-z0-9._-]{14,}",
    rb"\b(?:ak|as)-[A-Za-z\d]{24,}\b",
]
SCANNERS = tuple(map(re.compile, PATTERNS))
# Deliberately invalid URL in the Rijkswaterstaat authentication-rejection test.
TEST_URL = b"https://" + b"user:pass@" + b"downloads.rijkswaterstaatdata.nl/x.tif"


def suspicious(data):
    return any(rule.search(data) for rule in SCANNERS)


def git(*args, payload=None):
    return subprocess.run(
        ["git", *args],
        input=payload,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout


def forbidden(file):
    path = Path(file.lower())
    return (
        bool({"data", "_local", "restricted"} & set(path.parts))
        or any(
            (s == ".env" or s.startswith(".env.")) and s != ".env.example"
            for s in path.parts
        )
        or path.name.endswith(tuple(BLOCKED))
    )


def audit():
    if any(
        git("remote", "get-url", *mode, "--all", "origin").strip() != EXPECTED
        for mode in ((), ("--push",))
    ) or suspicious(Path(".git/config").read_bytes()):
        raise ValueError("Unexpected remote configuration")
    tracked = git("ls-files", "--stage", "-z").split(b"\0")
    trees = [tracked]
    for commit in git("rev-list", "c3c96b0..HEAD").splitlines():
        trees.append(git("ls-tree", "-r", "-z", commit.decode()).split(b"\0"))
    objects = set()
    for tree in trees:
        for row in tree:
            if row:
                meta, name = row.split(b"\t", 1)
                mode, middle, last = meta.split()
                if forbidden(name.decode()) or mode not in (b"100644", b"100755"):
                    raise ValueError("Unsafe tracked file")
                objects.add(last if middle == b"blob" else middle)
    batch = b"".join(oid + b"\n" for oid in sorted(objects))
    sizes = [
        int(x.split()[-1])
        for x in git("cat-file", "--batch-check", payload=batch).splitlines()
    ]
    if max(sizes) > 5_000_000:
        raise ValueError("Oversized file")
    for content in (
        git("cat-file", "--batch", payload=batch),
        git("log", "--format=%B", "c3c96b0..HEAD"),
    ):
        if suspicious(content.replace(TEST_URL, b"")):
            raise ValueError("Potential credential. Inspect privately before pushing.")
    git("diff", "--check", "c3c96b0")
    git("diff", "--cached", "--check")
    print(
        "Files",
        len(tracked) - 1,
        "blobs",
        len(objects),
        "max bytes",
        max(sizes),
        "rule matches 0",
    )


if __name__ == "__main__":
    audit()
