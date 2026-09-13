from typing import Any
from urllib.parse import urlsplit

import httpx

from backend.app.models import PlanItem

LINEAR_GRAPHQL_URL = "https://api.linear.app/graphql"


class LinearAPIError(Exception):
    pass


class LinearUncertainError(LinearAPIError):
    pass


def graphql(
    api_key: str,
    query: str,
    variables: dict[str, Any] | None = None,
    *,
    mutation: bool = False,
) -> dict[str, Any]:
    error_type = LinearUncertainError if mutation else LinearAPIError
    try:
        response = httpx.post(
            LINEAR_GRAPHQL_URL,
            headers={
                "Authorization": api_key,
                "Content-Type": "application/json",
            },
            json={"query": query, "variables": variables or {}},
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        raise error_type("Linear could not confirm the request.") from None
    if not isinstance(payload, dict):
        raise error_type("Linear returned an invalid response.")
    if payload.get("errors"):
        raise error_type("Linear rejected or could not confirm the request.")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise error_type("Linear returned an invalid response.")
    return data


def required_strings(
    value: Any,
    names: tuple[str, ...],
    error_type: type[LinearAPIError],
) -> dict[str, str]:
    if not isinstance(value, dict):
        raise error_type("Linear returned invalid data.")
    fields = {name: value.get(name) for name in names}
    if not all(isinstance(value, str) and value for value in fields.values()):
        raise error_type("Linear returned invalid data.")
    return fields


def issue_fields(
    issue: Any, error_type: type[LinearAPIError]
) -> dict[str, str]:
    fields = required_strings(
        issue,
        ("id", "identifier", "url"),
        error_type,
    )
    url = urlsplit(fields["url"])
    if url.scheme != "https" or url.hostname != "linear.app":
        raise error_type("Linear returned an invalid issue URL.")
    return fields


def inspect_workspace(api_key: str) -> dict[str, Any]:
    data = graphql(
        api_key,
        """
        query WorkspaceTeams {
          teams {
            nodes {
              id
              name
              members {
                nodes { id name email }
              }
            }
          }
        }
        """,
    )
    team_data = data.get("teams")
    teams = team_data.get("nodes") if isinstance(team_data, dict) else None
    if not isinstance(teams, list):
        raise LinearAPIError("Linear returned invalid team data.")
    result = []
    for team in teams:
        if not isinstance(team, dict):
            raise LinearAPIError("Linear returned invalid team data.")
        members_data = team.get("members")
        members = (
            members_data.get("nodes")
            if isinstance(members_data, dict)
            else None
        )
        if not isinstance(members, list):
            raise LinearAPIError("Linear returned invalid member data.")
        clean_members = []
        for member in members:
            clean_members.append(
                required_strings(
                    member,
                    ("id", "name", "email"),
                    LinearAPIError,
                )
            )
        clean_team = required_strings(
            team,
            ("id", "name"),
            LinearAPIError,
        )
        result.append({**clean_team, "members": clean_members})
    return {"teams": result}


def issue_description(item: PlanItem, marker: str) -> str:
    sections = [item.description]
    if item.acceptance_criteria:
        criteria = "\n".join(
            f"- {criterion}" for criterion in item.acceptance_criteria
        )
        sections.append(f"## Acceptance criteria\n{criteria}")
    sections.append(f"<!-- team-workspace:{marker} -->")
    return "\n\n".join(sections)


def create_issue(
    api_key: str,
    team_id: str,
    item: PlanItem,
    assignee_id: str,
    marker: str,
) -> dict[str, str]:
    data = graphql(
        api_key,
        """
        mutation CreateIssue($input: IssueCreateInput!) {
          issueCreate(input: $input) {
            success
            issue { id identifier url }
          }
        }
        """,
        {
            "input": {
                "teamId": team_id,
                "title": item.title,
                "description": issue_description(item, marker),
                "assigneeId": assignee_id,
            }
        },
        mutation=True,
    )
    result = data.get("issueCreate")
    if not isinstance(result, dict):
        raise LinearUncertainError("Linear did not confirm issue creation.")
    issue = result.get("issue")
    if not result.get("success") or not issue:
        raise LinearUncertainError("Linear did not confirm issue creation.")
    return issue_fields(issue, LinearUncertainError)


def find_issue(
    api_key: str, team_id: str, marker: str
) -> dict[str, str] | None:
    data = graphql(
        api_key,
        """
        query FindIssue($teamId: ID!, $marker: String!) {
          issues(
            first: 2
            filter: {
              team: { id: { eq: $teamId } }
              description: { contains: $marker }
            }
          ) {
            nodes { id identifier url }
          }
        }
        """,
        {"teamId": team_id, "marker": marker},
    )
    issues_data = data.get("issues")
    issues = (
        issues_data.get("nodes") if isinstance(issues_data, dict) else None
    )
    if not isinstance(issues, list):
        raise LinearAPIError("Linear returned invalid issue data.")
    if len(issues) > 1:
        raise LinearAPIError("Multiple Linear issues match this plan item.")
    return issue_fields(issues[0], LinearAPIError) if issues else None


def find_block_relation(
    api_key: str,
    prerequisite_issue_id: str,
    dependent_issue_id: str,
) -> str | None:
    data = graphql(
        api_key,
        """
        query FindBlockRelation($issueId: String!) {
          issue(id: $issueId) {
            relations(first: 250) {
              nodes { id type relatedIssue { id } }
            }
          }
        }
        """,
        {"issueId": prerequisite_issue_id},
    )
    issue = data.get("issue")
    relations = issue.get("relations") if isinstance(issue, dict) else None
    nodes = relations.get("nodes") if isinstance(relations, dict) else None
    if not isinstance(nodes, list):
        raise LinearAPIError("Linear returned invalid issue relations.")
    matches = [
        relation
        for relation in nodes
        if isinstance(relation, dict)
        and relation.get("type") == "blocks"
        and isinstance(relation.get("relatedIssue"), dict)
        and relation["relatedIssue"].get("id") == dependent_issue_id
    ]
    if len(matches) > 1:
        raise LinearAPIError("Multiple Linear dependency relations match.")
    if not matches:
        return None
    relation_id = matches[0].get("id")
    if not isinstance(relation_id, str) or not relation_id:
        raise LinearAPIError("Linear returned an invalid issue relation.")
    return relation_id


def create_block_relation(
    api_key: str,
    prerequisite_issue_id: str,
    dependent_issue_id: str,
) -> str:
    data = graphql(
        api_key,
        """
        mutation CreateBlockRelation($input: IssueRelationCreateInput!) {
          issueRelationCreate(input: $input) {
            success
            issueRelation { id }
          }
        }
        """,
        {
            "input": {
                "type": "blocks",
                "issueId": prerequisite_issue_id,
                "relatedIssueId": dependent_issue_id,
            }
        },
        mutation=True,
    )
    result = data.get("issueRelationCreate")
    relation = (
        result.get("issueRelation") if isinstance(result, dict) else None
    )
    relation_id = relation.get("id") if isinstance(relation, dict) else None
    if (
        not isinstance(result, dict)
        or not result.get("success")
        or not isinstance(relation_id, str)
        or not relation_id
    ):
        raise LinearUncertainError(
            "Linear did not confirm dependency creation."
        )
    return relation_id


def issue_owner(api_key: str, issue_id: str) -> dict[str, str | None]:
    data = graphql(
        api_key,
        """
        query IssueOwner($issueId: String!) {
          issue(id: $issueId) {
            assignee { id }
            team { id }
          }
        }
        """,
        {"issueId": issue_id},
    )
    issue = data.get("issue")
    if not isinstance(issue, dict):
        raise LinearAPIError("Linear returned invalid issue ownership.")
    team = issue.get("team")
    assignee = issue.get("assignee")
    if not isinstance(team, dict) or not isinstance(team.get("id"), str):
        raise LinearAPIError("Linear returned invalid issue ownership.")
    assignee_id = assignee.get("id") if isinstance(assignee, dict) else None
    if assignee_id is not None and not isinstance(assignee_id, str):
        raise LinearAPIError("Linear returned invalid issue ownership.")
    return {"team_id": team["id"], "assignee_id": assignee_id}


def issue_state(api_key: str, issue_id: str) -> dict[str, Any]:
    data = graphql(
        api_key,
        """
        query IssueState($issueId: String!) {
          issue(id: $issueId) {
            id
            title
            description
            assignee { id }
            inverseRelations(first: 250) {
              nodes { id type issue { id } }
            }
          }
        }
        """,
        {"issueId": issue_id},
    )
    issue = data.get("issue")
    if not isinstance(issue, dict):
        raise LinearAPIError("Linear returned invalid issue state.")
    title = issue.get("title")
    description = issue.get("description")
    assignee = issue.get("assignee")
    relations = issue.get("inverseRelations")
    nodes = relations.get("nodes") if isinstance(relations, dict) else None
    if (
        not isinstance(title, str)
        or not title.strip()
        or description is not None
        and not isinstance(description, str)
        or not isinstance(nodes, list)
    ):
        raise LinearAPIError("Linear returned invalid issue state.")
    assignee_id = assignee.get("id") if isinstance(assignee, dict) else None
    if assignee_id is not None and not isinstance(assignee_id, str):
        raise LinearAPIError("Linear returned invalid issue state.")
    dependencies = []
    relation_ids = {}
    for relation in nodes:
        if not isinstance(relation, dict):
            raise LinearAPIError("Linear returned invalid issue state.")
        source = relation.get("issue")
        source_id = source.get("id") if isinstance(source, dict) else None
        relation_id = relation.get("id")
        if relation.get("type") == "blocks" and isinstance(source_id, str):
            dependencies.append(source_id)
            if isinstance(relation_id, str):
                relation_ids[source_id] = relation_id
    return {
        "title": title.strip(),
        "description": description or "",
        "assignee_id": assignee_id,
        "dependency_issue_ids": dependencies,
        "relation_ids": relation_ids,
    }


def assign_issue(api_key: str, issue_id: str, assignee_id: str) -> None:
    result = graphql(
        api_key,
        """
        mutation AssignIssue($issueId: String!, $assigneeId: String!) {
          issueUpdate(id: $issueId, input: { assigneeId: $assigneeId }) {
            success
          }
        }
        """,
        {"issueId": issue_id, "assigneeId": assignee_id},
        mutation=True,
    ).get("issueUpdate")
    if not isinstance(result, dict) or not result.get("success"):
        raise LinearUncertainError("Linear did not confirm reassignment.")


def complete_issue(api_key: str, issue_id: str) -> None:
    data = graphql(
        api_key,
        """
        query CompletedState($issueId: String!) {
          issue(id: $issueId) {
            team {
              states(first: 1, filter: { type: { eq: "completed" } }) {
                nodes { id }
              }
            }
          }
        }
        """,
        {"issueId": issue_id},
    )
    issue = data.get("issue")
    team = issue.get("team") if isinstance(issue, dict) else None
    states = team.get("states") if isinstance(team, dict) else None
    nodes = states.get("nodes") if isinstance(states, dict) else None
    if not isinstance(nodes, list) or len(nodes) != 1:
        raise LinearAPIError("Linear returned invalid completed state data.")
    state = required_strings(nodes[0], ("id",), LinearAPIError)
    result = graphql(
        api_key,
        """
        mutation CompleteIssue($issueId: String!, $stateId: String!) {
          issueUpdate(id: $issueId, input: { stateId: $stateId }) {
            success
          }
        }
        """,
        {"issueId": issue_id, "stateId": state["id"]},
        mutation=True,
    ).get("issueUpdate")
    if not isinstance(result, dict) or not result.get("success"):
        raise LinearUncertainError("Linear did not confirm issue completion.")
