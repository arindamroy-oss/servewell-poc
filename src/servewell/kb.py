"""Section-based immutable KB chunks with source lines and stable identifiers."""
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from .config import DATASET

CHUNKER_VERSION = "headings-v1"


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    heading: str
    body: str
    start_line: int
    end_line: int

    @property
    def text(self) -> str:
        return f"{self.title}\n{self.heading}\n{self.body}"


def chunk_document(doc_id: str, text: str) -> list[Chunk]:
    lines = text.splitlines()
    title = next((line.lstrip("# ") for line in lines if line.startswith("# ")), doc_id)
    boundaries = [0] + [i for i, line in enumerate(lines) if i > 0 and re.match(r"^#{2,3} ", line)] + [len(lines)]
    chunks, parent, occurrences = [], "Overview", {}
    for start, end in zip(boundaries, boundaries[1:]):
        body = "\n".join(lines[start:end]).strip()
        if not body:
            continue
        first = lines[start]
        if first.startswith("## "):
            parent = first[3:]
            heading = parent
        elif first.startswith("### "):
            heading = parent + " / " + first[4:]
        else:
            heading = "Overview"
        digest = hashlib.sha256((heading + "\n" + body).encode()).hexdigest()[:12]
        occurrences[digest] = occurrences.get(digest, 0) + 1
        chunk_id = f"{doc_id}#{digest}-{occurrences[digest]}"
        chunks.append(Chunk(chunk_id, doc_id, title, heading, body, start+1, end))
    return chunks


def load_chunks(dataset: Path = DATASET) -> list[Chunk]:
    kb = dataset / "kb"
    return [chunk for path in sorted(kb.rglob("*.md"))
            for chunk in chunk_document(path.relative_to(kb).as_posix(), path.read_text(encoding="utf-8"))]


def kb_fingerprint(dataset: Path = DATASET) -> str:
    kb = dataset / "kb"
    digest = hashlib.sha256()
    for path in sorted(p for p in kb.rglob("*") if p.is_file()):
        digest.update(path.relative_to(kb).as_posix().encode())
        digest.update(b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()
