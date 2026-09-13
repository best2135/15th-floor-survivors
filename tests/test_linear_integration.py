from uuid import UUID

import httpx
import pytest

from backend.app.integrations import linear
from backend.app.models import PlanItem


def response(payload: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=payload,
        request=httpx.Request("POST", linear.LINEAR_GRAPHQL_URL),
    )


def test_linear_checks_graphql_errors_and_response_shape(monkeypatch):
    monkeypatch.setattr(
        linear.httpx,
        "post",
        lambda *args, **kwargs: response(
            {"data": {"teams": {"nodes": []}}, "errors": [{}]}
        ),
    )
    with pytest.raises(linear.LinearAPIError):
        linear.inspect_workspace("lin_api_test_key")

    monkeypatch.setattr(
        linear.httpx,
        "post",
        lambda *args, **kwargs: response(
            {"data": {"teams": {"nodes": [{"id": "team"}]}}}
        ),
    )
    with pytest.raises(linear.LinearAPIError):
        linear.inspect_workspace("lin_api_test_key")


def test_linear_mutation_transport_failure_is_uncertain(monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(linear.httpx, "post", fail)
    with pytest.raises(linear.LinearUncertainError):
        linear.graphql(
            "lin_api_test_key",
            "mutation { issueCreate(input: {}) { success } }",
            mutation=True,
        )


def test_linear_issue_description_excludes_internal_context():
    item = PlanItem(
        proposal_id=UUID("c2c3d627-f10c-43a0-93c6-8d1f7f2fe579"),
        key="settings-ui",
        position=0,
        title="Settings UI",
        description="Build the approved form.",
        acceptance_criteria=["Keyboard editing works."],
        suggested_owner_member_id=UUID("b859a25e-89a4-42eb-bb76-3aa96e6ec7dd"),
        owner_rationale="Owns the frontend flow.",
        context="Internal workspace context.",
        contracts=["Internal contract."],
    )
    description = linear.issue_description(item, "private-marker")
    assert "Build the approved form." in description
    assert "Keyboard editing works." in description
    assert "Internal workspace context." not in description
    assert "Internal contract." not in description


def test_linear_issue_owner_validates_provider_shape(monkeypatch):
    monkeypatch.setattr(
        linear.httpx,
        "post",
        lambda *args, **kwargs: response(
            {
                "data": {
                    "issue": {
                        "team": {"id": "linear-team-1"},
                        "assignee": {"id": "linear-drew"},
                    }
                }
            }
        ),
    )
    assert linear.issue_owner("lin_api_test_key", "linear-issue-1") == {
        "team_id": "linear-team-1",
        "assignee_id": "linear-drew",
    }


def test_linear_assignment_requires_confirmed_mutation(monkeypatch):
    monkeypatch.setattr(
        linear.httpx,
        "post",
        lambda *args, **kwargs: response(
            {"data": {"issueUpdate": {"success": True}}}
        ),
    )
    linear.assign_issue("lin_api_test_key", "linear-issue-1", "linear-alice")


def test_linear_completion_uses_the_team_completed_state(monkeypatch):
    def post(*args, **kwargs):
        query = kwargs["json"]["query"]
        payload = (
            {
                "data": {
                    "issue": {
                        "team": {
                            "states": {"nodes": [{"id": "completed-state"}]}
                        }
                    }
                }
            }
            if "CompletedState" in query
            else {"data": {"issueUpdate": {"success": True}}}
        )
        return response(payload)

    monkeypatch.setattr(linear.httpx, "post", post)
    linear.complete_issue("lin_api_test_key", "linear-issue-1")


def test_linear_dependency_marks_prerequisite_as_blocking(monkeypatch):
    request = {}

    def post(*args, **kwargs):
        request.update(kwargs["json"]["variables"]["input"])
        return response(
            {
                "data": {
                    "issueRelationCreate": {
                        "success": True,
                        "issueRelation": {"id": "relation-1"},
                    }
                }
            }
        )

    monkeypatch.setattr(linear.httpx, "post", post)
    relation_id = linear.create_block_relation(
        "lin_api_test_key",
        "linear-prerequisite",
        "linear-dependent",
    )
    assert relation_id == "relation-1"
    assert request == {
        "type": "blocks",
        "issueId": "linear-prerequisite",
        "relatedIssueId": "linear-dependent",
    }


def test_linear_issue_state_reads_substantive_fields(monkeypatch):
    monkeypatch.setattr(
        linear.httpx,
        "post",
        lambda *args, **kwargs: response(
            {
                "data": {
                    "issue": {
                        "id": "linear-dependent",
                        "title": "Dependent task",
                        "description": "Updated requirements.",
                        "assignee": {"id": "linear-alice"},
                        "inverseRelations": {
                            "nodes": [
                                {
                                    "id": "relation-1",
                                    "type": "blocks",
                                    "issue": {"id": "linear-prerequisite"},
                                }
                            ]
                        },
                    }
                }
            }
        ),
    )
    assert linear.issue_state("lin_api_test_key", "linear-dependent") == {
        "title": "Dependent task",
        "description": "Updated requirements.",
        "assignee_id": "linear-alice",
        "dependency_issue_ids": ["linear-prerequisite"],
        "relation_ids": {"linear-prerequisite": "relation-1"},
    }
