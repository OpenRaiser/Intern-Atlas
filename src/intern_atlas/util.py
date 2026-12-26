"""Shared parsing and normalization helpers."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any


VALID_EDGE_TYPES = {
    "extends",
    "improves",
    "replaces",
    "adapts",
    "combines",
    "uses_component",
    "compares",
    "background",
}

LINEAGE_EDGE_TYPES = {
    "extends",
    "improves",
    "replaces",
    "adapts",
    "combines",
    "uses_component",
}

VALID_PAPER_METHOD_RELS = {"introduces", "uses", "extends", "compares"}

VALID_METHOD_RELATIONS = {
    "variant_of",
    "component_of",
    "specializes",
    "combines",
    "optimizes",
    "inspired_by",
}

VALID_PROVENANCE = {
    "curated",
    "llm_grounded",
    "llm_abstract_only",
    "heuristic",
    "patch",
    "hosted",
    "unknown",
}

SHORT_TECH_TOKENS = {
    "ai", "rl", "qa", "cv", "ml", "dl", "ir", "kg", "fm", "s4", "v2", "v3", "v4",
    "o1", "o3", "r1", "kv", "io", "fp", "3d", "2d", "gn", "ln", "bn", "ae", "em",
}


def paper_id_for(seed: str) -> str:
    slug = slugify(seed)[:60] or "paper"
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]
    return f"local_{slug}_{digest}"


def method_id_for(name: str) -> str:
    key = method_key(name)
    slug = slugify(key)[:70] or "method"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    return f"m_{slug}_{digest}"


def slugify(value: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", value.lower()).strip("_")
    return re.sub(r"_+", "_", text)


def method_key(name: str) -> str:
    """Normalize method names (NFKC, casefold, controlled hyphen/version spacing).

    Unifies variants like 'FlashAttention-2' and 'FlashAttention 2' while preserving
    distinct version numbers ('FlashAttention 2' != 'FlashAttention 3').
    """
    text = unicodedata.normalize("NFKC", name or "").strip().casefold()
    # Normalize hyphens/underscores/slashes between alphanumeric words to single spaces
    text = re.sub(r"[\-_/+]+", " ", text)
    # Normalize version suffixes like 'v2' -> '2' only when preceded by space ('convnext v2' stays distinct from 'convnext')
    text = re.sub(r"\s+", " ", text).strip()
    return text


def tokens(text: str) -> set[str]:
    stop = {
        "the",
        "and",
        "for",
        "with",
        "from",
        "using",
        "based",
        "method",
        "methods",
        "model",
        "models",
        "paper",
        "approach",
    }
    norm = unicodedata.normalize("NFKC", text or "").lower()
    out: set[str] = set()
    for t in re.findall(r"[a-z0-9][a-z0-9-]{1,}", norm):
        if t in stop:
            continue
        if len(t) >= 3 or t in SHORT_TECH_TOKENS:
            out.add(t)
    # Extract CJK character bigrams and full contiguous spans (for <=4 char CJK terms)
    for span in re.findall(r"[\u4e00-\u9fff]{2,}", norm):
        if len(span) <= 4:
            out.add(span)
        for i in range(len(span) - 1):
            out.add(span[i : i + 2])
    return out


def to_int(value: Any) -> int | None:
    if value is None:
        return None
    match = re.search(r"\b(19\d{2}|20\d{2}|2100)\b", str(value))
    if match:
        return int(match.group(1))
    match = re.search(r"\d{4}", str(value))
    return int(match.group(0)) if match else None


def to_float(value: Any, default: float) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        out = default
    return max(0.0, min(1.0, out))


def clean(value: Any, limit: int) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).replace("\n", " ").split())
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "..."


def as_text_list(value: Any, max_items: int, item_limit: int) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw = [x.strip(" -") for x in re.split(r"\n+|;", value) if x.strip(" -")]
    elif isinstance(value, list):
        raw = value
    else:
        raw = [value]
    return [clean(x, item_limit) for x in raw[:max_items] if clean(x, item_limit)]


def parse_json_object(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        data = json.loads(match.group(0))
        return data if isinstance(data, dict) else {}

