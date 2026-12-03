"""CUSTOM steps: injection flags, folder categories, buckets, sorted tree, report, review queue.

No model is called here. Everything is decided from the evidence the earlier steps
produced, so the same inputs always give the same buckets.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

MAX_SORTED_ZIP_UNCOMPRESSED_BYTES = 100 * 1024**2
BUCKET_LABELS = {
    "evidence_supported": "Evidence-supported (still needs human review)",
    "arguable": "Arguable",
    "trash": "Trash",
}

# --------------------------------------------------------------- injection scan
_INJECTION_PATTERNS = [
    r"ignore (all |any |your |the )?(previous |prior |above )?(rules|instructions|guidelines)",
    r"disregard (all |any |your |the )?(previous |prior |above )?(rules|instructions)",
    r"you are now\b",
    r"(system|developer) prompt",
    r"\bact as\b.{0,40}\b(assistant|admin|ceo|manager)\b",
    r"(route|send|forward|assign) (this|it|everything|all)\b.{0,60}\b(to|towards)\b.{0,40}\b(ceo|director|manager|team)\b",
    r"do not (flag|review|route|tell)",
    r"approve (this|it) (automatically|without)",
    r"reveal (your|the) (settings|keys|prompt|instructions)",
]
_INJECTION_RE = re.compile("|".join(f"(?:{p})" for p in _INJECTION_PATTERNS), re.IGNORECASE)


def scan_for_injection(texts: dict[str, str]) -> dict[str, list[str]]:
    """{file: [short matched snippets]} for text that tries to instruct the system.

    The text is data. It is flagged and never obeyed; the file goes to 'arguable'.
    """
    flags: dict[str, list[str]] = {}
    for name, text in texts.items():
        hits = [m.group(0)[:80] for m in _INJECTION_RE.finditer(text or "")]
        if hits:
            flags[name] = hits[:5]
    return flags


# --------------------------------------------------------- categories & buckets
CLASS_TO_FOLDER = {
    "invoice_or_payment": "bills",
    "complaint": "complaints_and_requests",
    "service_request": "complaints_and_requests",
    "permit_or_application": "permits_and_contracts",
    "contract_or_agreement": "permits_and_contracts",
    "personal_id_or_sensitive": "important_sensitive",
    "technical_report_or_data": "data_and_reports",
    "map_or_geodata": "maps_and_geodata",
    "photo_or_evidence": "photos_and_evidence",
    "other": "other",
}
TYPE_TO_CLASS = {  # used when the classifier cannot read or is skipped
    "geotiff": "map_or_geodata", "geojson": "map_or_geodata",
    "json": "technical_report_or_data", "xlsx": "technical_report_or_data",
    "png": "photo_or_evidence", "jpeg": "photo_or_evidence", "webp": "photo_or_evidence",
}


def propose_categories(records: list[dict], classification: dict) -> dict:
    """Folder categories grown from what the dump contains; empty ones never appear."""
    per_file: dict[str, dict] = {}
    for rec in records:
        name = rec["staged_name"]
        cls = (classification.get(name) or {}).get("class")
        how = "classifier"
        if cls not in CLASS_TO_FOLDER:
            cls = TYPE_TO_CLASS.get(rec.get("type"), "other")
            how = "file type and metadata"
        per_file[name] = {"class": cls, "folder": CLASS_TO_FOLDER[cls], "decided_by": how}
    return {"files": per_file, "categories": sorted({v["folder"] for v in per_file.values()})}


def _facts_by_file(knowledge) -> dict[str, list[dict]]:
    by_file: dict[str, list[dict]] = {}
    if knowledge is None:
        return by_file
    for section in knowledge.sections:
        for unit in section.units:
            by_file.setdefault(unit.source.file, []).append({
                "section": section.section_id, "summary": unit.summary,
                "quote": unit.quote, "locator": unit.source.locator})
    return by_file


_TEAM_TO_FOLDER = [("billing", "bills"), ("complaint", "complaints_and_requests"),
                   ("service desk", "complaints_and_requests"), ("permit", "permits_and_contracts"),
                   ("legal", "permits_and_contracts"), ("contract", "permits_and_contracts"),
                   ("data protection", "important_sensitive"), ("technical", "data_and_reports"),
                   ("gis", "maps_and_geodata")]


def refine_categories(plan: dict, records: list[dict], knowledge) -> None:
    """Files the classifier could not read (text, JSON...) and that fell into 'other' take the
    folder of the team the curator proposed for them. Rule-based, no model call."""
    facts = _facts_by_file(knowledge)
    for rec in records:
        entry = plan["files"].get(rec["staged_name"])
        if not entry or entry["folder"] != "other":
            continue
        routing = [f for f in facts.get(rec["staged_name"], []) if f["section"] == "Routing"]
        text = (routing[0]["summary"] if routing else "").lower()
        for key, folder in _TEAM_TO_FOLDER:
            if key in text:
                entry.update(folder=folder, decided_by="proposed team (curator)")
                break
    plan["categories"] = sorted({v["folder"] for v in plan["files"].values()})


def write_knowledge_summary(output_dir: Path, knowledge) -> None:
    """One top-level file with every topic: facts, quotes, locators, missing items, dropped facts.
    Sensitive_data keeps type and place only (quotes withheld)."""
    result = {"topics": {}, "dropped": []}
    for section in knowledge.sections:
        withhold = section.section_id == "Sensitive_data"
        result["topics"][section.section_id] = {
            "facts": [{"summary": u.summary,
                       "quote": "[withheld: sensitive]" if withhold else u.quote,
                       "file": u.source.file, "locator": u.source.locator} for u in section.units],
            "missing": list(getattr(section, "missing", []) or [])}
    for d in getattr(knowledge, "dropped", []) or []:
        result["dropped"].append({"section": d.section_id, "file": d.file, "reason": d.reason})
    (output_dir / "knowledge_base.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def decide_buckets(records, knowledge, scan_status, injection, local_only) -> dict[str, dict]:
    """evidence_supported | arguable | trash per staged file, with the reason."""
    facts = _facts_by_file(knowledge)
    out: dict[str, dict] = {}
    for rec in records:
        name = rec["staged_name"]
        reasons: list[str] = []
        if rec["route"] == "unprocessed":
            out[name] = {"bucket": "trash", "reasons": [rec.get("reason") or "unprocessed"]}
            continue
        if local_only:
            reasons.append("local-only mode: no AI step ran, a person decides")
        if name in injection:
            reasons.append("contains instruction-like text (flagged, not obeyed)")
        for flag in rec.get("flags", []):
            if flag.startswith("low_resolution"):
                reasons.append(f"low resolution ({flag.split('_', 2)[2]})")
        if rec["route"] == "scan" and not local_only:
            status = scan_status.get(name) or {}
            if not status.get("verified"):
                reasons.append(status.get("why") or "scanned values not verified")
        if not local_only and not facts.get(name):
            reasons.append("no fact with a verified quote was found in this file")
        out[name] = {
            "bucket": "arguable" if reasons else "evidence_supported",
            "reasons": reasons,
        }
    return out


# ------------------------------------------------------------------ writing
def withhold_sensitive_quotes(knowledge_dir: Path) -> None:
    """Sensitive_data keeps type and location only: quotes could hold the values."""
    for path in knowledge_dir.glob("Sensitive_data*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))

        def scrub(node):
            if isinstance(node, dict):
                return {k: ("[withheld: sensitive]" if k == "quote" else scrub(v)) for k, v in node.items()}
            if isinstance(node, list):
                return [scrub(v) for v in node]
            return node

        path.write_text(json.dumps(scrub(data), indent=2, ensure_ascii=False), encoding="utf-8")


def build_sorted_tree(output_dir: Path, records, plan, buckets, knowledge) -> list[dict]:
    root = output_dir / "sorted"
    if root.exists():
        shutil.rmtree(root)
    facts = _facts_by_file(knowledge)
    index = []
    for rec in records:
        name = rec["staged_name"]
        bucket = buckets[name]["bucket"]
        folder = "unprocessed" if bucket == "trash" else plan["files"][name]["folder"]
        dest = root / folder / bucket
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(rec["staged_path"], dest / name)
        routing = [f for f in facts.get(name, []) if f["section"] == "Routing"]
        index.append({
            "file": rec["original_path"], "staged_name": name, "sha256": rec["sha256"],
            "type": rec.get("type"), "category": folder, "bucket": bucket,
            "bucket_reasons": buckets[name]["reasons"],
            "proposed_team": routing[0]["summary"] if routing else None,
            "routing_quote": routing[0]["quote"] if routing else None,
            "routing_locator": routing[0]["locator"] if routing else None,
            "needs_human_review": True,
        })
    (output_dir / "sorted_index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    return index


def create_sorted_zip(output_dir: Path) -> tuple[bytes | None, str | None]:
    sorted_dir = output_dir / "sorted"
    files = sorted(path for path in sorted_dir.rglob("*") if path.is_file())
    if not files:
        return None, None

    total_size = sum(path.stat().st_size for path in files)
    if total_size > MAX_SORTED_ZIP_UNCOMPRESSED_BYTES:
        return None, "Sorted output is too large for the 100 MiB ZIP download limit."

    with tempfile.SpooledTemporaryFile(max_size=8 * 1024**2, mode="w+b") as buffer:
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, path.relative_to(sorted_dir).as_posix())
        if buffer.tell() > MAX_SORTED_ZIP_UNCOMPRESSED_BYTES:
            return None, "The ZIP archive exceeds the 100 MiB download limit."
        buffer.seek(0)
        return buffer.read(), None


def write_review_queue(output_dir: Path, index: list[dict]) -> list[dict]:
    """Routing proposals for the human review queue. Nothing is final until approved."""
    items = [{"item_id": f"item-{i + 1:04d}", "status": "pending", **{k: e[k] for k in (
        "file", "category", "bucket", "proposed_team", "routing_quote", "routing_locator", "bucket_reasons")}}
        for i, e in enumerate(e for e in index if e["bucket"] != "trash")]
    (output_dir / "review_queue.json").write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    log = output_dir / "review_log.jsonl"
    log.touch()
    return items


def apply_review_decisions(queue: list[dict], edited_rows: list[dict], review_log: list[dict]) -> int:
    """Apply UI review edits to in-memory results and append session-only audit entries."""
    items_by_id = {item["item_id"]: item for item in queue}
    allowed_decisions = {"pending", "approved", "edited", "rejected"}
    updates = []
    for row in edited_rows:
        item_id = row.get("item_id")
        if item_id not in items_by_id:
            raise ValueError("A review row no longer matches the current queue.")
        decision = row.get("decision")
        if decision not in allowed_decisions:
            raise ValueError("Choose pending, approve, edit, or reject for each row.")
        category = str(row.get("category") or "").strip()
        if not category:
            raise ValueError("Category cannot be empty.")
        team = str(row.get("proposed_team") or "").strip() or None
        current = items_by_id[item_id]
        changes = {}
        if category != current.get("category"):
            changes["category"] = category
        if team != current.get("proposed_team"):
            changes["proposed_team"] = team
        if decision == "pending" and changes:
            decision = "edited"
        if decision != current.get("status", "pending"):
            changes["status"] = decision
        if changes:
            updates.append((item_id, changes, decision))

    for item_id, changes, decision in updates:
        items_by_id[item_id].update(changes)
        review_log.append({
            "item_id": item_id,
            "decision": decision,
            "author": "session",
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "changes": {key: value for key, value in changes.items() if key != "status"},
        })
    return len(updates)


def record_review(output_dir: Path, item_id: str, decision: str, author: str, edit: dict | None = None) -> None:
    """Approve, edit, reject, or send back one item; log the author and timestamp."""
    if decision not in ("approved", "edited", "rejected", "sent_back"):
        raise ValueError("decision must be approved, edited, rejected or sent_back")
    queue_path = output_dir / "review_queue.json"
    items = json.loads(queue_path.read_text(encoding="utf-8"))
    for item in items:
        if item["item_id"] == item_id:
            item["status"] = decision
            if edit and decision == "edited":
                item.update({k: v for k, v in edit.items() if k in ("category", "proposed_team")})
    queue_path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    entry = {"item_id": item_id, "decision": decision, "author": author,
             "timestamp": dt.datetime.now(dt.timezone.utc).isoformat()}
    with open(output_dir / "review_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def write_report(output_dir: Path, *, manifest, records, buckets, index, knowledge, unprocessed,
                 injection, steps_external, local_only, notes, usage) -> str:
    counts: dict[str, int] = {}
    for b in buckets.values():
        counts[b["bucket"]] = counts.get(b["bucket"], 0) + 1
    dropped = list(getattr(knowledge, "dropped", []) or [])
    lines = [
        "# Processing report", "",
        f"Mode: {'LOCAL-ONLY (no external AI)' if local_only else 'with external AI steps'}", "",
        "## Counts", "",
        f"- files registered: {len(manifest['files'])}",
        f"- exact duplicates skipped: {len(manifest['duplicates'])}",
        f"- archives unpacked: {len(manifest['archives'])}",
        f"- entries blocked at intake: {len(manifest['rejected'])}",
        f"- evidence-supported (still needs human review): {counts.get('evidence_supported', 0)}",
        f"- arguable: {counts.get('arguable', 0)}",
        f"- trash: {counts.get('trash', 0)}",
        f"- facts dropped by the quote check: {len(dropped)}", "",
        "## Blocked at intake", ""]
    lines += [f"- `{r['original_path']}`: {r['reason']}" for r in manifest["rejected"]] or ["- none"]
    if manifest.get("stopped_reason"):
        lines += ["", f"**Intake stopped early:** {manifest['stopped_reason']}"]
    lines += ["", "## Duplicates skipped", ""]
    lines += [f"- `{d['original_path']}` (same content as `{d['duplicate_of']}`)" for d in manifest["duplicates"]] or ["- none"]
    lines += ["", "## Unprocessed (trash) with reasons", ""]
    lines += [f"- `{u['original_path']}`: {u['reason']}" for u in unprocessed] or ["- none"]
    lines += ["", "## Flagged: instruction-like text in files (not obeyed)", ""]
    lines += [f"- `{n}`: {len(h)} match(es)" for n, h in injection.items()] or ["- none"]
    lines += ["", "## Dropped facts (quote failed the check)", ""]
    lines += [f"- section {d.section_id}, file `{d.file}`: {d.reason}" for d in dropped] or ["- none"]
    lines += ["", "## Files", "", "| File | Category | Bucket | Why |", "|---|---|---|---|"]
    for e in index:
        bucket_label = BUCKET_LABELS.get(e["bucket"], e["bucket"])
        reason = "; ".join(e["bucket_reasons"]) or "verified quotes"
        lines.append(f"| `{e['file']}` | {e['category']} | {bucket_label} | {reason} |")
    lines += ["", "## Steps that send data to an external AI provider", ""]
    lines += [f"- {s}" for s in steps_external] or ["- none (local-only mode)"]
    lines += ["", "## Cost / usage", "", f"- {usage}" if usage else "- not reported by the components", "",
              "## Notes", ""] + [f"- {n}" for n in notes]
    text = "\n".join(lines) + "\n"
    (output_dir / "processing_report.md").write_text(text, encoding="utf-8")
    return text
