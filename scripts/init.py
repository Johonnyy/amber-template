#!/usr/bin/env python3
"""Rename the template into a real app.

This is the degit step: the scaffold ships with placeholder names, and this
rewrites all three of them in one pass so nothing is left half-renamed.

    python scripts/init.py --name finance_agent          # show the diff
    python scripts/init.py --name finance_agent --yes    # apply it

Three tokens change:

===================  ==========================  ==========================
Token                Becomes                     Used for
===================  ==========================  ==========================
``unnamed_agent``    ``finance_agent``           app name, resource URI scheme
``unnamed-agent``    ``finance-agent``           project name, image name
``APP_``             ``FINANCE_AGENT_``          the env prefix
===================  ==========================  ==========================

The name is validated against the same rule `agent-mcp-py` applies when it
builds a server — snake_case, starting with a letter, at most 22 characters,
because the app name is prefixed onto every tool as ``<app>__<tool>`` and has to
fit inside the provider limit of 64. Failing here is much easier to understand
than failing at server construction later.

Running this twice does nothing the second time: the tokens are gone. To rename
again, edit by hand or start from a fresh clone.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: Directories never walked into.
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", "data"}

#: Only these are rewritten. An allowlist rather than a denylist, so a stray
#: binary or a database file can never be corrupted by a blind replace.
SUFFIXES = {".py", ".toml", ".yml", ".yaml", ".md", ".ini", ".mako", ".example", ".cfg"}
NAMES = {"Makefile", "Dockerfile", "Dockerfile.dev", ".env.example", ".gitignore"}

PLACEHOLDER_SNAKE = "unnamed_agent"
PLACEHOLDER_KEBAB = "unnamed-agent"
PLACEHOLDER_PREFIX = "APP_"

MAX_APP_NAME_LEN = 22
NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def validate(name: str) -> None:
    """Raise SystemExit unless `name` is a legal MCP namespace."""
    try:
        # Preferred: the library's own rule, so this can never drift from it.
        from agent_mcp.schema import validate_app_name

        validate_app_name(name)
        return
    except ImportError:
        pass  # Not installed yet — fall back so init works before `pip install`.
    except ValueError as exc:
        sys.exit(f"error: {exc}")

    if not NAME_RE.match(name):
        sys.exit(
            f"error: app name {name!r} must be snake_case: lowercase letters, "
            "digits and underscores, starting with a letter"
        )
    if "__" in name or name.endswith("_"):
        sys.exit(f"error: app name {name!r} must not contain '__' or end with '_'")
    if len(name) > MAX_APP_NAME_LEN:
        sys.exit(
            f"error: app name {name!r} is {len(name)} characters; the limit is "
            f"{MAX_APP_NAME_LEN} so '<app>__<tool>' stays inside the 64-character "
            "provider limit"
        )


def candidates() -> list[Path]:
    """Every text file worth rewriting, sorted for a stable diff order.

    This file is excluded. It holds the placeholder tokens as string constants,
    so rewriting itself would replace them with the new name — leaving a script
    whose "before" and "after" are identical, a docstring claiming
    ``finance_agent`` becomes ``finance_agent``, and a ``MAX_APP_NAME_LEN``
    renamed to ``MAX_FINANCE_AGENT_NAME_LEN`` by the prefix rule.
    """
    me = Path(__file__).resolve()
    found = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.resolve() == me:
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.suffix in SUFFIXES or path.name in NAMES:
            found.append(path)
    return found


def rewrite(text: str, snake: str, kebab: str, prefix: str) -> str:
    return (
        text.replace(PLACEHOLDER_SNAKE, snake)
        .replace(PLACEHOLDER_KEBAB, kebab)
        .replace(PLACEHOLDER_PREFIX, prefix)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Rename the template into a real app.")
    parser.add_argument("--name", required=True, help="snake_case app name, e.g. finance_agent")
    parser.add_argument("--yes", action="store_true", help="apply the changes")
    args = parser.parse_args()

    snake = args.name.strip()
    validate(snake)

    kebab = snake.replace("_", "-")
    prefix = f"{snake.upper()}_"

    changed: list[tuple[Path, str, str]] = []
    for path in candidates():
        try:
            before = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        after = rewrite(before, snake, kebab, prefix)
        if after != before:
            changed.append((path, before, after))

    if not changed:
        print("Nothing to rename — the placeholders are already gone.")
        return 0

    for path, before, after in changed:
        rel = path.relative_to(ROOT).as_posix()
        diff = difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
        sys.stdout.writelines(diff)

    print(f"\n{len(changed)} file(s) would change: {snake} / {kebab} / {prefix}")

    if not args.yes:
        print("Nothing written. Re-run with --yes to apply.")
        return 0

    for path, _, after in changed:
        path.write_text(after, encoding="utf-8")

    print(f"Renamed to {snake}.")
    print("Next:")
    print("  - rm -rf .git && git init")
    print("  - delete the 'Start here' section from README.md; it describes this step")
    print("  - set the image name in docker-compose.prod.yml and the description")
    print("    in pyproject.toml")
    print("  - delete scripts/init.py, which is not rewritten and has no further use")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
