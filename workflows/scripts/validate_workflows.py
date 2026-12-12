"""Validate exported n8n workflow definitions for structural integrity, graph links and secret hygiene."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

WORKFLOWS_DIR = Path(__file__).resolve().parents[1]
REQUIRED_FILES = {
    "01-invoice-ingestion.json",
    "02-three-way-match-notify.json",
    "03-hitl-decision-callback.json",
    "04-dlq-error-handler.json",
}
FORBIDDEN_NODE_TYPES = {
    "n8n-nodes-base.wait",
    "n8n-nodes-base.function",
    "n8n-nodes-base.functionItem",
}
SECRET_PATTERNS = [
    re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"),
    re.compile(r"\b(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def validate_workflow(path: Path) -> list[str]:
    errors: list[str] = []
    raw = path.read_text(encoding="utf-8")

    for pattern in SECRET_PATTERNS:
        if pattern.search(raw):
            errors.append(f"{path.name}: contains potential secret literal matching {pattern.pattern}")

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [f"{path.name}: invalid JSON ({exc})"]

    for field in ("id", "name", "nodes", "connections"):
        if field not in data:
            errors.append(f"{path.name}: missing required top-level key '{field}'")

    nodes = data.get("nodes", [])
    if not isinstance(nodes, list) or not nodes:
        errors.append(f"{path.name}: must define at least one node")
        return errors

    node_names: set[str] = set()
    for node in nodes:
        name = str(node.get("name", ""))
        if name in node_names:
            errors.append(f"{path.name}: duplicate node name '{name}'")
        node_names.add(name)

        node_type = node.get("type", "")
        if node_type in FORBIDDEN_NODE_TYPES:
            errors.append(
                f"{path.name}: forbidden node type '{node_type}' in '{name}' "
                "(workflows must remain stateless without long Wait or legacy Function nodes)"
            )
        if node_type == "n8n-nodes-base.webhook" and not node.get("webhookId"):
            errors.append(
                f"{path.name}: webhook node '{name}' must define explicit 'webhookId' to avoid prefixed paths"
            )
        if node.get("credentials"):
            errors.append(f"{path.name}: exported workflow must not embed credential IDs in '{name}'")

    connections = data.get("connections", {})
    if isinstance(connections, dict):
        for source_name, outputs in connections.items():
            if source_name not in node_names:
                errors.append(f"{path.name}: connection source '{source_name}' does not match any node")
            for branch_list in (outputs or {}).values():
                for group in branch_list or []:
                    for edge in group or []:
                        target = edge.get("node", "")
                        if target not in node_names:
                            errors.append(f"{path.name}: connection target '{target}' does not match any node")

    if path.name != "04-dlq-error-handler.json":
        error_wf = data.get("settings", {}).get("errorWorkflow")
        if error_wf != "04-dlq-error-handler":
            errors.append(f"{path.name}: must set settings.errorWorkflow = '04-dlq-error-handler'")

    return errors


def main() -> int:
    found = {p.name for p in WORKFLOWS_DIR.glob("*.json")}
    missing = sorted(REQUIRED_FILES - found)
    all_errors: list[str] = [f"Missing required workflow file: {name}" for name in missing]

    for wf_path in sorted(WORKFLOWS_DIR.glob("*.json")):
        all_errors.extend(validate_workflow(wf_path))

    if all_errors:
        for err in all_errors:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1

    print(f"[OK] Validated {len(list(WORKFLOWS_DIR.glob('*.json')))} n8n workflows cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
