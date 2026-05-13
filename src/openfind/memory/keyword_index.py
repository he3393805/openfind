"""In-memory keyword index for fast memory retrieval without a vector DB.

Uses TF-style scoring: term frequency * inverse agent frequency — though
since we operate per-agent, the IDF component is a placeholder for future
cross-agent scoring.  This is a stopgap before ChromaDB integration.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Optional

# English stopwords filtered out during tokenisation.
_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "by",
        "with",
        "from",
        "and",
        "or",
        "not",
    }
)


def _tokenise(text: str) -> list[str]:
    """Lowercase *text*, split on non-alphanumeric runs, discard stopwords."""
    tokens: list[str] = re.split(r"[^a-zA-Z0-9]+", text.lower())
    return [t for t in tokens if t and t not in _STOPWORDS]


class KeywordIndex:
    """Keyword-based memory index using an inverted index.

    Maps every token → set of record IDs that contain that token.
    Scoring is based on the fraction of query tokens matched per record.
    """

    def __init__(self) -> None:
        # inverted index: term -> set of record_ids
        self._index: dict[str, set[int]] = defaultdict(set)
        # forward index: record_id -> list of terms
        self._terms: dict[int, list[str]] = {}

    # ------------------------------------------------------------------
    # Index mutation
    # ------------------------------------------------------------------

    def index_record(self, record_id: int, text: str) -> None:
        """Tokenise *text* and add every term to the inverted index.

        If the record was previously indexed its old terms are **removed**
        first so that the index stays consistent.
        """
        self.remove_record(record_id)
        terms = _tokenise(text)
        self._terms[record_id] = terms
        for term in terms:
            self._index[term].add(record_id)

    def remove_record(self, record_id: int) -> None:
        """Remove *record_id* from every term set it belongs to."""
        old_terms = self._terms.pop(record_id, None)
        if old_terms is not None:
            for term in old_terms:
                self._index[term].discard(record_id)
                # Prune empty sets to keep the index compact.
                if not self._index[term]:
                    del self._index[term]

    def clear_agent(self, agent_name: str) -> None:
        """Drop everything (agent name is received for API consistency).

        In the current single-table design all records share one index,
        so this clears the entire index regardless of *agent_name*.
        """
        self._index.clear()
        self._terms.clear()

    def rebuild(self, records: list[tuple[int, str]]) -> None:
        """Clear the index and re-index from a list of ``(record_id, text)`` pairs."""
        self._index.clear()
        self._terms.clear()
        for record_id, text in records:
            self.index_record(record_id, text)

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    def search(self, query: str, top_k: int = 20) -> list[int]:
        """Return up to *top_k* record IDs ordered by relevance.

        Relevance is scored as::

            score = len(matched_query_terms) / len(query_terms)

        giving a simple TF-style rank between 0 and 1.  Ties are broken by
        record ID (lower = older = earlier-inserted wins).
        """
        query_terms = _tokenise(query)
        if not query_terms:
            return []

        # Collect every record that matches **any** query term.
        candidates: set[int] = set()
        for term in query_terms:
            candidates.update(self._index.get(term, set()))

        if not candidates:
            return []

        query_term_set = set(query_terms)
        scored: list[tuple[float, int]] = []
        for rec_id in candidates:
            record_terms = self._terms.get(rec_id)
            if record_terms is None:
                continue
            record_term_set = set(record_terms)
            matched = len(query_term_set & record_term_set)
            score = matched / len(query_term_set)
            scored.append((score, rec_id))

        # Sort descending by score, then ascending by record_id for
        # deterministic tie-breaking.
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [rec_id for _, rec_id in scored[:top_k]]
