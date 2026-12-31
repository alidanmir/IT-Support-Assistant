"""Read the three authored, fictional policy PDFs as the authoritative catalog."""
import re
from datetime import date
from pathlib import Path

from pypdf import PdfReader

POLICY_DIR = Path(__file__).resolve().parent.parent / "data" / "policies"
POLICY_IDS = ("IT-001", "IT-002", "IT-003")


def policy_pdf_path(policy_id: str) -> Path:
    if policy_id not in POLICY_IDS:
        raise KeyError(policy_id)
    return POLICY_DIR / f"{policy_id}.pdf"


def load_policy_documents() -> list[dict]:
    policies = []
    for policy_id in POLICY_IDS:
        path = policy_pdf_path(policy_id)
        reader = PdfReader(path)
        metadata = reader.metadata
        actual_id, version, updated = (metadata.subject or "").split(" | ")
        if actual_id != policy_id or not metadata.title or not version:
            raise ValueError(f"Invalid policy metadata in {path.name}")
        date.fromisoformat(updated)
        pages = []
        for number, page in enumerate(reader.pages, 1):
            raw = page.extract_text() or ""
            lines = [line.strip() for line in raw.splitlines() if line.strip()]
            # Remove repeated layout furniture, not policy requirements.
            start = next(i for i, line in enumerate(lines) if re.match(r"^\d+\.\s", line))
            section = lines[start]
            body = []
            for line in lines[start + 1:]:
                if line.startswith("Fictional enterprise policy |") or re.fullmatch(r"\d+\s*/\s*\d+", line):
                    continue
                if re.match(r"^\d+\.\d+\s", line):
                    body.append("\n\n### " + line + "\n")
                else:
                    body.append(line + " ")
            if not body:
                raise ValueError(f"Empty policy page: {policy_id}, {number}")
            pages.append({
                "page_number": number, "section": section,
                "content": ("## " + section + "".join(body)).strip(),
            })
        policies.append({
            "id": policy_id, "title": metadata.title, "version": version,
            "last_updated": updated, "source_filename": path.name,
            "content": "\n\n".join(page["content"] for page in pages),
            "pages": pages,
        })
    return policies
