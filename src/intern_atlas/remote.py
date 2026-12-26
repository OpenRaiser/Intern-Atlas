"""Small client for the hosted Intern Atlas API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import re
import threading
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

import httpx


DEFAULT_HOSTED_BASE_URL = "https://intern-atlas.opendatalab.org.cn/api"

_GENERIC_MODIFIERS = {
    "a", "an", "and", "based", "better", "by", "deep", "efficient", "exact", "fast",
    "faster", "for", "from", "general", "high", "improved", "in", "large", "modern",
    "neural", "new", "of", "on", "optimal", "over", "scalable", "simple", "to",
    "towards", "unified", "using", "via", "with",
}
_HEAD_NOUNS = {
    "adaptation", "alignment", "architecture", "attention", "backbone", "backbones",
    "learning", "mechanism", "model", "models", "network", "networks", "optimization",
    "pretraining", "reasoning", "search", "serving", "training", "transformer",
    "transformers", "tuning",
}
_VERSION_RE = re.compile(r"^(?:v?\d+(?:\.\d+)?|xl|xxl|tiny|small|base|large)$", re.IGNORECASE)
_COMPOUND_PHRASES = [
    (re.compile(r"\blong\s+context\b", re.IGNORECASE), "long-context"),
    (re.compile(r"\bmulti\s+head\b", re.IGNORECASE), "multi-head"),
    (re.compile(r"\bself\s+attention\b", re.IGNORECASE), "self-attention"),
    (re.compile(r"\bcross\s+attention\b", re.IGNORECASE), "cross-attention"),
    (re.compile(r"\bflash\s+attention\b", re.IGNORECASE), "FlashAttention"),
    (re.compile(r"\bgrouped\s+query\b", re.IGNORECASE), "grouped-query"),
    (re.compile(r"\bmulti\s+query\b", re.IGNORECASE), "multi-query"),
    (re.compile(r"\blow\s+rank\b", re.IGNORECASE), "low-rank"),
    (re.compile(r"\bparameter\s+efficient\b", re.IGNORECASE), "parameter-efficient"),
]
_GENERIC_HOSTED_METHODS = {
    "adam", "adamw", "attention", "attention mechanism", "backpropagation",
    "batch normalization", "classification", "cnn", "convolutional neural network",
    "cross-entropy", "deep learning", "dropout", "feature extraction", "image",
    "layer normalization", "loss function", "mlp", "multilayer perceptron",
    "neural network", "neural networks", "optimization", "positional encoding",
    "regularization", "relu", "sgd", "softmax", "supervised learning",
}
_MODE_DEFAULTS = {
    "light": {"max_papers": 12, "max_edges": 18, "depth": 0},
    "balanced": {"max_papers": 24, "max_edges": 50, "depth": 1},
    "deep": {"max_papers": 60, "max_edges": 150, "depth": 2},
}
_LINEAGE_PRIORITY = {
    "improves": 3,
    "extends": 3,
    "replaces": 3,
    "adapts": 3,
    "combines": 2,
    "uses_component": 2,
    "compares": 0,
}


def _safe_confidence(raw: Any, default: float = 0.75) -> float:
    if raw is None or raw == "":
        return default
    try:
        return max(0.0, min(1.0, float(raw)))
    except (TypeError, ValueError):
        return default


def normalize_hosted_base_url(base_url: str) -> str:
    """Accept either the website root or the API root."""
    cleaned = base_url.strip().rstrip("/")
    parts = urlsplit(cleaned)
    if not parts.scheme or not parts.netloc:
        return cleaned
    path = parts.path.rstrip("/")
    if path in {"", "/"}:
        path = "/api"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _should_bypass_env_proxy(base_url: str) -> bool:
    """Bypass overseas HTTP_PROXY for domestic .cn / localhost targets unless forced."""
    if os.getenv("INTERN_ATLAS_USE_ENV_PROXY", "").strip().lower() in {"1", "true", "yes"}:
        return False
    host = (urlsplit(base_url).hostname or "").lower()
    if not host:
        return False
    return host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".cn")


def _is_proper_method_token(tok: str) -> bool:
    clean = tok.strip(",;:/()")
    if len(clean) < 2:
        return False
    if clean.lower() in _GENERIC_MODIFIERS or clean.lower() in _HEAD_NOUNS:
        return False
    # CamelCase, ALLCAPS acronym (VGG, LoRA, GRPO, RLHF, DPO, ViT, RoPE, MLA), or hyphenated technical term
    has_upper_after_start = any(ch.isupper() for ch in clean[1:])
    is_acronym = clean.isupper() and len(clean) >= 2
    is_capitalized_entity = clean[0].isupper() and len(clean) >= 3
    return has_upper_after_start or is_acronym or is_capitalized_entity


def plan_hosted_query_shards(query: str) -> list[str]:
    """Split multi-entity bags into fast indexed shards while keeping natural 1-2 word phrases intact."""
    normalized = query.strip()
    if not normalized:
        return []
    for pat, repl in _COMPOUND_PHRASES:
        normalized = pat.sub(repl, normalized)

    raw_tokens = [t.strip(",;:/") for t in normalized.split() if t.strip(",;:/")]
    if not raw_tokens:
        return [query.strip()]

    # Keep version suffixes attached (e.g. "ConvNeXt V2", "DeepSeek V2")
    tokens: list[str] = []
    for tok in raw_tokens:
        if tokens and _VERSION_RE.match(tok):
            tokens[-1] = f"{tokens[-1]} {tok}"
        else:
            tokens.append(tok)

    if len(tokens) == 1:
        return tokens

    if len(tokens) == 2:
        # Keep natural 2-word concepts together ("efficient attention", "vision transformer", "Swin Transformer")
        if tokens[1].lower() in _HEAD_NOUNS or tokens[0].lower() in _GENERIC_MODIFIERS:
            return [f"{tokens[0]} {tokens[1]}"]
        if _is_proper_method_token(tokens[0]) and _is_proper_method_token(tokens[1]):
            return tokens
        return [f"{tokens[0]} {tokens[1]}"]

    # 3+ tokens: avoid 4.5s upstream full-table scan by sharding into distinct method terms
    proper = []
    seen: set[str] = set()
    for tok in tokens:
        key = tok.lower()
        if key not in seen and (_is_proper_method_token(tok) or "-" in tok):
            seen.add(key)
            proper.append(tok)
    if len(proper) >= 2:
        return proper[:4]

    meaningful = [t for t in tokens if t.lower() not in _GENERIC_MODIFIERS]
    if not meaningful:
        return [" ".join(tokens[:2])]
    if len(meaningful) <= 2:
        if len(meaningful) == 2 and ("-" in meaningful[0] or "-" in meaningful[1]):
            return meaningful
        return [" ".join(meaningful)]
    # Pair final modifier + head noun, plus leading technical keyword
    shards: list[str] = []
    for cand in (meaningful[0], " ".join(meaningful[-2:])):
        if cand.lower() not in {s.lower() for s in shards}:
            shards.append(cand)
    return shards[:3]


_MALFORMED_STUB_PREFIX_RE = re.compile(
    r"^(?:fig(?:ure)?\.?\s*\d+|table\s*\d+|alg(?:orithm)?\.?\s*\d+|sec(?:tion)?\.?\s*\d+|appendix\b|\d+[\.\)]?\s+[a-z])",
    re.IGNORECASE,
)
_MALFORMED_STUB_NOISE_RE = re.compile(
    r"(?:\bet\s+al\.,?\s*20\d\d\b|[†‡±]|\d+\.\d+\s*[–\-—]\s*|\bwhile\s+the\b|\brespectively\s*\.?$|\bare\s+reference\s+ones\b|\bconfidence\s+distributions\s+of\b)",
    re.IGNORECASE,
)


def is_malformed_hosted_stub(paper_id: str, paper: dict[str, Any]) -> bool:
    """Detect mis-parsed PDF figure captions, table rows, and body fragments in hosted stub: entries."""
    is_stub = paper_id.startswith("stub:") or str(paper.get("status") or "").lower() == "stub"
    if not is_stub:
        return False
    title = str(paper.get("title") or "").strip()
    if len(title) < 8 or len(title) > 220:
        return True
    if _MALFORMED_STUB_PREFIX_RE.search(title):
        return True
    if _MALFORMED_STUB_NOISE_RE.search(title):
        return True
    # Two or more decimal benchmark scores inside a stub title indicate a parsed results-table row
    if len(re.findall(r"\b\d+\.\d+\b", title)) >= 2:
        return True
    return False


def _clean_hosted_venue(venue: Any, year: Any) -> str:
    raw = str(venue or "").strip()
    if not raw:
        return ""
    raw = re.sub(r"^(?:Conference|Journal|Workshop)\s+", "", raw, flags=re.IGNORECASE).strip()
    if year:
        yr_str = str(year).strip()
        if raw.endswith(f" {yr_str}"):
            raw = raw[: -len(yr_str)].strip()
    return raw


def hydrate_hosted_subgraph(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize hosted /query or /neighborhood subgraph so papers carry hydrated methods & clean venues."""
    if not isinstance(raw, dict):
        return {"papers": {}, "methods": {}, "edges": []}
    methods_raw = raw.get("methods")
    method_lookup: dict[str, dict[str, Any]] = {}
    if isinstance(methods_raw, dict):
        method_lookup = {str(k): v for k, v in methods_raw.items() if isinstance(v, dict)}
    elif isinstance(methods_raw, list):
        for item in methods_raw:
            if isinstance(item, dict) and item.get("method_id"):
                method_lookup[str(item["method_id"])] = item

    papers_raw = raw.get("papers") or {}
    if isinstance(papers_raw, list):
        papers_iter = [(str(p.get("paper_id") or ""), p) for p in papers_raw if isinstance(p, dict)]
    elif isinstance(papers_raw, dict):
        papers_iter = [(str(k), v) for k, v in papers_raw.items() if isinstance(v, dict)]
    else:
        papers_iter = []

    papers_out: dict[str, dict[str, Any]] = {}
    for pid, p in papers_iter:
        if not pid or is_malformed_hosted_stub(pid, p):
            continue
        p_copy = dict(p)
        p_copy["paper_id"] = pid
        p_copy["venue"] = _clean_hosted_venue(p_copy.get("venue"), p_copy.get("year"))
        if not isinstance(p_copy.get("methods"), list) or not p_copy["methods"]:
            title_lc = str(p_copy.get("title") or "").lower()
            hydrated = []
            for mid in p_copy.get("method_ids") or []:
                m_info = method_lookup.get(str(mid))
                cname = (m_info or {}).get("canonical_name") or str(mid).replace("_", " ").strip()
                if cname:
                    is_origin = (m_info or {}).get("origin_paper_id") == pid
                    aliases = [cname] + list((m_info or {}).get("aliases") or [])
                    in_title = any(str(a).lower() in title_lc for a in aliases if len(str(a)) >= 3)
                    is_generic = cname.lower() in _GENERIC_HOSTED_METHODS
                    hydrated.append(
                        (
                            (2 if is_origin else (1 if in_title and not is_generic else (0 if not is_generic else -1))),
                            {
                                "method_id": str(mid),
                                "canonical_name": cname,
                                "relationship": "introduces" if is_origin else "uses",
                                "description": (m_info or {}).get("description") or "",
                            },
                        )
                    )
            hydrated.sort(key=lambda item: item[0], reverse=True)
            p_copy["methods"] = [item[1] for item in hydrated]
        papers_out[pid] = p_copy

    # Deduplicate near-identical paper editions (e.g. arXiv preprint + published ICLR/ICML version, or stub + full)
    def _edition_rank(pid: str, p: dict[str, Any]) -> tuple[int, int, int]:
        is_full = 0 if (pid.startswith("stub:") or str(p.get("status") or "").lower() == "stub") else 1
        ven = str(p.get("venue") or "").lower()
        is_published_venue = 1 if (ven and not ven.startswith("arxiv")) else 0
        return (is_full, is_published_venue, int(p.get("citation_count") or 0))

    title_groups: dict[str, str] = {}
    id_remap: dict[str, str] = {}
    dedup_papers: dict[str, dict[str, Any]] = {}
    for pid, p in sorted(papers_out.items(), key=lambda kv: _edition_rank(kv[0], kv[1]), reverse=True):
        tnorm = re.sub(r"[^a-z0-9]+", "", str(p.get("title") or "").lower())
        if len(tnorm) >= 22 and tnorm in title_groups:
            id_remap[pid] = title_groups[tnorm]
            continue
        if len(tnorm) >= 22:
            title_groups[tnorm] = pid
        dedup_papers[pid] = p
    papers_out = dedup_papers

    raw_edges = [
        e for e in (raw.get("edges") or raw.get("evolution_edges") or raw.get("method_edges") or [])
        if isinstance(e, dict)
    ]
    # Sort by substantive lineage priority & confidence BEFORE endpoint dedup so an earlier
    # 'compares' edge can never shadow an 'improves'/'extends' edge between the same papers.
    raw_edges.sort(
        key=lambda e: (
            _LINEAGE_PRIORITY.get(str(e.get("edge_type") or "").strip().lower(), 1),
            _safe_confidence(e.get("confidence"), 0.75),
        ),
        reverse=True,
    )
    edges_out: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str]] = set()
    for e in raw_edges:
        src = id_remap.get(str(e.get("source_paper_id") or e.get("source_id") or "").strip()) or str(e.get("source_paper_id") or e.get("source_id") or "").strip()
        tgt = id_remap.get(str(e.get("target_paper_id") or e.get("target_id") or "").strip()) or str(e.get("target_paper_id") or e.get("target_id") or "").strip()
        etype = str(e.get("edge_type") or "").strip()
        if not src or not tgt or src == tgt or etype == "background":
            continue
        if papers_out and (src not in papers_out or tgt not in papers_out):
            continue
        if (src, tgt) in seen_edges:
            continue
        seen_edges.add((src, tgt))
        ec = dict(e)
        ec["source_paper_id"] = src
        ec["target_paper_id"] = tgt
        if not ec.get("dimension"):
            dims = ec.get("dimensions")
            ec["dimension"] = str(dims[0]) if isinstance(dims, list) and dims else ""
        ec["confidence"] = _safe_confidence(ec.get("confidence"), 0.75)
        ec.setdefault("provenance", "hosted")
        edges_out.append(ec)

    out = dict(raw)
    if raw.get("center_id") in id_remap:
        out["center_id"] = id_remap[str(raw["center_id"])]
    out["papers"] = papers_out
    out["methods"] = method_lookup
    out["edges"] = edges_out
    return out


def _assemble_prompt_context(query: str, papers: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    paper_by_id = {p["paper_id"]: p for p in papers}
    lines = [
        "Use this Intern Atlas hosted evidence pack to ground research analysis.",
        f"Research query: {query}",
        "",
        "Papers:",
    ]
    sorted_papers = sorted(papers, key=lambda x: (x.get("year") or 9999, str(x.get("title") or "")))
    for idx, p in enumerate(sorted_papers[:30], 1):
        m_names = ", ".join(m.get("canonical_name", "") for m in (p.get("methods") or [])[:4] if m.get("canonical_name"))
        lines.append(f"{idx}. [{p.get('year') or '—'}] {p.get('title') or p['paper_id']} ({p['paper_id']})" + (f": {m_names}" if m_names else ""))
    if edges:
        lines.extend(["", "Method-evolution edges:"])
        for idx, e in enumerate(edges[:40], 1):
            older = paper_by_id.get(e["target_paper_id"], {}).get("title") or e["target_paper_id"]
            newer = paper_by_id.get(e["source_paper_id"], {}).get("title") or e["source_paper_id"]
            lines.append(
                f"{idx}. {older} -> {newer}: {e.get('edge_type', 'extends')}; "
                f"bottleneck={e.get('bottleneck', '')}; mechanism={e.get('mechanism', '')}"
            )
    return "\n".join(lines)


class InternAtlasClient:
    def __init__(
        self,
        base_url: str | None = None,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 45.0,
    ) -> None:
        configured_base_url = base_url or os.getenv("INTERN_ATLAS_REMOTE_BASE_URL") or DEFAULT_HOSTED_BASE_URL
        self.base_url = normalize_hosted_base_url(configured_base_url)
        self.api_key = api_key if api_key is not None else (os.getenv("INTERN_ATLAS_API_KEY") or os.getenv("INTERN_ATLAS_REMOTE_API_KEY"))
        self._timeout = timeout_seconds
        self._bypass_proxy = _should_bypass_env_proxy(self.base_url)
        self._swap_lock = threading.Lock()
        self._client = self._make_http_client(trust_env=not self._bypass_proxy)

    def _make_http_client(self, *, trust_env: bool) -> httpx.Client:
        return httpx.Client(
            timeout=self._timeout,
            trust_env=trust_env,
            headers={"Accept-Encoding": "gzip, deflate"},
            limits=httpx.Limits(max_keepalive_connections=16, max_connections=32, keepalive_expiry=60.0),
        )

    def close(self) -> None:
        self._client.close()

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = self.base_url + path
        req_headers = self._headers()
        try:
            res = self._client.request(method, url, headers=req_headers, params=params, json=json_body)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            # Fallback to environment proxy if direct outbound socket is blocked
            if not self._bypass_proxy:
                raise
            with self._swap_lock:
                if self._bypass_proxy:
                    old = self._client
                    self._bypass_proxy = False
                    self._client = self._make_http_client(trust_env=True)
                    old.close()
            res = self._client.request(method, url, headers=req_headers, params=params, json=json_body)
        res.raise_for_status()
        return res.json()

    def health(self) -> dict[str, Any]:
        return self._get("/health")  # type: ignore[return-value]

    def manifest(self) -> dict[str, Any]:
        return self._get("")  # type: ignore[return-value]

    def stats(self) -> dict[str, Any]:
        return self._get("/stats")  # type: ignore[return-value]

    def list_papers(
        self,
        *,
        status: str | None = None,
        tier: str | None = None,
        paper_type: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        params = {"offset": str(offset), "limit": str(limit)}
        if status:
            params["status"] = status
        if tier:
            params["tier"] = tier
        if paper_type:
            params["type"] = paper_type
        return self._get("/papers", params=params)  # type: ignore[return-value]

    def search_papers(self, q: str, *, limit: int = 30) -> list[dict[str, Any]]:
        return self._get("/papers/search", params={"q": q, "limit": str(limit)})  # type: ignore[return-value]

    def get_paper(self, paper_id: str) -> dict[str, Any]:
        return self._get(f"/papers/{quote(paper_id, safe='')}")  # type: ignore[return-value]

    def unified_search(
        self,
        query: str,
        *,
        search_type: str = "auto",
        limit: int = 20,
        include_subgraph: bool = False,
    ) -> dict[str, Any]:
        return self._post(
            "/search",
            {
                "query": query,
                "type": search_type,
                "limit": limit,
                "include_subgraph": include_subgraph,
            },
        )

    def query_subgraph(self, query: str, *, max_nodes: int = 30) -> dict[str, Any]:
        raw = self._post("/query", {"query": query, "max_nodes": max_nodes})
        return hydrate_hosted_subgraph(raw)

    @staticmethod
    def _norm_alnum(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", text.lower())

    @classmethod
    def _pick_anchor_paper_id(cls, term: str, candidates: list[dict[str, Any]]) -> str | None:
        term_clean = term.strip().lower()
        term_norm = cls._norm_alnum(term)
        if not term_norm:
            return None
        word_re = re.compile(rf"(?<![a-z0-9]){re.escape(term_clean)}(?![a-z0-9])", re.IGNORECASE)
        best_id: str | None = None
        best_score = -1.0
        for p in candidates:
            if not isinstance(p, dict):
                continue
            pid = str(p.get("paper_id") or "").strip()
            if not pid or is_malformed_hosted_stub(pid, p):
                continue
            title = str(p.get("title") or "").strip()
            title_lc = title.lower()
            title_prefix = title_lc.split(":", 1)[0].split(" - ", 1)[0].strip()
            prefix_norm = cls._norm_alnum(title_prefix)

            score = 0.0
            if prefix_norm == term_norm or title_lc.startswith(f"{term_clean}:") or title_lc.startswith(f"{term_clean} "):
                score += 50.0
            elif term_norm and len(term_norm) >= 4 and term_norm in prefix_norm:
                score += 30.0
            elif word_re.search(title):
                score += 18.0
            elif term_norm in cls._norm_alnum(title):
                score += 8.0

            if score <= 0:
                continue
            if not pid.startswith("stub:") and str(p.get("status") or "full").lower() != "stub":
                score += 15.0
            score += min(8.0, float(p.get("citation_count") or 0) / 100.0)
            if score > best_score:
                best_score = score
                best_id = pid
        return best_id if best_score >= 20.0 else None

    def _resolve_single_shard_subgraph(self, term: str, *, max_nodes: int, depth: int) -> dict[str, Any]:
        clean = term.strip()
        words = clean.split()
        norm_term = self._norm_alnum(clean)

        # For specific model/paper identifiers (single token, hyphenated name, or title with ':'),
        # probe /methods (~85ms) first: if absent from the 8,155 canonical methods (e.g. "pifold", "KW-Design"),
        # resolve the eponymous full paper and center directly on its neighborhood instead of scanning 3.17M stubs!
        should_probe_method = (
            len(norm_term) >= 3
            and (len(words) == 1 or ":" in clean or (len(words) == 2 and _VERSION_RE.match(words[1]) is not None))
            and clean.lower() not in _HEAD_NOUNS
        )
        if should_probe_method:
            try:
                m_hits = self.search_methods(clean, limit=5)
            except Exception:
                m_hits = []
            matched_canonical = False
            for m in m_hits or []:
                if not isinstance(m, dict):
                    continue
                names = [str(m.get("canonical_name") or ""), str(m.get("method_id") or "")] + [
                    str(a) for a in (m.get("aliases") or [])
                ]
                if any(norm_term in self._norm_alnum(n) or (len(self._norm_alnum(n)) >= 3 and self._norm_alnum(n) in norm_term) for n in names):
                    matched_canonical = True
                    break
            if not matched_canonical:
                try:
                    p_hits = self.search_papers(clean, limit=8)
                except Exception:
                    p_hits = []
                anchor_id = self._pick_anchor_paper_id(clean, p_hits if isinstance(p_hits, list) else [])
                if anchor_id:
                    nb_depth = 2 if depth >= 2 else (1 if depth >= 1 else 1)
                    sg = self.paper_neighborhood(anchor_id, depth=nb_depth, limit=max_nodes)
                    sg["center_id"] = anchor_id
                    sg["_actual_depth"] = nb_depth
                    return sg

        sg = self.query_subgraph(clean, max_nodes=max_nodes)
        sg["_actual_depth"] = None
        # Safety net: if /query returned center_id=None (unindexed scan) and one paper is an exact eponymous anchor,
        # pivot to its clean neighborhood so disconnected noise & off-topic 1-hop hubs are eliminated.
        if not sg.get("center_id"):
            anchor_id = self._pick_anchor_paper_id(clean, list((sg.get("papers") or {}).values()))
            if anchor_id:
                try:
                    nb_depth = 2 if depth >= 2 else 1
                    nb = self.paper_neighborhood(anchor_id, depth=nb_depth, limit=max_nodes)
                    if len(nb.get("edges") or []) >= len(sg.get("edges") or []):
                        nb["center_id"] = anchor_id
                        nb["_actual_depth"] = nb_depth
                        return nb
                except Exception:
                    pass
                sg["center_id"] = anchor_id
        return sg

    def _fast_sharded_subgraph(self, query: str, *, target_nodes: int, depth: int = 1) -> dict[str, Any]:
        shards = plan_hosted_query_shards(query)
        clamped_nodes = max(12, min(80, target_nodes))
        if len(shards) <= 1:
            term = shards[0] if shards else query
            return self._resolve_single_shard_subgraph(term, max_nodes=clamped_nodes, depth=depth)

        per_shard = max(8, min(32, (target_nodes + len(shards) - 1) // len(shards) + 4))

        def fetch_shard(term: str) -> tuple[dict[str, Any] | None, Exception | None]:
            try:
                return self._resolve_single_shard_subgraph(term, max_nodes=per_shard, depth=1), None
            except Exception as exc:
                return None, exc

        with ThreadPoolExecutor(max_workers=min(4, len(shards))) as pool:
            results = list(pool.map(fetch_shard, shards))

        parts = [res for res, err in results if res is not None]
        errors = [(shards[i], err) for i, (_, err) in enumerate(results) if err is not None]
        # Never turn a total upstream outage into a silent empty 200 success!
        if not parts and errors:
            raise errors[0][1]

        merged_papers: dict[str, dict[str, Any]] = {}
        merged_methods: dict[str, dict[str, Any]] = {}
        all_edges: list[dict[str, Any]] = []
        for part in parts:
            merged_papers.update(part.get("papers") or {})
            merged_methods.update(part.get("methods") or {})
            all_edges.extend(part.get("edges") or [])

        # Rank before dedup so substantive lineage edges never lose to 'compares' across shards
        all_edges.sort(
            key=lambda e: (
                _LINEAGE_PRIORITY.get(str(e.get("edge_type") or "").lower(), 1),
                _safe_confidence(e.get("confidence"), 0.0),
            ),
            reverse=True,
        )
        merged_edges: list[dict[str, Any]] = []
        seen_edges: set[tuple[str, str]] = set()
        for e in all_edges:
            k = (e["source_paper_id"], e["target_paper_id"])
            if k not in seen_edges:
                seen_edges.add(k)
                merged_edges.append(e)

        out: dict[str, Any] = {
            "papers": merged_papers,
            "methods": merged_methods,
            "edges": merged_edges,
            "_actual_depth": 1,
        }
        if errors:
            out["_partial"] = True
            out["_warnings"] = [f"shard {term!r} failed: {exc}" for term, exc in errors]
        return out

    def evidence_context(
        self,
        query: str,
        *,
        max_papers: int | None = None,
        max_edges: int | None = None,
        mode: str = "balanced",
        depth: int | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        edge_type: str | None = None,
        method: str | None = None,
        include_prompt_context: bool = True,
        engine: str = "auto",
    ) -> dict[str, Any]:
        preset = _MODE_DEFAULTS.get(mode, _MODE_DEFAULTS["balanced"])
        eff_depth = preset["depth"] if depth is None else max(0, min(4, int(depth)))
        eff_max_papers = max(1, min(100, preset["max_papers"] if max_papers is None else int(max_papers)))
        eff_max_edges = max(0, min(300, preset["max_edges"] if max_edges is None else int(max_edges)))

        # Fast path (~120-280ms vs ~7,200ms on /v1/evidence/context): use indexed /query subgraph + local hydration
        if engine != "native":
            search_focus = f"{query} {method}".strip() if method and method.lower() not in query.lower() else query
            oversample = min(80, max(eff_max_papers + 8, int(eff_max_papers * 1.4)))
            try:
                sg = self._fast_sharded_subgraph(search_focus, target_nodes=oversample, depth=eff_depth)
                return self._pack_from_hosted_subgraph(
                    query=query,
                    sg=sg,
                    mode=mode,
                    depth=eff_depth,
                    max_papers=eff_max_papers,
                    max_edges=eff_max_edges,
                    year_from=year_from,
                    year_to=year_to,
                    edge_type=edge_type,
                    method=method,
                    include_prompt_context=include_prompt_context,
                    engine="fast",
                )
            except httpx.HTTPStatusError as exc:
                if engine == "fast" or exc.response.status_code not in {404, 405, 422}:
                    raise

        # Fallback for custom deployments exposing only /v1/evidence/context or /assist/context
        payload: dict[str, Any] = {
            "query": query,
            "max_papers": eff_max_papers,
            "max_edges": eff_max_edges,
            "mode": mode,
            "include_prompt_context": include_prompt_context,
            "depth": eff_depth,
        }
        if year_from is not None:
            payload["year_from"] = year_from
        if year_to is not None:
            payload["year_to"] = year_to
        if edge_type:
            payload["edge_type"] = edge_type
        if method:
            payload["method"] = method
        try:
            raw = self._post("/v1/evidence/context", payload)
            return self._normalize_legacy_evidence_response(query, raw, payload)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in {404, 405}:
                raise
        raw = self.assist_context(
            query,
            budget=mode,
            use_mcts=False,
            token_budget=6000,
            max_seeds=min(eff_max_papers, 30),
            max_edges=min(eff_max_edges, 200),
        )
        return self._normalize_legacy_evidence_response(query, raw, payload)

    def _pack_from_hosted_subgraph(
        self,
        *,
        query: str,
        sg: dict[str, Any],
        mode: str,
        depth: int,
        max_papers: int,
        max_edges: int,
        year_from: int | None,
        year_to: int | None,
        edge_type: str | None,
        method: str | None,
        include_prompt_context: bool,
        engine: str = "fast",
    ) -> dict[str, Any]:
        papers_map: dict[str, dict[str, Any]] = sg.get("papers") or {}
        edges_all: list[dict[str, Any]] = sg.get("edges") or []

        # Filter papers by year & method
        method_lc = method.strip().lower() if method else ""
        filtered_ids: set[str] = set()
        for pid, p in papers_map.items():
            yr = p.get("year")
            if year_from is not None and (not isinstance(yr, int) or yr < year_from):
                continue
            if year_to is not None and (not isinstance(yr, int) or yr > year_to):
                continue
            if method_lc:
                p_methods = " ".join(m.get("canonical_name", "") for m in (p.get("methods") or [])).lower()
                if method_lc not in p_methods and method_lc not in str(p.get("title") or "").lower():
                    continue
            filtered_ids.add(pid)

        # Filter edges by endpoints & edge_type
        et_lc = edge_type.strip().lower() if edge_type else ""
        cand_edges = [
            e
            for e in edges_all
            if e["source_paper_id"] in filtered_ids
            and e["target_paper_id"] in filtered_ids
            and (not et_lc or str(e.get("edge_type") or "").lower() == et_lc)
        ]
        cand_edges.sort(
            key=lambda e: (
                _LINEAGE_PRIORITY.get(str(e.get("edge_type") or "").lower(), 1),
                float(e.get("confidence") or 0.0),
                e["source_paper_id"],
                e["target_paper_id"],
            ),
            reverse=True,
        )

        # Score papers by anchor proximity + query relevance + graph connectivity, penalizing bare stubs
        center_id = str(sg.get("center_id") or "").strip()
        center_neighbors: set[str] = set()
        q_terms = [t.lower() for t in re.split(r"[\s\-_/]+", query) if len(t) >= 2 and t.lower() not in _GENERIC_MODIFIERS]
        deg: dict[str, int] = {}
        for e in cand_edges:
            s_id, t_id = e["source_paper_id"], e["target_paper_id"]
            deg[s_id] = deg.get(s_id, 0) + 1
            deg[t_id] = deg.get(t_id, 0) + 1
            if center_id:
                if s_id == center_id:
                    center_neighbors.add(t_id)
                elif t_id == center_id:
                    center_neighbors.add(s_id)

        scored_ids: list[tuple[float, str]] = []
        seed_ids: set[str] = set()
        for pid in sorted(filtered_ids):
            p = papers_map[pid]
            hay = f"{p.get('title') or ''} {' '.join(m.get('canonical_name', '') for m in (p.get('methods') or []))}".lower()
            hits = sum(1 for t in q_terms if t in hay)
            if hits > 0 or pid == center_id:
                seed_ids.add(pid)
            is_stub = pid.startswith("stub:") or str(p.get("status") or "").lower() == "stub"
            score = (
                (1000.0 if pid == center_id else 0.0)
                + (14.0 if pid in center_neighbors else 0.0)
                + hits * 5.0
                + deg.get(pid, 0) * 2.5
                + min(3.0, float(p.get("citation_count") or 0) / 500.0)
                - (7.0 if is_stub else 0.0)
            )
            scored_ids.append((score, pid))

        # Deterministic tie-breaking independent of Python hash seed
        scored_ids.sort(key=lambda item: (-item[0], item[1]))
        kept_ids = {pid for _, pid in scored_ids[:max_papers]}

        raw_kept_edges = [
            e for e in cand_edges if e["source_paper_id"] in kept_ids and e["target_paper_id"] in kept_ids
        ]
        if not et_lc:
            lineage_only = [e for e in raw_kept_edges if str(e.get("edge_type") or "").lower() != "compares"]
            compares_only = [e for e in raw_kept_edges if str(e.get("edge_type") or "").lower() == "compares"]
            if center_id:
                compares_only.sort(
                    key=lambda e: (
                        1 if (e["source_paper_id"] == center_id or e["target_paper_id"] == center_id) else 0,
                        float(e.get("confidence") or 0.0),
                    ),
                    reverse=True,
                )
            covered: set[str] = set()
            for e in lineage_only:
                covered.add(e["source_paper_id"])
                covered.add(e["target_paper_id"])
            essential_compares: list[dict[str, Any]] = []
            extra_compares: list[dict[str, Any]] = []
            for e in compares_only:
                if e["source_paper_id"] not in covered or e["target_paper_id"] not in covered:
                    essential_compares.append(e)
                    covered.add(e["source_paper_id"])
                    covered.add(e["target_paper_id"])
                else:
                    extra_compares.append(e)
            max_extra = 4 if len(lineage_only) >= 6 else max_edges
            kept_edges = (lineage_only + essential_compares + extra_compares[:max_extra])[:max_edges]
        else:
            kept_edges = raw_kept_edges[:max_edges]

        # Drop any non-seed context node that ended up with 0 visible edges after max_edges cap
        if kept_edges:
            edge_nodes = {e["source_paper_id"] for e in kept_edges} | {e["target_paper_id"] for e in kept_edges}
            kept_ids = {pid for pid in kept_ids if pid in edge_nodes or pid in seed_ids}

        papers_list: list[dict[str, Any]] = []
        for _, pid in scored_ids:
            if pid not in kept_ids:
                continue
            p = dict(papers_map[pid])
            p["evidence_role"] = "seed" if pid in seed_ids else "context"
            papers_list.append(p)

        timeline = sorted(
            [
                {
                    "year": p.get("year"),
                    "paper_id": p["paper_id"],
                    "title": p.get("title") or p["paper_id"],
                    "evidence_role": p.get("evidence_role", "context"),
                    "methods": [m.get("canonical_name") for m in (p.get("methods") or []) if m.get("canonical_name")],
                }
                for p in papers_list
            ],
            key=lambda x: (x.get("year") or 9999, str(x.get("title") or "")),
        )
        bottlenecks = [
            {"source_paper_id": e["source_paper_id"], "target_paper_id": e["target_paper_id"], "bottleneck": e["bottleneck"]}
            for e in kept_edges
            if e.get("bottleneck")
        ]
        mechanisms = [
            {"source_paper_id": e["source_paper_id"], "target_paper_id": e["target_paper_id"], "mechanism": e["mechanism"]}
            for e in kept_edges
            if e.get("mechanism")
        ]
        prompt_ctx = _assemble_prompt_context(query, papers_list, kept_edges) if include_prompt_context else ""

        out_pack: dict[str, Any] = {
            "query": query,
            "source": "hosted",
            "status": "partial" if sg.get("_partial") else "ok",
            "papers": papers_list,
            "method_edges": kept_edges,
            "bottlenecks": bottlenecks,
            "mechanisms": mechanisms,
            "timeline": timeline,
            "suggested_prompt_context": prompt_ctx,
            "counts": {
                "papers": len(papers_list),
                "method_edges": len(kept_edges),
                "bottlenecks": len(bottlenecks),
                "mechanisms": len(mechanisms),
            },
            "parameters": {
                "mode": mode,
                "engine": engine,
                "depth": depth,
                "requested_depth": depth,
                "actual_depth": sg.get("_actual_depth"),
                "max_papers": max_papers,
                "max_edges": max_edges,
                "year_from": year_from,
                "year_to": year_to,
                "edge_type": edge_type,
                "method": method,
            },
        }
        if sg.get("_warnings"):
            out_pack["warnings"] = list(sg["_warnings"])
        return out_pack

    @staticmethod
    def _normalize_legacy_evidence_response(
        query: str,
        raw: dict[str, Any],
        params: dict[str, Any],
    ) -> dict[str, Any]:
        hydrated = hydrate_hosted_subgraph(
            {
                "papers": raw.get("papers") or [],
                "methods": raw.get("methods") or {},
                "edges": raw.get("method_edges") or raw.get("evolution_edges") or raw.get("edges") or [],
            }
        )
        papers_list = list((hydrated.get("papers") or {}).values())
        for p in papers_list:
            p.setdefault("evidence_role", "seed")
        edges_list = hydrated.get("edges") or []
        bottlenecks = [
            {"source_paper_id": e["source_paper_id"], "target_paper_id": e["target_paper_id"], "bottleneck": e["bottleneck"]}
            for e in edges_list
            if e.get("bottleneck")
        ]
        mechanisms = [
            {"source_paper_id": e["source_paper_id"], "target_paper_id": e["target_paper_id"], "mechanism": e["mechanism"]}
            for e in edges_list
            if e.get("mechanism")
        ]
        timeline = sorted(
            [
                {
                    "year": p.get("year"),
                    "paper_id": p["paper_id"],
                    "title": p.get("title") or p["paper_id"],
                    "evidence_role": p.get("evidence_role", "seed"),
                    "methods": [m.get("canonical_name") for m in (p.get("methods") or []) if m.get("canonical_name")],
                }
                for p in papers_list
            ],
            key=lambda x: (x.get("year") or 9999, str(x.get("title") or "")),
        )
        out = dict(raw)
        out.setdefault("query", query)
        out["source"] = "hosted"
        out.setdefault("status", "ok")
        out["papers"] = papers_list
        out["method_edges"] = edges_list
        out["bottlenecks"] = bottlenecks
        out["mechanisms"] = mechanisms
        out["timeline"] = timeline
        out["counts"] = {
            "papers": len(papers_list),
            "method_edges": len(edges_list),
            "bottlenecks": len(bottlenecks),
            "mechanisms": len(mechanisms),
        }
        out.setdefault("parameters", {**params, "engine": "native"})
        return out

    def search_methods(self, q: str, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        return self._get(
            "/methods",
            params={"q": q, "limit": str(limit), "offset": str(offset)},
        )  # type: ignore[return-value]

    def evolution_edges(
        self,
        *,
        paper_id: str | None = None,
        edge_type: str | None = None,
        method: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        params = {"limit": str(limit), "offset": str(offset)}
        if paper_id:
            params["paper_id"] = paper_id
        if edge_type:
            params["edge_type"] = edge_type
        if method:
            params["method"] = method
        if year_from is not None:
            params["year_from"] = str(year_from)
        if year_to is not None:
            params["year_to"] = str(year_to)
        return self._get("/edges", params=params)  # type: ignore[return-value]

    def paper_neighborhood(self, paper_id: str, *, depth: int = 1, limit: int = 100) -> dict[str, Any]:
        raw = self._get(f"/papers/{quote(paper_id, safe='')}/neighborhood", params={"depth": str(depth), "limit": str(limit)})
        return hydrate_hosted_subgraph(raw)  # type: ignore[arg-type]

    def paper_branch(self, paper_id: str, *, depth: int = 2, limit: int = 100) -> dict[str, Any]:
        raw = self._get(f"/papers/{quote(paper_id, safe='')}/branch", params={"depth": str(depth), "limit": str(limit)})
        return hydrate_hosted_subgraph(raw)  # type: ignore[arg-type]

    def paper_ancestry(self, paper_id: str, *, depth: int = 2, limit: int = 100) -> dict[str, Any]:
        raw = self._get(f"/papers/{quote(paper_id, safe='')}/ancestry", params={"depth": str(depth), "limit": str(limit)})
        return hydrate_hosted_subgraph(raw)  # type: ignore[arg-type]

    def find_path(
        self,
        from_id: str,
        to_id: str,
        *,
        direction: str = "evolution",
        max_depth: int = 10,
    ) -> list[dict[str, Any]]:
        return self._get(
            "/path",
            params={
                "from_id": from_id,
                "to_id": to_id,
                "direction": direction,
                "max_depth": str(max_depth),
            },
        )  # type: ignore[return-value]

    def evolution_chain(
        self,
        domain: str,
        *,
        max_chains: int = 5,
        max_depth: int = 8,
        beam_width: int = 3,
        strategy: str = "mcts",
    ) -> dict[str, Any]:
        return self._get(
            "/visualization/evolution-chain",
            params={
                "domain": domain,
                "max_chains": str(max_chains),
                "max_depth": str(max_depth),
                "beam_width": str(beam_width),
                "strategy": strategy,
            },
        )  # type: ignore[return-value]

    def assist_context(
        self,
        query: str,
        *,
        budget: str = "balanced",
        use_mcts: bool = True,
        token_budget: int = 6000,
        max_seeds: int = 10,
        max_edges: int = 80,
    ) -> dict[str, Any]:
        return self._post(
            "/assist/context",
            {
                "query": query,
                "budget": budget,
                "use_mcts": use_mcts,
                "token_budget": token_budget,
                "max_seeds": max_seeds,
                "max_edges": max_edges,
            },
        )

    def generate_ideas(
        self,
        query: str,
        *,
        use_llm: bool = False,
        evidence_budget: str = "balanced",
    ) -> dict[str, Any]:
        return self._post(
            "/ideas",
            {
                "query": query,
                "use_llm": use_llm,
                "evidence_budget": evidence_budget,
            },
        )

    def evaluate_idea(self, idea: str, *, use_llm: bool = False) -> dict[str, Any]:
        return self._post("/eval", {"idea": idea, "use_llm": use_llm})

    def _get(self, path: str, *, params: dict[str, str] | None = None) -> dict[str, Any] | list[dict[str, Any]]:
        return self._request_json("GET", path, params=params)

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request_json("POST", path, json_body=payload)
