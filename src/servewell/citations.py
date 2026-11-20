"""Request-local citation labels, with deterministic reversible source identity."""
from copy import deepcopy

from pydantic import BaseModel


def labels_for(context: list[dict]) -> dict[str, str]:
    return {f"C{index}": chunk["chunk_id"] for index, chunk in enumerate(context, 1)}


def labeled_evidence(evidence: dict) -> dict:
    """Only model-facing context uses short labels; leave caller evidence intact."""
    result = deepcopy(evidence)
    labels = labels_for(evidence.get("context", []))
    reverse = {chunk_id: label for label, chunk_id in labels.items()}
    for chunk in result.get("context", []):
        chunk["label"] = reverse[chunk.pop("chunk_id")]
    def replace(value):
        if isinstance(value, dict):
            return {key: [reverse.get(cite, cite) for cite in child] if key == "citations" else replace(child)
                    for key, child in value.items()}
        if isinstance(value, list): return [replace(child) for child in value]
        return value
    return replace(result)


def resolve_citations(response: BaseModel, labels: dict[str, str], stage: str) -> tuple[BaseModel, list[dict]]:
    """Keep unknown labels unchanged so existing grounding checks reject them."""
    records = []
    def replace(value, path):
        if isinstance(value, dict):
            resolved = {}
            for key, child in value.items():
                if key == "citations":
                    resolved[key] = []
                    for cite in child:
                        label = cite[1:-1] if cite.startswith("[") and cite.endswith("]") else cite
                        chunk_id = labels.get(label)
                        # Already-grounded IDs support internal templates and injected test transports.
                        if cite in labels.values(): chunk_id = cite
                        records.append({"stage": stage, "path": path + ".citations", "label": cite, "chunk_id": chunk_id})
                        resolved[key].append(chunk_id or cite)
                else: resolved[key] = replace(child, path + "." + key)
            return resolved
        if isinstance(value, list): return [replace(child, f"{path}[{i}]") for i, child in enumerate(value)]
        return value
    return type(response).model_validate(replace(response.model_dump(), stage)), records
