#!/usr/bin/env python3
"""Load approved A1OS secrets without evaluating a shell environment file."""
from __future__ import annotations

import argparse
import os
import re
import stat
import sys
from pathlib import Path


ALLOWED_KEYS = {"A1OS_EXECUTE_SECRET", "A1OS_RECONCILER_APPROVAL_TOKEN"}
_KEY_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]*$")
_UNQUOTED_FORBIDDEN = set(" \t\r\n\\\"'`$;|&()<>\x00")


class SecretConfigError(ValueError):
    """Raised with a value-free message when secret configuration is unsafe."""


def _validate_storage(path: Path) -> None:
    if path.parent.is_symlink():
        raise SecretConfigError("secret parent directory must not be a symlink")
    try:
        file_info = path.lstat()
        directory_info = path.parent.stat()
    except OSError as exc:
        raise SecretConfigError("secret file or parent directory is unavailable") from exc
    if not stat.S_ISREG(file_info.st_mode):
        raise SecretConfigError("secret path must be a regular non-symlink file")
    if stat.S_IMODE(file_info.st_mode) & 0o077:
        raise SecretConfigError("secret file permissions expose group or other access")
    if not stat.S_ISDIR(directory_info.st_mode):
        raise SecretConfigError("secret parent path must be a directory")
    if stat.S_IMODE(directory_info.st_mode) & 0o077:
        raise SecretConfigError("secret directory permissions expose group or other access")
    if file_info.st_uid != directory_info.st_uid:
        raise SecretConfigError("secret file and parent directory have different owners")


def _parse_value(raw: str) -> str:
    if not raw:
        raise SecretConfigError("secret value is empty")
    if raw[0] in "'\"":
        quote = raw[0]
        if len(raw) < 2 or raw[-1] != quote:
            raise SecretConfigError("secret quoting is malformed")
        value = raw[1:-1]
        if not value or quote in value or "\r" in value or "\n" in value:
            raise SecretConfigError("secret quoting is malformed")
        if quote == '"' and any(char in value for char in "\\$`"):
            raise SecretConfigError("double-quoted shell expansion is not allowed")
        return value
    if any(char in _UNQUOTED_FORBIDDEN for char in raw):
        raise SecretConfigError("unquoted secret contains shell syntax or whitespace")
    return raw


def load_secret_file(path: str | Path, key: str) -> str:
    """Return one allow-listed value after strict, non-evaluating validation."""
    if key not in ALLOWED_KEYS or not _KEY_PATTERN.fullmatch(key):
        raise SecretConfigError("secret key is not allow-listed")
    secret_path = Path(path).expanduser()
    _validate_storage(secret_path)
    try:
        content = secret_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise SecretConfigError("secret file cannot be read as UTF-8") from exc

    found: str | None = None
    for source_line in content.splitlines():
        line = source_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        name, separator, raw = line.partition("=")
        if not separator or name != key:
            raise SecretConfigError("secret file contains an unsupported entry")
        if found is not None:
            raise SecretConfigError("secret file contains duplicate key entries")
        found = _parse_value(raw.strip())

    if found is None:
        raise SecretConfigError("required secret key is missing")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True, type=Path)
    parser.add_argument("--key", required=True, choices=sorted(ALLOWED_KEYS))
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--exec", dest="command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        secret = load_secret_file(args.file, args.key)
    except SecretConfigError as exc:
        print(f"A1OS secret configuration: FAIL: {exc}", file=sys.stderr)
        return 1

    if args.check:
        print("A1OS secret configuration: VALID")
        return 0

    command = args.command or []
    if command and command[0] == "--":
        command = command[1:]
    if not command or not command[0]:
        print("A1OS secret execution: FAIL: command is required", file=sys.stderr)
        return 2
    environment = os.environ.copy()
    environment[args.key] = secret
    os.execvpe(command[0], command, environment)
    return 127


if __name__ == "__main__":
    raise SystemExit(main())
