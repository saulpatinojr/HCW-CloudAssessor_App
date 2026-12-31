"""scripts/release-publish.py: the one step that makes a GitHub Release, as a draft first and public last.

A published release may be locked for good (GitHub's immutable releases setting), so one that goes public with a file
missing cannot be repaired. `gh` is replaced by a small fake of the parts of GitHub the script uses, so every path runs
without a network. The fake shows what the script does with an answer, not how GitHub behaves."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "release-publish.py"
REPO = "owner/repo"
TAG = "v1.2.3"
WHEEL = "cloud_assessor_core-1.2.3-py3-none-any.whl"
SDIST = "cloud_assessor_core-1.2.3.tar.gz"
PROVENANCE = "cloud_assessor_core-1.2.3.intoto.jsonl"
THREE = [WHEEL, SDIST, PROVENANCE]
COMMIT = "a" * 40
TAG_OBJECT = "b" * 40


def _load():
    spec = importlib.util.spec_from_file_location("release_publish", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rp = _load()


class Done:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = ""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


class FakeGitHub:
    """The parts of `gh` that release-publish.py uses, with a switch for each way GitHub can disappoint."""

    def __init__(self, **options):
        self.calls: list[tuple[str, ...]] = []
        self.releases: list[dict] = options.pop("releases", [])
        self.drop = options.pop("drop", None)  # a file that does not arrive
        self.stray = options.pop("stray", None)  # a file nobody asked for
        self.digest = options.pop("digest", "right")  # "right", "wrong" or None (GitHub reports none)
        self.twice = options.pop("twice", False)  # a second release for the tag appears beside the draft
        self.create_error = options.pop("create_error", None)
        self.partial_draft = options.pop("partial_draft", False)  # the failed create leaves a draft with one file
        self.annotated = options.pop("annotated", True)  # the tag is an object of its own that names the commit
        self.points_at = options.pop("points_at", COMMIT)
        self.tag_read_fails = options.pop("tag_read_fails", False)
        self.shown_tag = options.pop("shown_tag", {})  # {is it a draft: the tag name a read by id shows}
        self.stale_reads = options.pop("stale_reads", 0)  # reads after the publish request that still show the draft
        self.list_fails = options.pop("list_fails", False)
        self.hidden_lists = options.pop("hidden_lists", 0)  # listings that do not show the new draft yet
        self.open_reads = options.pop("open_reads", 0)  # reads by id that show every file in state `open`
        self.failed_reads = options.pop("failed_reads", 0)  # reads of the draft by id that fail
        self.patch_error = options.pop("patch_error", None)
        self.patch_works = options.pop("patch_works", self.patch_error is None)  # what GitHub did, whatever it said
        self.by_hand = options.pop("by_hand", False)  # a person presses Publish on the draft while the script waits
        self.final_read_fails = options.pop("final_read_fails", False)
        assert not options, options

    def __call__(self, *args: str) -> Done:
        self.calls.append(args)
        if args[:2] == ("api", "--paginate"):
            if self.list_fails:
                return Done(1, stderr="HTTP 500")
            if self.hidden_lists > 0 and "create" in self.verbs():
                self.hidden_lists -= 1
                return Done(0, "[]")
            return Done(0, json.dumps(self.releases))
        if args[:2] == ("release", "create"):
            return self.create(args)
        if args[:3] == ("api", "--method", "PATCH"):
            assert args[4:] == ("-F", "draft=false")
            if self.patch_works:
                self.by_id(args[3])["draft"] = False
            return Done(1, stderr=self.patch_error) if self.patch_error else Done(0, "{}")
        if args[0] == "api" and "/git/" in args[1]:
            if self.tag_read_fails:
                return Done(1, "{}", "gh: Not Found (HTTP 404)")
            direct = args[1] == f"repos/{REPO}/git/tags/{TAG_OBJECT}" or not self.annotated
            assert direct or args[1] == f"repos/{REPO}/git/ref/tags/{TAG}"
            target = {"type": "commit", "sha": self.points_at} if direct else {"type": "tag", "sha": TAG_OBJECT}
            return Done(0, json.dumps({"object": target}))
        if args[0] == "api" and len(args) == 2:
            return self.read(self.by_id(args[1]))
        raise AssertionError(f"unexpected gh call: {args}")

    def by_id(self, path: str) -> dict:
        return next(r for r in self.releases if path == f"repos/{REPO}/releases/{r['id']}")

    def create(self, args: tuple[str, ...]) -> Done:
        if self.create_error:
            if self.partial_draft:
                one = [{"name": WHEEL, "state": "open"}]
                self.releases.append({"id": 77, "tag_name": args[2], "draft": not self.by_hand, "assets": one})
            return Done(1, stderr=self.create_error)
        assets = []
        for path in map(Path, args[args.index("--notes-file") + 2 :]):
            if path.name != self.drop:
                right = hashlib.sha256(path.read_bytes()).hexdigest()
                asset = {"name": path.name, "state": "uploaded"}
                if self.digest:
                    asset["digest"] = f"sha256:{right if self.digest == 'right' else '0' * 64}"
                assets.append(asset)
        if self.stray:
            assets.append({"name": self.stray, "state": "uploaded"})
        self.releases.append(
            {"id": 77, "tag_name": args[2], "draft": "--draft" in args and not self.by_hand, "assets": assets}
        )
        if self.twice:
            self.releases.append({"id": 78, "tag_name": args[2], "draft": True, "assets": []})
        return Done(0)

    def read(self, found: dict) -> Done:
        if self.final_read_fails and "PATCH" in self.verbs():
            return Done(1, stderr="HTTP 502")
        if self.failed_reads > 0:
            self.failed_reads -= 1
            return Done(1, stderr="HTTP 502")
        if self.open_reads > 0:
            self.open_reads -= 1
            found = dict(found, assets=[dict(a, state="open") for a in found["assets"]])
        if self.stale_reads > 0 and "PATCH" in self.verbs():
            self.stale_reads -= 1
            found = dict(found, draft=True)
        return Done(0, json.dumps(dict(found, tag_name=self.shown_tag.get(found["draft"], found["tag_name"]))))

    def verbs(self) -> list[str]:
        names = {("api", "--paginate"): "list", ("release", "create"): "create", ("api", "--method"): "PATCH"}
        return ["tag" if "/git/" in call[1] else names.get(call[:2], "get") for call in self.calls]


@pytest.fixture
def files(tmp_path):
    (tmp_path / "dist").mkdir()
    (tmp_path / "provenance").mkdir()
    (tmp_path / "dist" / WHEEL).write_bytes(b"wheel bytes")
    (tmp_path / "dist" / SDIST).write_bytes(b"sdist bytes")
    (tmp_path / "provenance" / PROVENANCE).write_text("{}\n", encoding="utf-8")
    (tmp_path / "release-notes.md").write_text("### Added\n\n- Something.\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def run(files, monkeypatch, capsys):
    """run(**options) -> (exit code, what it printed, the fake): the whole command, as the workflow calls it."""
    waits: list[float] = []
    monkeypatch.setattr(rp, "sleep", waits.append)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    def go(tag: str = TAG, repo: str = REPO, commit: str = COMMIT, **options):
        fake = FakeGitHub(**options)
        fake.waits = waits
        monkeypatch.setattr(rp, "gh", fake)
        monkeypatch.setattr(rp.guard, "gh", fake)
        notes, dist, provenance = files / "release-notes.md", files / "dist", files / "provenance"
        where = ["--notes", str(notes), "--dist", str(dist), "--provenance", str(provenance)]
        code = rp.main(["--repo", repo, "--tag", tag, "--commit", commit, *where])
        out, err = capsys.readouterr()
        return code, out + err, fake

    return go


def test_the_release_is_a_draft_with_every_file_then_checked_then_published_once(run):
    code, said, fake = run()
    assert code == 0 and f"release {TAG} is public with {', '.join(THREE)}" in said
    assert fake.verbs() == ["list", "create", "list", "get", "tag", "tag", "PATCH", "get"]
    (create,) = [call for call in fake.calls if call[:2] == ("release", "create")]
    assert create[2] == TAG and "--draft" in create and "--verify-tag" in create and "--clobber" not in create
    assert [Path(a).name for a in create[create.index("--notes-file") + 1 :]] == ["release-notes.md", *THREE]
    assert fake.releases[0]["draft"] is False and fake.waits == []


@pytest.mark.parametrize("draft", [True, False])
def test_a_release_that_exists_is_never_touched(run, draft):
    code, said, fake = run(releases=[{"id": 5, "tag_name": TAG, "draft": draft, "assets": []}])
    assert code == 1 and f"already exists for {TAG}; nothing was changed" in said
    assert fake.verbs() == ["list"]


def test_a_release_for_another_tag_is_no_obstacle(run):
    code, _, fake = run(releases=[{"id": 5, "tag_name": "v1.2.2", "draft": False, "assets": []}])
    assert code == 0 and fake.releases[0]["assets"] == []


@pytest.mark.parametrize("name", ["dist/" + WHEEL, "dist/" + SDIST, "provenance/" + PROVENANCE, "release-notes.md"])
@pytest.mark.parametrize("empty", [True, False])
def test_nothing_is_asked_or_created_when_a_file_is_missing_or_empty(files, run, name, empty):
    (files / name).write_bytes(b"") if empty else (files / name).unlink()
    code, said, fake = run()
    assert code == 1 and "missing or empty, nothing was published" in said and Path(name).name in said
    assert fake.calls == []


def test_files_of_another_version_than_the_tag_publish_nothing(run):
    code, said, fake = run(tag="v1.2.4")
    assert code == 1 and "cloud_assessor_core-1.2.4" in said and fake.calls == []


def test_a_listing_that_fails_stops_before_anything_is_created(run):
    code, said, fake = run(list_fails=True)
    assert code == 1 and "nothing was published" in said and fake.verbs() == ["list"]


@pytest.mark.parametrize("error", ["HTTP 422: tag does not exist", "HTTP 403: Resource not accessible by integration"])
def test_a_draft_that_cannot_be_created_leaves_nothing_public_and_says_what_to_do(run, error):
    code, said, fake = run(create_error=error)
    assert code == 1 and error in said and "PATCH" not in fake.verbs()
    assert no_request_was_sent(said) and "No entry for the tag: nothing to delete" in said
    assert (rp.WORKFLOWS_NOTE in said) is ("403" in error)


def test_a_create_that_fails_part_way_leaves_a_draft_that_is_never_published_or_changed(run):
    code, said, fake = run(create_error="HTTP 502: upload failed", partial_draft=True)
    assert code == 1 and "HTTP 502: upload failed" in said and no_request_was_sent(said)
    assert fake.verbs() == ["list", "create"] and fake.releases[0]["draft"] is True
    # The next run finds that draft, stops at once and leaves it to a person.
    code, said, again = run(releases=fake.releases)
    assert code == 1 and "already exists" in said and again.verbs() == ["list"]


@pytest.mark.parametrize("text", ["sha256 4031404", "issue 404", "refusing to allow a workflow", "HTTP 4040"])
def test_the_403_and_404_hint_needs_a_real_http_403_or_404(text):
    assert rp.possible_cause(text) == []
    assert rp.possible_cause("HTTP 403: Resource not accessible") == [rp.WORKFLOWS_NOTE]
    assert rp.possible_cause("gh: Not Found (HTTP 404)") == [rp.WORKFLOWS_NOTE]
    assert rp.WORKFLOWS_NOTE.startswith("a possible cause") and "target_commitish" in rp.WORKFLOWS_NOTE


@pytest.mark.parametrize(
    ("options", "words"),
    [
        *[({"drop": name}, f"{name} is not on the release") for name in THREE],
        ({"open_reads": 999}, f"{WHEEL} is in state 'open', not 'uploaded'"),
        ({"failed_reads": 999}, "release 77 could not be read: HTTP 502"),
        ({"stray": "notes.txt"}, "notes.txt is on the release but is not one of the three files"),
        ({"digest": "wrong"}, "not the sha256 of the attested file"),
        ({"digest": None}, f"GitHub reports no sha256 for {WHEEL}, so it cannot be compared"),
        ({"shown_tag": {True: "v9.9.9"}}, f"the release is for the tag 'v9.9.9', not '{TAG}'"),
        ({"points_at": "c" * 40}, f"the tag {TAG} now points at {'c' * 40}, not at {COMMIT}"),
        ({"points_at": "c" * 40, "annotated": False}, f"the tag {TAG} now points at {'c' * 40}, not at {COMMIT}"),
        ({"tag_read_fails": True}, f"the commit of the tag {TAG} could not be read: gh: Not Found (HTTP 404)"),
        ({"twice": True}, f"2 releases now exist for {TAG}"),
        ({"hidden_lists": 999}, f"the draft for {TAG} could not be found after it was created"),
    ],
)
def test_a_draft_that_is_not_exactly_the_three_attested_files_is_never_published(run, options, words):
    code, said, fake = run(**options)
    assert code == 1 and words in said and no_request_was_sent(said)
    assert "PATCH" not in fake.verbs() and all(r["draft"] for r in fake.releases)
    # Every wait has an end, and a problem that time cannot fix is not waited for.
    assert len(fake.waits) < rp.SETTLE_TRIES
    if options.keys() & {"stray", "twice", "shown_tag", "points_at", "tag_read_fails"} or "wrong" in options.values():
        assert fake.waits == []


@pytest.mark.parametrize("options", [{"hidden_lists": 3}, {"open_reads": 3}, {"failed_reads": 3}])
def test_a_slow_github_is_waited_for(run, options):
    code, _, fake = run(**options)
    assert code == 0 and len(fake.waits) == 3 and fake.releases[0]["draft"] is False


def test_a_github_that_reports_no_sha256_stops_the_release_unpublished_after_the_bounded_wait(run):
    code, said, fake = run(digest=None)
    assert code == 1 and all(f"GitHub reports no sha256 for {name}" in said for name in THREE)
    assert no_request_was_sent(said) and "PATCH" not in fake.verbs()
    assert len(fake.waits) == rp.SETTLE_TRIES - 1


def test_a_tag_without_an_object_of_its_own_is_followed_too(run):
    code, _, fake = run(annotated=False)
    assert code == 0 and fake.verbs().count("tag") == 1


@pytest.mark.parametrize(
    ("options", "words"),
    [
        ({}, "the release is not a draft"),
        ({"points_at": "c" * 40}, "the release is not a draft"),
        ({"twice": True}, f"2 releases now exist for {TAG}; they are left as they are"),
        ({"hidden_lists": 999}, f"the draft for {TAG} could not be found after it was created"),
        ({"create_error": "HTTP 502: upload failed", "partial_draft": True}, "HTTP 502: upload failed"),
    ],
)
def test_a_draft_that_someone_published_by_hand_is_never_called_unpublished(run, options, words):
    """A person can press Publish while the script waits; the tag of a deleted published release is lost for good."""
    code, said, fake = run(by_hand=True, **options)
    assert code == 1 and words in said and no_request_was_sent(said)
    assert "PATCH" not in fake.verbs() and fake.releases[0]["draft"] is False


def no_request_was_sent(said: str) -> bool:
    """Before our own publish request: say so, and still tell to delete only an entry that is marked Draft."""
    return "this job sent no publish request" in said and "the publish request was sent" not in said and careful(said)


def said_with_care(said: str) -> bool:
    """After the publish request the release may be public, so no message may say it is not, or tell to delete it."""
    return "the publish request was sent, so the release may be public" in said and careful(said)


def careful(said: str) -> bool:
    """No message says that nothing is public, and only an entry marked Draft may be deleted."""
    return (
        "nothing was made public" not in said
        and f"https://github.com/{REPO}/releases" in said
        and "Marked Draft: delete that entry" in said
        and "Not marked Draft: it is published; leave it as it is and never delete it" in said
    )


def test_a_stale_read_after_the_publish_request_is_waited_for(run):
    code, said, fake = run(stale_reads=3)
    assert code == 0 and "is public with" in said and len(fake.waits) == 3
    assert fake.verbs().count("PATCH") == 1


def test_a_stale_read_that_never_clears_never_says_nothing_is_public(run):
    code, said, fake = run(stale_reads=999)
    assert code == 1 and said_with_care(said) and "the release is not shown as public" in said
    assert fake.releases[0]["draft"] is False and len(fake.waits) == rp.SETTLE_TRIES - 1


def test_a_public_release_that_shows_another_tag_is_reported_at_once(run):
    code, said, fake = run(shown_tag={False: "v9.9.9"})
    assert code == 1 and said_with_care(said) and "the release is for the tag 'v9.9.9'" in said and fake.waits == []


def test_a_refused_publish_request_leaves_the_draft_and_says_what_to_do(run):
    code, said, fake = run(patch_error="HTTP 404: Not Found")
    assert code == 1 and "GitHub's answer to the publish request: HTTP 404: Not Found" in said
    assert said_with_care(said) and rp.WORKFLOWS_NOTE in said
    assert fake.releases[0]["draft"] is True and fake.verbs().count("PATCH") == 1


def test_an_answer_lost_after_github_published_is_a_success_because_the_release_is_what_counts(run):
    code, said, _ = run(patch_error="HTTP 502", patch_works=True)
    assert code == 0 and "is public with" in said


def test_a_release_that_cannot_be_read_after_the_request_never_says_nothing_is_public(run):
    code, said, _ = run(final_read_fails=True)
    assert code == 1 and said_with_care(said) and "release 77 could not be read: HTTP 502" in said


def test_a_wrong_call_is_exit_2_and_asks_github_nothing(run):
    for wrong in ({"tag": "1.2.3"}, {"tag": "v1.2"}, {"repo": "no-owner"}, {"commit": "main"}):
        code, said, fake = run(**wrong)
        assert code == 2 and "expected --repo OWNER/NAME" in said and fake.calls == []


def test_a_failure_is_an_annotation_and_a_line_in_the_job_summary(tmp_path, monkeypatch, capsys):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    rp.report(["one thing", "another"])
    assert "::error::one thing\n::error::another" in capsys.readouterr().out
    assert summary.read_text(encoding="utf-8") == "### The release step stopped\n\n- one thing\n- another\n\n"


def test_the_script_uses_the_standard_library_only():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert names <= sys.stdlib_module_names
