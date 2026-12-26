"""SQLite storage and read helpers for local Intern Atlas graphs."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterator, Sequence

from .models import PaperRecord, RelationEdge
from .util import method_id_for, method_key

SCHEMA_VERSION = 2

FTS_SCHEMA_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS papers_fts USING fts5(
  internal_id UNINDEXED,
  title,
  abstract,
  methods_text,
  tokenize='unicode61 remove_diacritics 1'
);

CREATE VIRTUAL TABLE IF NOT EXISTS methods_fts USING fts5(
  method_id UNINDEXED,
  canonical_name,
  description,
  aliases_text,
  tokenize='unicode61 remove_diacritics 1'
);
"""

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS papers (
  internal_id TEXT PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '',
  abstract TEXT NOT NULL DEFAULT '',
  year INTEGER,
  authors_json TEXT NOT NULL DEFAULT '[]',
  venue TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'full',
  paper_type TEXT NOT NULL DEFAULT 'research',
  external_ids_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS methods (
  method_id TEXT PRIMARY KEY,
  canonical_name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  origin_paper_id TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS method_aliases (
  alias_lower TEXT NOT NULL,
  method_id TEXT NOT NULL,
  alias_display TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (alias_lower, method_id)
);

CREATE TABLE IF NOT EXISTS paper_methods (
  paper_id TEXT NOT NULL,
  method_id TEXT NOT NULL,
  relationship TEXT NOT NULL DEFAULT 'uses',
  confidence REAL NOT NULL DEFAULT 1.0,
  source TEXT NOT NULL DEFAULT 'local_builder',
  PRIMARY KEY (paper_id, method_id)
);

CREATE TABLE IF NOT EXISTS citations (
  source_id TEXT NOT NULL,
  target_id TEXT NOT NULL,
  fine_edge_type TEXT,
  fine_bottleneck TEXT,
  fine_mechanism TEXT,
  fine_bottleneck_dimension TEXT,
  fine_confidence REAL,
  fine_status TEXT,
  source_method TEXT,
  target_method TEXT,
  method_relation TEXT,
  fine_tradeoff TEXT NOT NULL DEFAULT '',
  provenance TEXT NOT NULL DEFAULT '',
  contexts_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (source_id, target_id)
);

CREATE TABLE IF NOT EXISTS unverified_candidates (
  source_id TEXT NOT NULL,
  target_id TEXT NOT NULL,
  score REAL NOT NULL DEFAULT 0.0,
  shared_methods_json TEXT NOT NULL DEFAULT '[]',
  reason TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (source_id, target_id)
);

CREATE INDEX IF NOT EXISTS idx_papers_title ON papers(title COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_citations_source ON citations(source_id);
CREATE INDEX IF NOT EXISTS idx_citations_target ON citations(target_id);
CREATE INDEX IF NOT EXISTS idx_citations_type ON citations(fine_edge_type);
CREATE INDEX IF NOT EXISTS idx_paper_methods_paper ON paper_methods(paper_id);
CREATE INDEX IF NOT EXISTS idx_paper_methods_method ON paper_methods(method_id);
CREATE INDEX IF NOT EXISTS idx_method_aliases_lower ON method_aliases(alias_lower);
"""


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Idempotently migrate older v0/v1 databases to SCHEMA_VERSION inside a transaction."""
    uv = int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
    if uv > SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema version {uv} is newer than supported version {SCHEMA_VERSION}. "
            "Please upgrade intern-atlas before writing to this database."
        )
    conn.executescript(SCHEMA_SQL)
    paper_cols = _table_columns(conn, "papers")
    if "external_ids_json" not in paper_cols:
        conn.execute("ALTER TABLE papers ADD COLUMN external_ids_json TEXT NOT NULL DEFAULT '{}'")
    cit_cols = _table_columns(conn, "citations")
    if "fine_tradeoff" not in cit_cols:
        conn.execute("ALTER TABLE citations ADD COLUMN fine_tradeoff TEXT NOT NULL DEFAULT ''")
    if "provenance" not in cit_cols:
        conn.execute("ALTER TABLE citations ADD COLUMN provenance TEXT NOT NULL DEFAULT ''")

    # Recreate methods_fts if it predates aliases_text column
    rebuilt_fts_needed = False
    if has_fts_table(conn, "methods_fts"):
        mfts_cols = _table_columns(conn, "methods_fts")
        if "aliases_text" not in mfts_cols:
            conn.execute("DROP TABLE methods_fts")
            rebuilt_fts_needed = True
    try:
        conn.executescript(FTS_SCHEMA_SQL)
    except sqlite3.OperationalError:
        pass
    else:
        if rebuilt_fts_needed:
            rebuild_fts(conn)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def connect(db_path: str | Path, *, readonly: bool = False) -> sqlite3.Connection:
    path = Path(db_path)
    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA cache_size=-16000")
        if readonly:
            conn.execute("PRAGMA query_only=ON")
        else:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.DatabaseError:
        pass
    if not readonly:
        _migrate_schema(conn)
        conn.commit()
    return conn


def chunked(items: Sequence[Any], size: int = 400) -> Iterator[list[Any]]:
    seq = list(items)
    for idx in range(0, len(seq), size):
        yield seq[idx : idx + size]


def has_fts_table(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def fts_query_string(raw: str) -> str:
    terms = re.findall(r"[A-Za-z0-9\u4e00-\u9fff]+", (raw or "").strip())
    if not terms:
        return ""
    dedup: list[str] = []
    seen: set[str] = set()
    for t in terms:
        low = t.lower()
        if low in seen:
            continue
        seen.add(low)
        dedup.append(f'"{t}"*')
        if len(dedup) >= 12:
            break
    return " OR ".join(dedup)


def rebuild_fts(conn: sqlite3.Connection) -> None:
    if not (has_fts_table(conn, "papers_fts") and has_fts_table(conn, "methods_fts")):
        try:
            conn.executescript(FTS_SCHEMA_SQL)
        except sqlite3.OperationalError:
            return
    conn.execute("DELETE FROM papers_fts")
    conn.execute(
        """
        INSERT INTO papers_fts (internal_id, title, abstract, methods_text)
        SELECT
          p.internal_id,
          p.title,
          p.abstract,
          COALESCE(GROUP_CONCAT(m.canonical_name, ' '), '')
        FROM papers p
        LEFT JOIN paper_methods pm ON pm.paper_id = p.internal_id
        LEFT JOIN methods m ON m.method_id = pm.method_id
        GROUP BY p.internal_id
        """
    )
    conn.execute("DELETE FROM methods_fts")
    mfts_cols = _table_columns(conn, "methods_fts")
    if "aliases_text" in mfts_cols:
        conn.execute(
            """
            INSERT INTO methods_fts (method_id, canonical_name, description, aliases_text)
            SELECT
              m.method_id,
              m.canonical_name,
              m.description,
              COALESCE(GROUP_CONCAT(ma.alias_display, ' '), '')
            FROM methods m
            LEFT JOIN method_aliases ma ON ma.method_id = m.method_id
            GROUP BY m.method_id
            """
        )
    else:
        conn.execute(
            """
            INSERT INTO methods_fts (method_id, canonical_name, description)
            SELECT method_id, canonical_name, description FROM methods
            """
        )


def search_papers_fts(
    conn: sqlite3.Connection,
    q: str,
    *,
    limit: int = 20,
    year_from: int | None = None,
    year_to: int | None = None,
) -> list[sqlite3.Row]:
    expr = fts_query_string(q)
    if not expr or not has_fts_table(conn, "papers_fts"):
        return []
    clauses = ["papers_fts MATCH ?"]
    params: list[Any] = [expr]
    if year_from is not None:
        clauses.append("p.year >= ?")
        params.append(year_from)
    if year_to is not None:
        clauses.append("p.year <= ?")
        params.append(year_to)
    where = " AND ".join(clauses)
    try:
        return conn.execute(
            f"""
            SELECT p.*
            FROM papers_fts
            JOIN papers p ON p.internal_id = papers_fts.internal_id
            WHERE {where}
            ORDER BY bm25(papers_fts, 0.0, 10.0, 2.0, 6.0), COALESCE(p.year, 0) DESC, p.title
            LIMIT ?
            """,
            params + [limit],
        ).fetchall()
    except sqlite3.OperationalError:
        return []


def search_methods_fts(
    conn: sqlite3.Connection,
    q: str,
    *,
    offset: int = 0,
    limit: int = 50,
) -> list[sqlite3.Row]:
    expr = fts_query_string(q)
    if not expr or not has_fts_table(conn, "methods_fts"):
        return []
    mfts_cols = _table_columns(conn, "methods_fts")
    bm25_weights = "0.0, 8.0, 2.0, 6.0" if "aliases_text" in mfts_cols else "0.0, 8.0, 2.0"
    try:
        return conn.execute(
            f"""
            SELECT m.method_id, m.canonical_name, m.description, m.origin_paper_id
            FROM methods_fts
            JOIN methods m ON m.method_id = methods_fts.method_id
            WHERE methods_fts MATCH ?
            ORDER BY bm25(methods_fts, {bm25_weights}), m.canonical_name
            LIMIT ? OFFSET ?
            """,
            (expr, limit, offset),
        ).fetchall()
    except sqlite3.OperationalError:
        return []


def write_graph(
    db_path: str | Path,
    records: list[PaperRecord],
    edges: list[RelationEdge],
    *,
    replace: bool = False,
) -> dict[str, int]:
    conn = connect(db_path)
    method_ids: dict[str, str] = {}

    if replace:
        conn.execute("DELETE FROM paper_methods")
        conn.execute("DELETE FROM method_aliases")
        conn.execute("DELETE FROM citations")
        conn.execute("DELETE FROM methods")
        conn.execute("DELETE FROM papers")
        conn.execute("DELETE FROM unverified_candidates")

    # Track per-(paper_id, method_id) best relationship priority so 'introduces' wins over 'uses'
    _REL_PRIO = {"introduces": 4, "extends": 3, "compares": 2, "uses": 1}

    for rec in records:
        conn.execute(
            """
            INSERT OR REPLACE INTO papers
              (internal_id, title, abstract, year, authors_json, venue, status, paper_type, external_ids_json)
            VALUES (?, ?, ?, ?, ?, ?, 'full', 'research', ?)
            """,
            (
                rec.paper_id,
                rec.title,
                rec.abstract,
                rec.year,
                json.dumps(rec.authors, ensure_ascii=False),
                rec.venue,
                json.dumps(rec.external_ids or {}, ensure_ascii=False),
            ),
        )
        best_mentions: dict[str, tuple[int, Any]] = {}
        for mention in rec.methods:
            key = method_key(mention.name)
            if not key:
                continue
            prio = _REL_PRIO.get(mention.relationship, 1)
            prev = best_mentions.get(key)
            if prev is None or prio > prev[0] or (prio == prev[0] and len(mention.description) > len(prev[1].description)):
                best_mentions[key] = (prio, mention)

        for key, (_, mention) in best_mentions.items():
            method_id = method_ids.setdefault(key, method_id_for(mention.name))
            origin_pid = rec.paper_id if mention.relationship == "introduces" else None
            conn.execute(
                """
                INSERT INTO methods
                  (method_id, canonical_name, description, origin_paper_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(method_id) DO UPDATE SET
                  canonical_name = CASE
                    WHEN excluded.origin_paper_id IS NOT NULL THEN excluded.canonical_name
                    ELSE methods.canonical_name
                  END,
                  description = CASE
                    WHEN length(excluded.description) > length(methods.description) THEN excluded.description
                    ELSE methods.description
                  END,
                  origin_paper_id = COALESCE(methods.origin_paper_id, excluded.origin_paper_id)
                """,
                (
                    method_id,
                    mention.name,
                    mention.description,
                    origin_pid,
                ),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO method_aliases
                  (alias_lower, method_id, alias_display)
                VALUES (?, ?, ?)
                """,
                (key, method_id, mention.name),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO paper_methods
                  (paper_id, method_id, relationship, confidence, source)
                VALUES (?, ?, ?, ?, 'local_builder')
                """,
                (rec.paper_id, method_id, mention.relationship, mention.confidence),
            )

    for edge in edges:
        conn.execute(
            """
            INSERT OR REPLACE INTO citations
              (source_id, target_id, fine_edge_type, fine_bottleneck,
               fine_mechanism, fine_bottleneck_dimension, fine_confidence,
               fine_status, source_method, target_method, method_relation,
               fine_tradeoff, provenance, contexts_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'success', ?, ?, ?, ?, ?, ?)
            """,
            (
                edge.source_id,
                edge.target_id,
                edge.edge_type,
                edge.bottleneck,
                edge.mechanism,
                edge.dimension,
                edge.confidence,
                edge.source_method,
                edge.target_method,
                edge.method_relation,
                edge.tradeoff,
                edge.provenance or "unknown",
                json.dumps(edge.contexts or [], ensure_ascii=False),
            ),
        )

    rebuild_fts(conn)
    conn.commit()
    stats = graph_stats(conn)
    conn.close()
    return stats


def apply_patch_jsonl(db_path: str | Path, patch_path: str | Path) -> dict[str, int]:
    """Apply versioned JSONL community data corrections inside one atomic transaction.

    Supported operations per JSONL line:
      - {"op": "update_edge", "source_id": ..., "target_id": ..., "fields": {...}, "expected_old_hash": "..."}
      - {"op": "add_edge", "edge": {...}}
      - {"op": "delete_edge", "source_id": ..., "target_id": ...}
    """
    import hashlib

    raw_lines = Path(patch_path).read_text(encoding="utf-8").splitlines()
    conn = connect(db_path)
    applied = 0
    skipped = 0
    try:
        for line_no, raw in enumerate(raw_lines, 1):
            text = raw.strip()
            if not text or text.startswith("#"):
                continue
            item = json.loads(text)
            op = str(item.get("op") or "").strip().lower()
            if op == "update_edge":
                src = str(item["source_id"])
                tgt = str(item["target_id"])
                row = conn.execute(
                    "SELECT * FROM citations WHERE source_id = ? AND target_id = ?",
                    (src, tgt),
                ).fetchone()
                if row is None:
                    raise ValueError(f"Patch line {line_no}: edge {src}->{tgt} not found")
                expected_hash = item.get("expected_old_hash")
                if expected_hash:
                    cur = edge_summary(row)
                    digest = hashlib.sha256(
                        json.dumps(cur, sort_keys=True, ensure_ascii=False).encode("utf-8")
                    ).hexdigest()[:16]
                    if digest != str(expected_hash)[:16]:
                        raise ValueError(
                            f"Patch line {line_no}: hash mismatch for {src}->{tgt} (expected {expected_hash}, got {digest})"
                        )
                fields = item.get("fields") or {}
                col_map = {
                    "edge_type": "fine_edge_type",
                    "bottleneck": "fine_bottleneck",
                    "mechanism": "fine_mechanism",
                    "tradeoff": "fine_tradeoff",
                    "dimension": "fine_bottleneck_dimension",
                    "confidence": "fine_confidence",
                    "source_method": "source_method",
                    "target_method": "target_method",
                    "contexts": "contexts_json",
                }
                sets: list[str] = ["provenance = 'patch'"]
                vals: list[Any] = []
                for fk, fv in fields.items():
                    if fk not in col_map:
                        continue
                    col = col_map[fk]
                    sets.append(f"{col} = ?")
                    vals.append(json.dumps(fv, ensure_ascii=False) if fk == "contexts" else fv)
                vals.extend([src, tgt])
                conn.execute(
                    f"UPDATE citations SET {', '.join(sets)} WHERE source_id = ? AND target_id = ?",
                    vals,
                )
                applied += 1
            elif op == "add_edge":
                e = item["edge"]
                src = str(e["source_id"])
                tgt = str(e["target_id"])
                for pid in (src, tgt):
                    if not conn.execute("SELECT 1 FROM papers WHERE internal_id = ?", (pid,)).fetchone():
                        raise ValueError(f"Patch line {line_no}: referenced paper {pid} does not exist")
                conn.execute(
                    """
                    INSERT OR REPLACE INTO citations
                      (source_id, target_id, fine_edge_type, fine_bottleneck, fine_mechanism,
                       fine_bottleneck_dimension, fine_confidence, fine_status, source_method,
                       target_method, method_relation, fine_tradeoff, provenance, contexts_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'success', ?, ?, ?, ?, 'patch', ?)
                    """,
                    (
                        src,
                        tgt,
                        str(e.get("edge_type") or "extends"),
                        str(e.get("bottleneck") or ""),
                        str(e.get("mechanism") or ""),
                        str(e.get("dimension") or ""),
                        float(e.get("confidence", 0.85)),
                        str(e.get("source_method") or ""),
                        str(e.get("target_method") or ""),
                        str(e.get("method_relation") or ""),
                        str(e.get("tradeoff") or ""),
                        json.dumps(e.get("contexts") or [], ensure_ascii=False),
                    ),
                )
                applied += 1
            elif op == "delete_edge":
                cur = conn.execute(
                    "DELETE FROM citations WHERE source_id = ? AND target_id = ?",
                    (str(item["source_id"]), str(item["target_id"])),
                )
                if cur.rowcount:
                    applied += 1
                else:
                    skipped += 1
            else:
                raise ValueError(f"Patch line {line_no}: unsupported op {op!r}")
        rebuild_fts(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"applied": applied, "skipped": skipped}


def export_json(db_path: str | Path, json_path: str | Path) -> None:
    conn = connect(db_path, readonly=True)
    payload = {
        "papers": [dict(row) for row in conn.execute("SELECT * FROM papers ORDER BY year, title")],
        "methods": [dict(row) for row in conn.execute("SELECT * FROM methods ORDER BY canonical_name")],
        "paper_methods": [dict(row) for row in conn.execute("SELECT * FROM paper_methods")],
        "edges": [
            dict(row)
            for row in conn.execute(
                """
                SELECT source_id, target_id, fine_edge_type AS edge_type,
                       fine_bottleneck AS bottleneck,
                       fine_mechanism AS mechanism,
                       fine_tradeoff AS tradeoff,
                       fine_bottleneck_dimension AS dimension,
                       fine_confidence AS confidence,
                       provenance,
                       contexts_json
                FROM citations
                WHERE fine_edge_type IS NOT NULL AND fine_edge_type != 'background'
                ORDER BY fine_confidence DESC
                """
            )
        ],
    }
    conn.close()
    path = Path(json_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def graph_stats(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        "papers": conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0],
        "methods": conn.execute("SELECT COUNT(*) FROM methods").fetchone()[0],
        "edges": conn.execute(
            "SELECT COUNT(*) FROM citations WHERE fine_edge_type IS NOT NULL AND fine_edge_type != 'background'"
        ).fetchone()[0],
    }


def graph_stats_detailed(conn: sqlite3.Connection) -> dict[str, Any]:
    base = graph_stats(conn)
    years = {
        str(row["year"]): int(row["cnt"])
        for row in conn.execute(
            "SELECT year, COUNT(*) AS cnt FROM papers WHERE year IS NOT NULL GROUP BY year ORDER BY year"
        )
    }
    edge_types = {
        str(row["fine_edge_type"]): int(row["cnt"])
        for row in conn.execute(
            """
            SELECT fine_edge_type, COUNT(*) AS cnt
            FROM citations
            WHERE fine_edge_type IS NOT NULL AND fine_edge_type != 'background'
            GROUP BY fine_edge_type
            ORDER BY cnt DESC
            """
        )
    }
    return {
        **base,
        "year_distribution": years,
        "edge_type_distribution": edge_types,
    }


def paper_summary(row: sqlite3.Row) -> dict[str, Any]:
    keys = set(row.keys())
    out: dict[str, Any] = {
        "paper_id": row["internal_id"],
        "title": row["title"],
        "abstract": row["abstract"],
        "year": row["year"],
        "authors": json.loads(row["authors_json"] or "[]"),
        "venue": row["venue"],
        "status": row["status"],
        "paper_type": row["paper_type"],
    }
    if "external_ids_json" in keys:
        try:
            ext = json.loads(row["external_ids_json"] or "{}")
            if isinstance(ext, dict) and ext:
                out["external_ids"] = ext
        except Exception:
            pass
    return out


def edge_summary(row: sqlite3.Row) -> dict[str, Any]:
    keys = set(row.keys())
    contexts: list[dict[str, Any]] = []
    if "contexts_json" in keys and row["contexts_json"]:
        try:
            parsed = json.loads(row["contexts_json"])
            if isinstance(parsed, list):
                contexts = parsed
        except Exception:
            contexts = []
    return {
        "source_paper_id": row["source_id"],
        "target_paper_id": row["target_id"],
        "edge_type": row["fine_edge_type"],
        "bottleneck": row["fine_bottleneck"] or "",
        "mechanism": row["fine_mechanism"] or "",
        "tradeoff": (row["fine_tradeoff"] or "") if "fine_tradeoff" in keys else "",
        "dimension": row["fine_bottleneck_dimension"] or "",
        "confidence": float(row["fine_confidence"]) if row["fine_confidence"] is not None else 0.0,
        "source_method": row["source_method"] or "",
        "target_method": row["target_method"] or "",
        "provenance": (row["provenance"] or "") if "provenance" in keys else "",
        "contexts": contexts,
    }

