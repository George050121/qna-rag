"""Validate sources, evidence, split isolation and an explicit human-review gate."""

from __future__ import annotations

import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from .schema import Case, Corpus


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def normalize(text: str) -> str:
    return " ".join(text.split())


class TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def read_document(path: Path, kind: str) -> str:
    if kind == "pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    text = path.read_text(encoding="utf-8")
    if kind == "html":
        parser = TextOnly()
        parser.feed(text)
        return " ".join(parser.parts)
    return text


def safe_path(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if Path(relative).is_absolute() or not path.is_relative_to(root.resolve()):
        raise ValueError("document path escapes dataset directory")
    return path


def load_jsonl(path: Path, model: type) -> list:
    values = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            raise ValueError(f"blank JSONL row at {path.name}:{line_number}")
        try:
            values.append(model.model_validate_json(line))
        except ValueError as exc:
            raise ValueError(f"invalid {path.name}:{line_number}: {exc}") from exc
    return values


class Dataset:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.corpus = Corpus.model_validate_json((root / "corpus.json").read_text())
        self.cases: list[Case] = load_jsonl(root / "cases.jsonl", Case)
        if not self.cases:
            raise ValueError("dataset has no cases")
        self.documents = {d.id: d for d in self.corpus.documents}
        self.spans = {s.id: s for s in self.corpus.spans}
        if len(self.documents) != len(self.corpus.documents):
            raise ValueError("duplicate document IDs")
        if len(self.spans) != len(self.corpus.spans):
            raise ValueError("duplicate span IDs")
        self._validate()
        self.sha256 = digest(
            canonical(
                {
                    "corpus": self.corpus.model_dump(),
                    "cases": [c.model_dump() for c in self.cases],
                }
            )
        )

    def _validate(self) -> None:
        texts = {}
        for doc in self.documents.values():
            path = safe_path(self.root, doc.path)
            if digest(path.read_bytes()) != doc.sha256:
                raise ValueError(f"source hash mismatch: {doc.id}")
            texts[doc.id] = normalize(read_document(path, doc.format))
        for span in self.spans.values():
            doc = self.documents.get(span.document_id)
            if doc is None or doc.sha256 != span.version_sha256:
                raise ValueError(f"unknown source version: {span.id}")
            if normalize(span.text) not in texts[doc.id]:
                raise ValueError(f"evidence text absent from source: {span.id}")
            if doc.format == "pdf":
                from pypdf import PdfReader

                if not re.fullmatch(r"page:[1-9][0-9]*", span.locator):
                    raise ValueError(f"PDF span needs a one-based page: {span.id}")
                pages = PdfReader(safe_path(self.root, doc.path)).pages
                index = int(span.locator.removeprefix("page:")) - 1
                if index >= len(pages) or normalize(span.text) not in normalize(
                    pages[index].extract_text() or ""
                ):
                    raise ValueError(f"PDF span absent from declared page: {span.id}")
        ids: set[str] = set()
        groups: dict[str, str] = {}
        questions: set[str] = set()
        for case in self.cases:
            if case.id in ids:
                raise ValueError(f"duplicate case ID: {case.id}")
            ids.add(case.id)
            question = re.sub(r"\W+", " ", case.question).strip().casefold()
            if question in questions:
                raise ValueError(f"duplicate normalized question: {case.id}")
            questions.add(question)
            if groups.setdefault(case.group_id, case.split) != case.split:
                raise ValueError(f"paraphrase group crosses splits: {case.group_id}")
            for evidence in case.evidence:
                span = self.spans.get(evidence.span_id)
                if span is None:
                    raise ValueError(f"unknown span: {evidence.span_id}")
                if self.documents[span.document_id].pack != case.pack:
                    raise ValueError(f"evidence crosses course packs: {case.id}")
            if (
                case.review.status == "approved"
                and case.review.subject_sha256 != self.review_digest(case)
            ):
                raise ValueError(f"label review is stale or unbound: {case.id}")

    def review_digest(self, case: Case) -> str:
        return digest(
            canonical(
                {
                    "case": case.model_dump(exclude={"review"}),
                    "corpus_sha256": digest(canonical(self.corpus.model_dump())),
                }
            )
        )

    def summary(self) -> dict:
        return {
            "dataset_sha256": self.sha256,
            "cases": len(self.cases),
            "packs": sorted({c.pack for c in self.cases}),
            "splits": {
                s: sum(c.split == s for c in self.cases) for s in ("dev", "test")
            },
            "unanswerable": sum(not c.answerable for c in self.cases),
            "adversarial_or_conflicting": sum(
                bool({"adversarial", "conflicting"} & set(c.tags)) for c in self.cases
            ),
            "human_approved": sum(c.review.status == "approved" for c in self.cases),
            "formats": sorted({d.format for d in self.documents.values()}),
        }

    def require_frozen(self) -> dict:
        lock = json.loads((self.root / "dataset.lock.json").read_text())
        if lock.get("dataset_sha256") != self.sha256:
            raise ValueError("frozen dataset changed; create a new dataset version")
        self.check_release_requirements()
        return lock

    def check_release_requirements(self) -> None:
        summary = self.summary()
        if (
            summary["cases"] != 120
            or summary["splits"] != {"dev": 60, "test": 60}
            or len(summary["packs"]) != 3
            or summary["unanswerable"] < 30
            or summary["adversarial_or_conflicting"] < 15
            or set(summary["formats"]) != {"html", "markdown", "pdf", "historical_qa"}
        ):
            raise ValueError("dataset does not meet the M1A release counts/formats")
        if summary["human_approved"] != summary["cases"]:
            raise ValueError("human label review is incomplete; dataset remains draft")
        if any(c.review.subject_sha256 != self.review_digest(c) for c in self.cases):
            raise ValueError("human label review is stale or unbound")

    def freeze(self, reviewer: str) -> Path:
        self.check_release_requirements()
        if not reviewer.strip():
            raise ValueError("freeze requires the responsible human reviewer's name")
        path = self.root / "dataset.lock.json"
        with path.open("x", encoding="utf-8") as out:
            json.dump(
                {**self.summary(), "schema_version": "1.0", "frozen_by": reviewer},
                out,
                indent=2,
            )
            out.write("\n")
        return path
