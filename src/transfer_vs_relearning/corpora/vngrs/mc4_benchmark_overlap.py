"""Exact contiguous overlap with bounded-length anchors; no semantic claims."""
from collections import deque
import re
from .d0_mc4_preparation import _normalize


def normalize_overlap(text):
    return re.sub(r"\s+", " ", _normalize(text)).strip()


class AnchorSubstringIndex:
    """Aho–Corasick on <=32-character anchors, followed by exact full-string checks."""
    def __init__(self, rows, *, anchor_characters=32):
        if anchor_characters < 1:
            raise ValueError("positive anchor bound required")
        self.patterns = []
        self.references = []
        self.edges = [{}]
        self.fail = [0]
        self.out = [[]]
        seen = {}
        identities = set()
        anchor_nodes = {}
        for row in rows:
            key = (row["source_id"], row["record_id"])
            if key in identities:
                raise ValueError("duplicate benchmark reference identity")
            identities.add(key)
            text = normalize_overlap(row["text"])
            if not text:
                raise ValueError("empty benchmark pattern")
            ref = {"source_id": key[0], "record_id": key[1]}
            if text in seen:
                self.references[seen[text]].append(ref)
                continue
            pid = len(self.patterns)
            seen[text] = pid
            self.patterns.append(text)
            self.references.append([ref])
            anchor = text[:anchor_characters]
            if anchor not in anchor_nodes:
                state = 0
                for char in anchor:
                    child = self.edges[state].get(char)
                    if child is None:
                        child = len(self.edges)
                        self.edges[state][char] = child
                        self.edges.append({})
                        self.fail.append(0)
                        self.out.append([])
                    state = child
                anchor_nodes[anchor] = state
            self.out[anchor_nodes[anchor]].append((pid, len(anchor)))
        if not self.patterns:
            raise ValueError("benchmark registry must be nonempty")
        queue = deque(self.edges[0].values())
        while queue:
            node = queue.popleft()
            for char, child in self.edges[node].items():
                queue.append(child)
                f = self.fail[node]
                while f and char not in self.edges[f]:
                    f = self.fail[f]
                self.fail[child] = self.edges[f].get(char, 0)
                self.out[child].extend(self.out[self.fail[child]])

    def first_match(self, text):
        normalized = normalize_overlap(text)
        state = 0
        for end, char in enumerate(normalized):
            while state and char not in self.edges[state]:
                state = self.fail[state]
            state = self.edges[state].get(char, 0)
            for pid, length in self.out[state]:
                start = end - length + 1
                pattern = self.patterns[pid]
                stop = start + len(pattern)
                if start and self._word(pattern[0]) and self._word(normalized[start - 1]):
                    continue
                if not normalized.startswith(pattern, start):
                    continue
                if stop < len(normalized) and self._word(pattern[-1]) and self._word(normalized[stop]):
                    continue
                return {"pattern_id": pid, "references": self.references[pid],
                        "normalized_start": start, "normalized_end": stop,
                        "scope": "normalized_exact_contiguous_text_with_word_edges"}
        return None

    @staticmethod
    def _word(char):
        return char.isalnum() or char == "_"


def benchmark_units(row, *, dataset, source_id, record_id):
    """Explicit raw benchmark columns, not derived harness cache/index columns."""
    if dataset == "wikitext":
        values = [("page", row["page"])]
    elif dataset in {"blimp", "turblimp"}:
        values = [(key, row[key]) for key in ("sentence_good", "sentence_bad")]
    elif dataset == "winogender":
        values = [("sentence", row["sentence"])]
    elif dataset == "hellaswag":
        context, endings = row["ctx"], row["endings"]
        if not isinstance(context, str) or not isinstance(endings, list) or len(endings) != 4:
            raise ValueError("HellaSwag context/4-ending schema drift")
        if not all(isinstance(x, str) and x.strip() for x in endings):
            raise ValueError("empty HellaSwag ending")
        values = [("ctx", context)] + [(f"ctx_ending_{i}", context.rstrip() + " " + e.lstrip())
                                      for i, e in enumerate(endings)]
    else:
        raise ValueError("benchmark dataset outside closed extraction registry")
    result = []
    for column, value in values:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("empty/non-string benchmark field")
        result.append({"source_id": source_id, "record_id": f"{record_id}:{column}",
                       "text": value})
    return result
