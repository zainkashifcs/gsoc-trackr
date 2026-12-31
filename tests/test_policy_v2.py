from __future__ import annotations

import json

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.passages import markdown_passages
from gsoc_trackr.repo.policy import conflicting_evidence, read_policy, settle, summarise
from gsoc_trackr.repo.policy_sources import collect_policy
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.repositories import policy


def _labels(markdown: str) -> dict[str, str]:
    findings = read_policy(markdown_passages(markdown))
    return {topic: info["stance"] for topic, info in summarise(findings, "https://github.com/o/r/blob/HEAD/CONTRIBUTING.md").items()}


def test_distinguishes_ai_generated_assisted_learning_and_abstains_on_uncertainty() -> None:
    assert _labels("AI-generated code is banned and will be rejected.")["code"] == "banned"
    assert _labels("You may use AI-assisted coding, provided you review and test every line.")["code"] == "restricted"
    assert _labels("You can use AI tools to understand and learn the codebase.")["ai_learning"] == "allowed"
    assert _labels("AI use might be allowed depending on the mentor.")["code"] == "uncertain"
    assert _labels("Please format code with ruff before opening a PR.")["code"] == "not stated"


def test_disclosure_required_vs_optional_and_newcomer_issues_and_proposals() -> None:
    assert _labels("You must disclose any AI assistance in the PR description.")["disclosure"] == "required"
    assert _labels("Disclosing AI usage is optional and appreciated.")["disclosure"] == "optional"
    assert _labels("Good first issues are strictly reserved for humans without AI assistance.")["newcomer_issues"] == "banned"
    assert _labels("AI-generated GSoC proposals will be disqualified.")["proposal"] == "banned"


def test_early_contact_and_entry_task_classification() -> None:
    assert _labels("# GSoC 2027\nPlease do not contact mentors before February 18, 2027.")["early_contact"] == "banned"
    assert _labels("# GSoC 2027\nDo not email mentors privately; ask on the public Discourse forum.")["early_contact"] == "restricted"
    assert _labels("# GSoC 2027\nWe encourage applicants to contact mentors early to discuss project ideas.")["early_contact"] == "allowed"
    assert _labels("# GSoC 2027\nApplicants must submit at least one merged pull request before applying.")["entry_task"] == "required"


def test_conflicting_evidence_detected_across_pages() -> None:
    rows = [
        {"topic": "code", "stance": "banned", "quote": "AI code is banned.", "url": "https://github.com/o/r/blob/HEAD/AI_POLICY.md"},
        {"topic": "code", "stance": "allowed", "quote": "AI code is allowed.", "url": "https://github.com/o/r/blob/HEAD/CONTRIBUTING.md"},
    ]
    conflicts = conflicting_evidence(rows)
    assert "code" in conflicts
    assert len(conflicts["code"]) == 2
    assert settle(rows)["code"] == "banned"


def test_policy_permalinks_and_explicit_document_change_tracking(tmp_path) -> None:
    doc_v1 = "# AI Policy\n\nWe do not accept AI-generated code.\n"
    doc_v2 = "# AI Policy\n\nAI-assisted code is allowed if you review and test every line.\n"
    state = {"body": doc_v1, "etag": '"v1"'}

    def transport(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if url.endswith("/repos/acme/demo"):
            return RawResponse(200, {"content-type": "application/json"}, json.dumps({"full_name": "acme/demo", "homepage": ""}).encode())
        if "/git/trees/HEAD" in url:
            tree = {"tree": [{"path": "AI_POLICY.md", "type": "blob"}]}
            return RawResponse(200, {"content-type": "application/json"}, json.dumps(tree).encode())
        if "raw.githubusercontent.com/acme/demo/HEAD/AI_POLICY.md" in url:
            if headers.get("If-None-Match") == state["etag"]:
                return RawResponse(304, {"etag": state["etag"]}, b"")
            return RawResponse(200, {"etag": state["etag"], "content-type": "text/plain"}, state["body"].encode())
        if "/commits?path=" in url:
            commits = [{"sha": "0123456789abcdef0123456789abcdef01234567", "commit": {"committer": {"date": "2026-12-10T00:00:00Z"}}}]
            return RawResponse(200, {"content-type": "application/json"}, json.dumps(commits).encode())
        return RawResponse(404, {}, b"not found")

    client = Client(transport=transport)
    trackr = Trackr(tmp_path, client=client)
    try:
        collect_policy(client, trackr.store, "acme/demo", max_age=0)
        first = policy(trackr, "acme/demo")
        assert first["topics"]["code"]["stance"] == "banned"
        quote = first["topics"]["code"]["quotes"][0]
        assert quote["permalink"] and "#L" in quote["permalink"]
        assert quote["retrieved_at"]

        # Re-read unchanged document: should record unchanged_urls and no explicit stance change
        collect_policy(client, trackr.store, "acme/demo", max_age=0)
        second = policy(trackr, "acme/demo")
        assert second["unchanged_urls"]
        assert not second["explicit_policy_changes"]

        # Modify document: should detect changed_urls and explicit_policy_changes
        state["body"] = doc_v2
        state["etag"] = '"v2"'
        collect_policy(client, trackr.store, "acme/demo", max_age=0)
        third = policy(trackr, "acme/demo")
        assert third["topics"]["code"]["stance"] == "restricted"
        assert third["changed_urls"]
        assert third["explicit_policy_changes"]
    finally:
        trackr.close()
