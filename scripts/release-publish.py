"""Create the GitHub Release for a tag as a draft, check that it holds the three attested files, then publish it once.

Why this exists: with GitHub's "immutable releases" setting on, a published release is locked, so no file can be added
to it afterwards (https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases). GitHub's
advice is the order used here: create a draft (a release only the repository's writers can see), attach every file,
then publish. It is right without the setting too: nobody ever sees a release whose wheel is still missing.

    python -I scripts/release-publish.py --repo OWNER/NAME --tag vX.Y.Z --notes FILE --dist DIR --provenance DIR

publish-core.yml runs it on a pushed tag, after the files are built, attested and checked. Stdlib only; it calls the
GitHub CLI (`gh`, authenticated by `GH_TOKEN` in the workflow). In order:

1. Stop when a file or the notes are missing or empty, or when any release, a draft included, exists for the tag.
2. `gh release create --draft` with the wheel, the sdist and the provenance file.
3. Read the draft by its id until its three files are `uploaded` (bounded), and compare the names and the sha256 that
   GitHub reports with the files here.
4. Publish it (one request: `draft=false`), and read it back.

A release that exists is never changed and no file is ever replaced. Until step 4 nothing is public, so after a failure
the draft can be deleted and the job run again (README.md, "If a release stops half-way").

Exit 0 on success, 1 with one line per problem, 2 when the script was called wrongly. It prints no token.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from types import ModuleType


def _guard() -> ModuleType:
    """refuse-published-release.py: how releases are listed and what the three files are called, kept in one place."""
    path = Path(__file__).resolve().parent / "refuse-published-release.py"
    spec = importlib.util.spec_from_file_location("refuse_published_release_shared", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{path} could not be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = _guard()
gh = guard.gh
sleep = time.sleep
# A new draft can take a moment to be listed, and a listed file can still be in state `open` (GitHub's states are
# `uploaded` and `open`). Both waits are bounded: about 30 seconds and about two minutes.
LOOKUP_TRIES, LOOKUP_PAUSE_SECONDS = 10, 3.0
SETTLE_TRIES, SETTLE_PAUSE_SECONDS = 20, 6.0
WORKFLOWS_NOTE = (
    "GitHub answers 403 or 404 when the tagged commit changes .github/workflows/ compared with the default branch and "
    "the token may not change workflows (https://docs.github.com/en/rest/releases/releases)"
)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def left_behind(repo: str, text: str) -> list[str]:
    """What to say after a failure before the publish request: nothing is public, and how to clean up."""
    lines = [
        f"nothing was made public. If a draft is on https://github.com/{repo}/releases, delete it (the tag stays), "
        f"then press Re-run failed jobs ({guard.HALF_WAY})"
    ]
    return [*lines, WORKFLOWS_NOTE] if any(word in text for word in ("403", "404", "workflow")) else lines


def assess(release: dict, expected: dict[str, Path], *, draft: bool) -> tuple[list[str], list[str]]:
    """(problems that may pass with time, problems that will not) for a release that must hold exactly `expected`."""
    waiting: list[str] = []
    wrong: list[str] = []
    if release.get("draft") is not draft:
        wrong.append(f"the release is not {'a draft' if draft else 'public'}")
    assets = {a.get("name"): a for a in release.get("assets") or [] if isinstance(a, dict)}
    wrong += [f"{name} is on the release but is not one of the three files" for name in assets if name not in expected]
    for name, path in expected.items():
        asset = assets.get(name)
        if asset is None:
            waiting.append(f"{name} is not on the release")
            continue
        if asset.get("state") != "uploaded":
            waiting.append(f"{name} is in state {asset.get('state')!r}, not 'uploaded'")
        digest = asset.get("digest")
        if digest and digest != f"sha256:{sha256_of(path)}":
            wrong.append(f"{name} on the release has digest {digest}, not the sha256 of the attested file")
    return waiting, wrong


def get_release(repo: str, release_id: int) -> tuple[dict | None, str]:
    result = gh("api", f"repos/{repo}/releases/{release_id}")
    if result.returncode != 0:
        return None, f"release {release_id} could not be read: {(result.stderr or result.stdout).strip()}"
    try:
        value = json.loads(result.stdout)
    except ValueError as error:
        return None, f"release {release_id} could not be read: {error}"
    return (value, "") if isinstance(value, dict) else (None, f"release {release_id} did not come back as an object")


def find_draft(repo: str, tag: str) -> tuple[int | None, str]:
    """(the id of the one release for `tag`, or why it cannot be used)."""
    reason = f"the draft for {tag} could not be found after it was created"
    for attempt in range(LOOKUP_TRIES):
        if attempt:
            sleep(LOOKUP_PAUSE_SECONDS)
        found, unread = guard.releases_for_tag(repo, tag)
        if unread:
            reason = unread
        elif len(found) > 1:
            return None, f"{len(found)} releases now exist for {tag}; they are left as they are"
        elif found and isinstance(found[0].get("id"), int):
            return found[0]["id"], ""
    return None, reason


def settle(repo: str, release_id: int, expected: dict[str, Path]) -> list[str]:
    """Read the draft until its files are complete. A problem that time cannot fix ends the wait at once."""
    problems: list[str] = []
    for attempt in range(SETTLE_TRIES):
        if attempt:
            sleep(SETTLE_PAUSE_SECONDS)
        release, reason = get_release(repo, release_id)
        if release is None:
            problems = [reason]
            continue
        problems, wrong = assess(release, expected, draft=True)
        if wrong:
            return wrong
        if not problems:
            return []
    return problems


def publish(repo: str, tag: str, notes: Path, dist: Path, provenance: Path) -> list[str]:
    """The problems found; an empty list means the release is public and complete."""
    expected = {name: (provenance if name.endswith(".jsonl") else dist) / name for name in guard.expected_names(tag)}
    missing = [str(p) for p in (notes, *expected.values()) if not p.is_file() or p.stat().st_size == 0]
    if missing:
        return [f"missing or empty, nothing was published: {', '.join(missing)}"]
    found, reason = guard.releases_for_tag(repo, tag)
    if reason:
        return [f"{reason}; nothing was published"]
    if found:
        return [f"a release (or a draft) already exists for {tag}; nothing was changed ({guard.HALF_WAY})"]

    created = gh(
        "release", "create", tag, "--repo", repo, "--draft", "--verify-tag", "--title", tag,
        "--notes-file", str(notes), *map(str, expected.values()),
    )  # fmt: skip
    if created.returncode != 0:
        text = (created.stderr or created.stdout).strip()
        return [f"the draft for {tag} could not be created: {text}", *left_behind(repo, text)]
    release_id, reason = find_draft(repo, tag)
    if release_id is None:
        return [reason, *left_behind(repo, reason)]
    problems = settle(repo, release_id, expected)
    if problems:
        return [*problems, *left_behind(repo, " ".join(problems))]

    made = gh("api", "--method", "PATCH", f"repos/{repo}/releases/{release_id}", "-F", "draft=false")
    # The answer to the request can be lost after GitHub acted on it, so what counts is what the release says now.
    final, reason = get_release(repo, release_id)
    if final is None:
        return [f"{reason}; the publish request was sent: look at https://github.com/{repo}/releases before a re-run"]
    if final.get("draft") is True:
        text = (made.stderr or made.stdout).strip()
        return [f"the draft for {tag} could not be published: {text}", *left_behind(repo, text)]
    waiting, wrong = assess(final, expected, draft=False)
    if waiting or wrong:
        return [*wrong, *waiting, "the release is public but does not match: look at the release page now"]
    print(f"release {tag} is public with {', '.join(expected)}")
    unproven = [a["name"] for a in final["assets"] if not a.get("digest")]
    if unproven:
        print(f"notice: GitHub reported no sha256 for {', '.join(unproven)}, so only the names were compared")
    return []


def report(problems: list[str]) -> None:
    for problem in problems:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error::{problem}")
        print(f"ERROR: {problem}", file=sys.stderr)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if problems and summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("### The release step stopped\n\n" + "".join(f"- {p}\n" for p in problems) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--tag", required=True, help="the tag being released, for example v0.1.0")
    parser.add_argument("--notes", type=Path, required=True, help="the release notes file")
    parser.add_argument("--dist", type=Path, required=True, help="the directory holding the wheel and the sdist")
    parser.add_argument("--provenance", type=Path, required=True, help="the directory holding the provenance file")
    args = parser.parse_args(argv)
    if not guard.TAG.fullmatch(args.tag) or not guard.REPO.fullmatch(args.repo):
        report([f"expected --repo OWNER/NAME and --tag vMAJOR.MINOR.PATCH (got '{args.repo}', '{args.tag}')"])
        return 2
    problems = publish(args.repo, args.tag, args.notes, args.dist, args.provenance)
    report(problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
