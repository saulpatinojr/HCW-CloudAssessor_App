"""Refuse to go on when a GitHub Release, a draft included, already exists for a version.

Why this exists: a published version must never change. publish-core.yml builds the engine wheel and the sdist and
publishes them, with their provenance file, on the GitHub Release for the tag. Nothing checks that a second build of
the same commit is the same file byte for byte, and the lab edition pins the wheel by its sha256. "Re-run jobs" on an
old release run keeps the tag, so without this check it would build the version again and attach it a second time.
With it, the re-run stops here, before anything is built, attested or attached, and changes nothing.

How it asks: one question to GitHub through the GitHub CLI (`gh`, authenticated by `GH_TOKEN` in the workflow), "which
releases, drafts included, does this repository have?". Stdlib only; run it with `python -I`.

    python -I scripts/refuse-published-release.py --repo OWNER/NAME --tag vX.Y.Z     (a pushed tag)
    python -I scripts/refuse-published-release.py --repo OWNER/NAME --rehearse       (the dry run on main)

`--rehearse` takes the tag to be `v` + the engine's version, as scripts/check-release-version.py does, so the dry run
before a tag asks the same question the tag will ask.

* No release for the tag yet: exit 0, the run may go on (scripts/release-publish.py creates it, as a draft, at the end).
* A draft, whatever it holds: exit 1. An earlier run stopped before it published. Only the repository's writers can see
  a draft, so nothing can have pinned its files: the message says to delete it and run the job again.
* A public release with all three files: exit 1, "this version is already published; nothing was changed".
* A public release without all three (one made by hand, or before drafts were used): exit 1. A re-run cannot finish it,
  because the files it would build are not known to be the files that are attached. The message says which files are
  there and that the way on is the next patch version (README.md, "If a release stops half-way").
* More than one release for the tag (a draft beside the public one, or two drafts): exit 1. The message says to delete
  only an entry marked Draft, and not to run the job again when one of them is already public.
* The question could not be asked or the answer could not be read: exit 1. Not being able to tell is NOT read as "not
  published": the script fails closed, and the job can simply be run again.

Exit 2 means the script was called wrongly. It prints no token.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess  # nosec B404 - only runs gh, with a fixed argument list and no shell
import sys
import tomllib
from pathlib import Path

TAG = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+$")
ENGINE_PYPROJECT = "packages/cloud-assessor-core/pyproject.toml"
GH_TIMEOUT_SECONDS = 120.0
HALF_WAY = 'README.md, "If a release stops half-way"'


def gh(*args: str) -> subprocess.CompletedProcess[str]:
    """Run gh; a call that hangs or cannot start is reported as a failure, which the caller reads as "cannot tell"."""
    try:
        return subprocess.run(  # nosec B603 B607 - gh by name, arguments are a fixed list, no shell
            ["gh", *args], capture_output=True, text=True, check=False, timeout=GH_TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            ["gh", *args], 124, "", f"gh did not answer within {GH_TIMEOUT_SECONDS:.0f} seconds"
        )
    except OSError as error:
        return subprocess.CompletedProcess(["gh", *args], 127, "", f"gh could not be started: {error}")


def expected_names(tag: str) -> list[str]:
    """The three files publish-core.yml attaches for `tag`, in the order it attaches them."""
    version = tag.removeprefix("v")
    return [
        f"cloud_assessor_core-{version}-py3-none-any.whl",
        f"cloud_assessor_core-{version}.tar.gz",
        f"cloud_assessor_core-{version}.intoto.jsonl",
    ]


def decode_json_values(text: str) -> list[object]:
    """Every JSON value in `text`: `gh api --paginate` prints one array per page, back to back."""
    decoder = json.JSONDecoder()
    values: list[object] = []
    position = 0
    while position < len(text):
        if text[position].isspace():
            position += 1
            continue
        value, position = decoder.raw_decode(text, position)
        values.append(value)
    return values


def releases_for_tag(repo: str, tag: str) -> tuple[list[dict], str | None]:
    """(the releases, drafts included, whose tag is `tag`, or the reason they could not be listed)."""
    result = gh("api", "--paginate", f"repos/{repo}/releases?per_page=100")
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        return [], f"the releases of {repo} could not be listed: {detail[-1] if detail else 'gh failed'}"
    try:
        pages = decode_json_values(result.stdout)
    except ValueError as error:
        return [], f"the list of releases of {repo} could not be read: {error}"
    # An answer that is not a list of releases (an error object, an empty answer) is not "no release".
    if not pages or not all(isinstance(page, list) and all(isinstance(r, dict) for r in page) for page in pages):
        return [], f"the list of releases of {repo} did not come back as a list of releases"
    return [r for page in pages for r in page if r.get("tag_name") == tag], None


def attached(release: dict) -> list[str] | None:
    """The names of the files on `release`, whatever their upload state, or None when they cannot be read."""
    assets = release.get("assets")
    if not isinstance(assets, list):
        return None
    names = [asset.get("name") if isinstance(asset, dict) else None for asset in assets]
    return None if any(not isinstance(name, str) for name in names) else names


def check(repo: str, tag: str) -> tuple[int, str]:
    """(0 and why the run may go on, or 1 and why it may not)."""
    found, reason = releases_for_tag(repo, tag)
    if reason:
        return 1, cannot_tell(tag, reason)
    if not found:
        return 0, f"ok: {tag} has no release yet, so none of its files is attached"
    if len(found) > 1:
        # Only `draft: true` is a draft; anything else is taken to be public, which is the reading that deletes nothing.
        if all(release.get("draft") is True for release in found):
            then = (
                "All of them are marked Draft now. Once every one is deleted and no entry for the tag is left, run the "
                "job again. If one is no longer marked Draft when you look, do not run the job again"
            )
        else:
            then = (
                "One of them is already public, so do not run the job again, not even after deleting a draft: a "
                "published version is never built a second time. If the public release is not complete, release the "
                "next patch version"
            )
        return 1, (
            f"{len(found)} releases exist for {tag}. Nothing was built, attested or attached. Open "
            f"https://github.com/{repo}/releases and delete only an entry marked Draft (the tag stays). Never delete "
            "an entry that is not marked Draft: it is published, and the tag of a deleted published release can never "
            f"be used for a release again. {then} ({HALF_WAY})."
        )
    if found[0].get("draft") is True:
        return 1, (
            f"an unfinished draft release exists for {tag}; nothing was changed. An earlier run stopped before it "
            "published the release. Only people who can write to this repository can see a draft, so nobody can have "
            f"used its files. Delete the draft on https://github.com/{repo}/releases (the tag stays), then press "
            f"Re-run failed jobs ({HALF_WAY})."
        )
    names = attached(found[0])
    if names is None:
        return 1, cannot_tell(tag, f"the files of the release for {tag} could not be read")
    expected = expected_names(tag)
    present = [name for name in expected if name in names]
    missing = [name for name in expected if name not in names]
    if not missing:
        return 1, (
            f"this version is already published; nothing was changed. The release for {tag} already holds "
            f"{', '.join(present)}, and a file on a release is never replaced: the lab edition pins the wheel by its "
            "sha256, and nothing checks that a second build is the same file byte for byte. If this is a re-run of a "
            "release that finished, there is nothing left to do; if a change is needed, release the next version."
        )
    held = ", ".join(present) or "none of the files"
    return 1, (
        f"the release for {tag} stopped half-way; nothing was changed. It already holds {held} but not "
        f"{', '.join(missing)}. A re-run cannot finish it: it would build new files, and a file on a release is never "
        "replaced. The files that are there stay as they are. To get a complete release, release the next patch "
        f"version ({HALF_WAY})."
    )


def cannot_tell(tag: str, reason: str) -> str:
    return (
        f"could not tell whether {tag} is already published ({reason}). Nothing was built, attested or attached. "
        "This is treated as a failure on purpose; run the job again."
    )


def rehearsed_tag(root: Path) -> tuple[str | None, str | None]:
    """(`v` + the engine's version, or the reason it could not be read)."""
    path = root / ENGINE_PYPROJECT
    try:
        version = tomllib.loads(path.read_text(encoding="utf-8"))["project"]["version"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        return None, f"the version in {ENGINE_PYPROJECT} could not be read: {error}"
    return f"v{version}", None


def report(code: int, message: str) -> None:
    if code == 0:
        print(message)
        return
    github = os.environ.get("GITHUB_ACTIONS") == "true"
    if github:
        print(f"::error::{message}")
    print(f"ERROR: {message}", file=sys.stderr)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"### The release was not touched\n\n{message}\n\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--tag", help="the tag being released, for example v0.1.0")
    which.add_argument("--rehearse", action="store_true", help="the dry run: the tag is v + the engine's version")
    args = parser.parse_args(argv)
    tag, reason = rehearsed_tag(args.root) if args.rehearse else (args.tag, None)
    problems = [reason] if reason else []
    if tag is not None and not TAG.fullmatch(tag):
        problems.append(f"refuse-published-release.py expects a vMAJOR.MINOR.PATCH tag (got '{tag}')")
    if not REPO.fullmatch(args.repo):
        problems.append(f"refuse-published-release.py expects --repo OWNER/NAME (got '{args.repo}')")
    if problems:
        for problem in problems:
            report(2, problem)
        return 2
    code, message = check(args.repo, tag)
    report(code, message)
    return code


if __name__ == "__main__":
    sys.exit(main())
