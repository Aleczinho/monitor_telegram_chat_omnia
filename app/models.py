from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

Severity = Literal["low", "info", "high", "critical"]


class GitHubModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class GitHubUser(GitHubModel):
    login: str
    type: str | None = None


class GitHubRepository(GitHubModel):
    full_name: str


class BranchRef(GitHubModel):
    ref: str


class GitHubLabel(GitHubModel):
    name: str


class PullRequestData(GitHubModel):
    number: int
    title: str
    body: str | None = None
    html_url: HttpUrl
    user: GitHubUser | None = None
    head: BranchRef
    base: BranchRef
    draft: bool = False
    merged: bool = False
    merged_by: GitHubUser | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    merged_at: datetime | None = None
    labels: list[GitHubLabel] = Field(default_factory=list)


class IssueData(GitHubModel):
    number: int
    title: str
    html_url: HttpUrl | None = None
    pull_request: dict[str, Any] | None = None


class CommentData(GitHubModel):
    body: str
    html_url: HttpUrl | None = None
    user: GitHubUser | None = None


class ReviewData(GitHubModel):
    state: str
    body: str | None = None
    html_url: HttpUrl | None = None
    user: GitHubUser | None = None


class WorkflowRunData(GitHubModel):
    name: str
    html_url: HttpUrl
    head_branch: str | None = None
    head_sha: str | None = None
    status: str
    conclusion: str | None = None
    run_number: int | None = None


class GitHubPayload(GitHubModel):
    repository: GitHubRepository
    sender: GitHubUser | None = None
    action: str | None = None
    changes: dict[str, Any] = Field(default_factory=dict)
    pull_request: PullRequestData | None = None
    issue: IssueData | None = None
    comment: CommentData | None = None
    review: ReviewData | None = None
    workflow_run: WorkflowRunData | None = None


class InlineButton(BaseModel):
    text: str
    url: HttpUrl


class Notification(BaseModel):
    """Rich notification produced by a handler.

    ``text`` remains compatible with the previous plain-string handlers so the
    queue can keep storing a single HTML body while ``severity`` and ``buttons``
    travel alongside it in the webhook_events row.
    """

    text: str
    severity: Severity = "info"
    buttons: list[InlineButton] = Field(default_factory=list)
