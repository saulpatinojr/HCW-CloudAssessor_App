"""Create the GitHub Release for a tag as a draft, check that it holds the three attested files, then publish it once.

Why this exists: with GitHub's "immutable releases" setting on, a published release is locked, so no file can be added
to it afterwards (https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases). GitHub's
advice is the order used here: create a draft (a release only the repository's writers can see), attach every file,
then publish. It is right without the setting too: nobody ever sees a release whose wheel is still missing.

    python -I scripts/release-publish.py --repo OWNER/NAME --tag vX.Y.Z --commit SHA \
        --notes FILE --dist DIR --provenance DIR

publish-core.yml runs it on a pushed tag, after the files are built, attested and checked. Stdlib only; it calls the
GitHub CLI (`gh`, authenticated by `GH_TOKEN` in the workflow). In order:

1. Stop when a file or the notes are missing or empty, or when any release, a draft included, exists for the tag.
2. `gh release create --draft` with the wheel, the sdist and the provenance file.
3. Read the draft by its id until its three files are `uploaded` and GitHub reports a sha256 for each (bounded), and
   compare the tag, the names and the sha256 with what is here. A draft without a sha256 is not published.
4. Check that the tag still points at the commit this job built (`--commit`).
5. Publish it (one request: `draft=false`), and read it back until it is public (bounded).

A release that exists is never changed and no file is ever replaced. The script makes nothing public before step 5, so
after a failure the draft can be deleted and the job run again (README.md, "If a release stops half-way"). But a person
can publish the draft by hand while the script waits, and after the request of step 5 the release may be public whatever
the answer was. So once the draft was asked for, no message says that nothing is public.

Exit 0 on success, 1 with one line per problem, 2 when the script was called wrongly. It prints no token.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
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
    "a possible cause of the 403 or 404: GitHub gives it when the commit in the release's target_commitish field (the "
    "newest commit on the default branch when that is not set) changes .github/workflows/ compared with the default "
    "branch, because this job's token may not change workflows (https://docs.github.com/en/rest/releases/releases)"
)
COMMIT = re.compile(r"[0-9a-f]{40}")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def possible_cause(text: str) -> list[str]:
    return [WORKFLOWS_NOTE] if re.search(r"\bHTTP 40[34]\b", text) else []


def left_behind(repo: str, text: str) -> list[str]:
    """What to say after a failure before our publish request. Never that nothing is public: a person can publish the
    draft by hand while this waits, and a published release must not be deleted."""
    return [
        "this job sent no publish request, but if someone pressed Publish on the draft meanwhile, the release may be "
        f"public. Look at https://github.com/{repo}/releases now. No entry for the tag: nothing to delete. Marked "
        "Draft: delete that entry (the tag stays), then press Re-run failed jobs. Not marked Draft: it is published; "
        f"leave it as it is and never delete it ({guard.HALF_WAY})",
        *possible_cause(text),
    ]


def after_the_request(repo: str, text: str) -> list[str]:
    """What to say after a failure once the publish request was sent: the release may be public, so take care."""
    return [
        f"the publish request was sent, so the release may be public. Look at https://github.com/{repo}/releases now. "
        "Marked Draft: delete that entry (the tag stays), then press Re-run failed jobs. Not marked Draft: it is "
        f"published; leave it as it is and never delete it ({guard.HALF_WAY})",
        *possible_cause(text),
    ]


def assess(release: dict, tag: str, expected: dict[str, Path], *, draft: bool) -> tuple[list[str], list[str]]:
    """(problems that may pass with time, problems that will not) for a release that must hold exactly `expected`."""
    waiting: list[str] = []
    wrong: list[str] = []
    if release.get("tag_name") != tag:
        wrong.append(f"the release is for the tag {release.get('tag_name')!r}, not {tag!r}")
    if release.get("draft") is not draft:
        # An answer can be a moment old: a release just published may still be shown as the draft it was.
        (wrong if draft else waiting).append(f"the release is not {'a draft' if draft else 'shown as public'}")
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
        if not digest:
            waiting.append(f"GitHub reports no sha256 for {name}, so it cannot be compared with the attested file")
        elif digest != f"sha256:{sha256_of(path)}":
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


def tag_problems(repo: str, tag: str, commit: str) -> list[str]:
    """Why `tag` cannot be shown to point at `commit`; empty when it does. An annotated tag is followed."""
    path = f"repos/{repo}/git/ref/tags/{tag}"
    for _ in range(2):
        result = gh("api", path)
        try:
            target = json.loads(result.stdout)["object"] if result.returncode == 0 else {}
            kind, sha = target.get("type"), target.get("sha")
        except ValueError, KeyError, TypeError, AttributeError:
            kind, sha = None, None
        if kind != "tag":
            break
        path = f"repos/{repo}/git/tags/{sha}"
    if kind != "commit":
        detail = (result.stderr or "the answer is not a commit").strip()
        return [f"the commit of the tag {tag} could not be read: {detail}"]
    return [] if sha == commit else [f"the tag {tag} now points at {sha}, not at {commit}, which this job built"]


def settle(repo: str, tag: str, release_id: int, expected: dict[str, Path], *, draft: bool) -> list[str]:
    """Read the release until it is as it must be. A problem that time cannot fix ends the wait at once."""
    problems: list[str] = []
    for attempt in range(SETTLE_TRIES):
        if attempt:
            sleep(SETTLE_PAUSE_SECONDS)
        release, reason = get_release(repo, release_id)
        if release is None:
            problems = [reason]
            continue
        problems, wrong = assess(release, tag, expected, draft=draft)
        if wrong:
            return wrong
        if not problems:
            return []
    return problems


def publish(repo: str, tag: str, commit: str, notes: Path, dist: Path, provenance: Path) -> list[str]:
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
    problems = settle(repo, tag, release_id, expected, draft=True) or tag_problems(repo, tag, commit)
    if problems:
        return [*problems, *left_behind(repo, " ".join(problems))]

    made = gh("api", "--method", "PATCH", f"repos/{repo}/releases/{release_id}", "-F", "draft=false")
    # The answer can be lost after GitHub acted on the request, and a read can be a moment old. So what counts is what
    # the release says within the same bounded wait, and from here on nothing may say that nothing was made public.
    problems = settle(repo, tag, release_id, expected, draft=False)
    if problems:
        text = (made.stderr or made.stdout).strip() if made.returncode != 0 else ""
        refused = [f"GitHub's answer to the publish request: {text or 'none'}"] if made.returncode != 0 else []
        return [
            f"{tag} could not be shown to be published: {problems[0]}",
            *problems[1:],
            *refused,
            *after_the_request(repo, text),
        ]
    print(f"release {tag} is public with {', '.join(expected)}")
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
    parser.add_argument("--commit", required=True, help="the commit the tag must point at, 40 hex digits")
    parser.add_argument("--notes", type=Path, required=True, help="the release notes file")
    parser.add_argument("--dist", type=Path, required=True, help="the directory holding the wheel and the sdist")
    parser.add_argument("--provenance", type=Path, required=True, help="the directory holding the provenance file")
    args = parser.parse_args(argv)
    if not (guard.TAG.fullmatch(args.tag) and guard.REPO.fullmatch(args.repo) and COMMIT.fullmatch(args.commit)):
        got = f"'{args.repo}', '{args.tag}', '{args.commit}'"
        report([f"expected --repo OWNER/NAME, --tag vMAJOR.MINOR.PATCH and --commit with 40 hex digits (got {got})"])
        return 2
    problems = publish(args.repo, args.tag, args.commit, args.notes, args.dist, args.provenance)
    report(problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
