"""Detect and format Dependabot pull requests (roadmap Task 03).

Dependabot opens regular ``pull_request`` events. This module recognises them,
extracts package / versions / update type, and produces a focused message so
dependency bumps are not lost among ordinary PR noise.
"""

from __future__ import annotations

import re
from typing import Literal

from app.formatting import escape_text, github_link
from app.models import GitHubPayload

UpdateType = Literal["major", "minor", "patch", "unknown"]

_DEPENDABOT_LOGINS = {"dependabot[bot]", "dependabot-preview[bot]", "dependabot"}
_TITLE_BUMPS = re.compile(r"^\s*(?:chore\(deps\):\s*)?bumps?\s+(?P<rest>.+)$", re.IGNORECASE)
_VERSIONS = re.compile(
    r"from\s+v?(?P<from>\d[\w.\-]*)\s+to\s+v?(?P<to>\d[\w.\-]*)",
    re.IGNORECASE,
)
_BRACKET_PKG = re.compile(r"bumps?\s+\[(?P<pkg>[^\]]+)\]", re.IGNORECASE)
_PLAIN_PKG = re.compile(r"bumps?\s+(?P<pkg>[^\s\[]+)\s+from\s", re.IGNORECASE)
_SEMVER_HINT = re.compile(r"version-update:semver-(?P<kind>major|minor|patch)", re.IGNORECASE)
_SECURITY_HINT = re.compile(r"security|vulnerab|cve-\d", re.IGNORECASE)


def is_dependabot(payload: GitHubPayload) -> bool:
    pull_request = payload.pull_request
    if pull_request is None:
        return False
    login = pull_request.user.login.lower() if pull_request.user is not None else ""
    if login in _DEPENDABOT_LOGINS:
        return True
    if any("dependabot" in label.name.lower() for label in pull_request.labels):
        return True
    return bool(_TITLE_BUMPS.match(pull_request.title or ""))


def _numeric_parts(version: str | None) -> list[int] | None:
    if not version:
        return None
    core = version.split("-", 1)[0].split("+", 1)[0].strip(".")
    parts: list[int] = []
    for chunk in core.split("."):
        if chunk == "":
            continue
        match = re.match(r"\d+", chunk)
        if not match:
            return None
        parts.append(int(match.group()))
    return parts or None


def classify_update(
    from_version: str | None,
    to_version: str | None,
    body: str | None,
) -> UpdateType:
    before = _numeric_parts(from_version)
    after = _numeric_parts(to_version)
    if before is not None and after is not None:
        before += [0] * (3 - len(before))
        after += [0] * (3 - len(after))
        if after[0] != before[0]:
            return "major"
        if after[1] != before[1]:
            return "minor"
        return "patch"
    if body:
        hint = _SEMVER_HINT.search(body)
        if hint:
            return hint.group("kind").lower()  # type: ignore[return-value]
    return "unknown"


def _extract(payload: GitHubPayload) -> tuple[str, str | None, str | None, UpdateType, bool]:
    pull_request = payload.pull_request
    assert pull_request is not None
    body = pull_request.body or ""
    title = pull_request.title or ""

    from_version: str | None = None
    to_version: str | None = None
    versions = _VERSIONS.search(body) or _VERSIONS.search(title)
    if versions:
        from_version = versions.group("from").rstrip(".")
        to_version = versions.group("to").rstrip(".")

    package = ""
    bracket = _BRACKET_PKG.search(body) or _BRACKET_PKG.search(title)
    if bracket:
        package = bracket.group("pkg").strip()
    else:
        plain = _PLAIN_PKG.search(body) or _PLAIN_PKG.search(title)
        if plain:
            package = plain.group("pkg").strip(" []")
    if not package and title:
        title_match = _TITLE_BUMPS.match(title)
        if title_match:
            package = title_match.group("rest")
            package = _VERSIONS.split(package)[0]
            package = re.split(r"\s+from\s+", package)[0].strip(" .")
    if not package:
        package = "dependência"

    update_type = classify_update(from_version, to_version, body)
    is_security = bool(_SECURITY_HINT.search(body)) or any(
        "security" in label.name.lower() for label in pull_request.labels
    )
    return package, from_version, to_version, update_type, is_security


def dependabot_severity(payload: GitHubPayload) -> str:
    _pkg, _f, _t, update_type, is_security = _extract(payload)
    if is_security:
        return "critical"
    if update_type == "major":
        return "high"
    if update_type == "minor":
        return "info"
    return "low"


_UPDATE_LABEL = {
    "major": "🔴 major",
    "minor": "🟡 minor",
    "patch": "🟢 patch",
    "unknown": "⚪ indeterminado",
}


def format_dependabot(payload: GitHubPayload) -> str | None:
    pull_request = payload.pull_request
    if pull_request is None or not is_dependabot(payload):
        return None
    action = payload.action
    if action not in {"opened", "reopened", "synchronize", "ready_for_review", "closed"}:
        return None

    package, from_version, to_version, update_type, is_security = _extract(payload)

    if action == "closed":
        state = "merge" if pull_request.merged else "fechada sem merge"
        heading = f"📦 <b>DEPENDABOT — PR {state.upper()}</b>"
    else:
        heading = "📦 <b>DEPENDABOT — ATUALIZAÇÃO DE DEPENDÊNCIA</b>"

    version_line = ""
    if from_version or to_version:
        before = escape_text(from_version or "?", 40)
        after = escape_text(to_version or "?", 40)
        version_line = f"\n🔄 <b>Versão:</b> {before} → {after}"
    security_line = "\n🚨 <b>Atualização de segurança</b>" if is_security else ""
    link = github_link(pull_request.html_url, "Abrir PR do Dependabot")
    link_line = f"\n\n{link}" if link else ""

    return (
        f"{heading}\n\n"
        f"📁 <b>Repositório:</b> {escape_text(payload.repository.full_name, 200)}\n"
        f"📦 <b>Pacote:</b> {escape_text(package, 200)}\n"
        f"🔢 <b>PR:</b> #{pull_request.number}\n"
        f"🏷️ <b>Tipo:</b> {_UPDATE_LABEL[update_type]}"
        f"{version_line}{security_line}{link_line}"
    )
