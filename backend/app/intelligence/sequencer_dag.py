"""Pedagogical prerequisite scoring, cycle removal and deterministic DAG ordering."""

from __future__ import annotations

import heapq
import re
from dataclasses import dataclass

import networkx as nx
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from loguru import logger

from app.intelligence.llm_tiebreaker import LocalLLMTiebreaker
from app.intelligence.ordinals import primary_date, primary_ordinal, same_ordinal_scheme
from app.intelligence.text_utils import natural_key, stem_analyzer, tr_lower
from app.models.api_schema import SequenceEdge
from app.models.ast_schema import DocumentAST

INTRO_MARKERS = (
    "giriş", "temel kavram", "introduction", "overview", "syllabus", "başlangıç", "fundamental", "basics",
)
ADVANCED_MARKERS = (
    "ileri", "optimizasyon", "uygulama", "final", "advanced", "optimization", "implementation", "case study",
)
TIE_THRESHOLD = 0.08   # |weight| below this means "no real evidence either way"
MAX_LLM_PAIRS = 60     # each pair is a blocking HTTP call (up to 20 s); never ask for every pair of a big cluster
FORMULA_RE = re.compile(r"(?:\\\(|\\\[|\$\$?|[=∑∫√])")


@dataclass
class SequenceResult:
    ordered: list[DocumentAST]
    edges: list[SequenceEdge]
    graph: nx.DiGraph


def _signal(document: DocumentAST) -> tuple[tuple[str, int] | None, str | None]:
    return primary_ordinal(document), primary_date(document)


def _unit_score(value: float) -> float:
    return max(-1.0, min(1.0, value))


class PrerequisiteSequencer:
    def __init__(self, tie_breaker: LocalLLMTiebreaker | None = None) -> None:
        self.tie_breaker = tie_breaker or LocalLLMTiebreaker()

    def sequence(self, documents: list[DocumentAST]) -> SequenceResult:
        graph = nx.DiGraph()
        graph.add_nodes_from(range(len(documents)))
        if len(documents) < 2:
            return SequenceResult(documents[:], [], graph)
        definitions = [" ".join([doc.title, *[item.text for item in doc.headings], *doc.defined_terms]) for doc in documents]
        usages = [" ".join([doc.full_text, *doc.referenced_terms]) for doc in documents]
        vectorizer = TfidfVectorizer(analyzer=stem_analyzer, max_features=6000, sublinear_tf=True)
        matrix = vectorizer.fit_transform(definitions + usages)
        definition_vectors = matrix[:len(documents)]
        usage_vectors = matrix[len(documents):]
        cross_sim = (definition_vectors @ usage_vectors.T).toarray()
        explicit_values = [_signal(document) for document in documents]
        complexity_values = [self._complexity(document) for document in documents]
        llm_calls = 0
        for first_index in range(len(documents)):
            for second_index in range(first_index + 1, len(documents)):
                explicit_score = self._explicit_score(explicit_values[first_index], explicit_values[second_index])
                concept_score = float(
                    cross_sim[first_index, second_index] - cross_sim[second_index, first_index]
                )
                complexity_score = _unit_score(complexity_values[second_index] - complexity_values[first_index])
                weight = 0.55 * explicit_score + 0.30 * concept_score + 0.15 * complexity_score
                reason = f"explicit={explicit_score:.2f}, prerequisite={concept_score:.2f}, progression={complexity_score:.2f}"
                if abs(weight) < TIE_THRESHOLD:
                    decision = None
                    if llm_calls < MAX_LLM_PAIRS:
                        decision = self.tie_breaker.compare(documents[first_index], documents[second_index])
                        llm_calls += 1 if self.tie_breaker.enabled else 0
                    if decision is None:
                        continue  # no evidence: leave the pair unordered instead of inventing an edge from noise
                    weight = TIE_THRESHOLD + 0.001 if decision.first_before_second else -(TIE_THRESHOLD + 0.001)
                    reason = f"local LLM: {decision.rationale}"
                if weight > 0:
                    graph.add_edge(first_index, second_index, weight=weight, reason=reason)
                elif weight < 0:
                    graph.add_edge(second_index, first_index, weight=-weight, reason=reason)
        self._remove_cycles(graph)
        order = self._kahn_order(graph, documents)
        edges = [
            SequenceEdge(
                source=documents[source].file_path,
                target=documents[target].file_path,
                weight=float(attributes["weight"]),
                reason=str(attributes["reason"]),
            )
            for source, target, attributes in graph.edges(data=True)
        ]
        return SequenceResult([documents[index] for index in order], edges, graph)

    @staticmethod
    def _explicit_score(first: tuple, second: tuple) -> float:
        (first_ordinal, first_date), (second_ordinal, second_date) = first, second
        if (
            first_ordinal is not None and second_ordinal is not None
            and same_ordinal_scheme(first_ordinal[0], second_ordinal[0])
            and first_ordinal[1] != second_ordinal[1]
        ):
            return 1.0 if first_ordinal[1] < second_ordinal[1] else -1.0
        if first_date and second_date and first_date != second_date:
            return 1.0 if first_date < second_date else -1.0
        return 0.0

    @staticmethod
    def _complexity(document: DocumentAST) -> float:
        headline = tr_lower(" ".join([document.title, *(item.text for item in document.headings)]))
        body = tr_lower(document.full_text)
        words = body.split()
        total = max(1, len(words))
        # markers in titles/headings are strong evidence; in the body they are normalised per 1000 words so
        # long documents are not "more advanced" merely for being long
        def score(markers: tuple[str, ...]) -> float:
            return 3.0 * sum(headline.count(marker) for marker in markers) + (
                1000.0 / total * sum(body.count(marker) for marker in markers)
            ) / 10.0

        intro, advanced = score(tuple(tr_lower(m) for m in INTRO_MARKERS)), score(tuple(tr_lower(m) for m in ADVANCED_MARKERS))
        formulas = len(FORMULA_RE.findall(body))
        density = max(-1.0, min(1.0, (advanced - intro) / max(3.0, advanced + intro + 1)))
        technical_density = min(1.0, formulas / max(5.0, total / 120))
        window = words[:500]
        lexical = len(set(window)) / max(1, len(window))
        return _unit_score(0.65 * density + 0.20 * technical_density + 0.15 * (lexical - 0.5))

    @staticmethod
    def _remove_cycles(graph: nx.DiGraph) -> None:
        while True:
            try:
                cycle = nx.find_cycle(graph, orientation="original")
            except nx.NetworkXNoCycle:
                return
            cycle_edges = [(edge[0], edge[1]) for edge in cycle]
            weakest = min(cycle_edges, key=lambda edge: (graph.edges[edge]["weight"], edge))
            logger.info("Removing weakest prerequisite edge {} -> {}", *weakest)
            graph.remove_edge(*weakest)

    @staticmethod
    def _kahn_order(graph: nx.DiGraph, documents: list[DocumentAST]) -> list[int]:
        in_degree = dict(graph.in_degree())
        ready: list[tuple[list[object], int]] = []
        for node, degree in in_degree.items():
            if degree == 0:
                heapq.heappush(ready, (natural_key(documents[node].file_path), node))
        ordered: list[int] = []
        while ready:
            _, node = heapq.heappop(ready)
            ordered.append(node)
            for successor in graph.successors(node):
                in_degree[successor] -= 1
                if in_degree[successor] == 0:
                    heapq.heappush(ready, (natural_key(documents[successor].file_path), successor))
        if len(ordered) != len(documents):
            raise RuntimeError("Topological sorting failed to include every document")
        return ordered
