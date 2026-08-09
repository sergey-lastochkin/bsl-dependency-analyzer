"""Conservative, dependency-free static indexer for exported BSL source."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field
from pathlib import Path

PROC = re.compile(
    r"(?im)^[ \t]*(Процедура|Функция)[ \t]+([\wА-Яа-я]+)[ \t]*\(([^)]*)\)([ \t]+Экспорт)?"
)
CALL = re.compile(r"(?im)(?<![\w.])([A-Za-zА-Яа-я_][\wА-Яа-я.]*)\s*\(")
META = re.compile(
    r"(?i)\b(Документ|Справочник|Регистр(?:Сведений|Накопления|Бухгалтерии)|Константа|ПланОбмена)\.([\wА-Яа-я]+)"
)
QUERY = re.compile(r"(?is)(?:Запрос\.Текст\s*=|Текст\s*=)\s*\"(.*?)\"")
QUERY_META = re.compile(
    r"(?i)(?:ИЗ|JOIN|СОЕДИНЕНИЕ)\s+((?:Документ|Справочник|Регистр(?:Сведений|Накопления|Бухгалтерии))\.[\wА-Яа-я]+)"
)
HTTP = re.compile(r"(?i)(?:HTTP|HTTPСервис|ОбработчикЗапроса)")
SCHEDULED = re.compile(r"(?i)(?:Регламент|Расписание|Scheduled)")
KEYWORDS = {
    "Если",
    "Пока",
    "Для",
    "Новый",
    "Сообщить",
    "Возврат",
    "ЗаполнитьЗначенияСвойств",
    "СтрЗаменить",
}
DEPENDENCY_TYPES = {
    "DIRECT",
    "INDIRECT",
    "QUERY",
    "METADATA",
    "WRITE",
    "READ",
    "HTTP_ENTRYPOINT",
    "SCHEDULED_ENTRYPOINT",
}


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    module: str = ""
    name: str = ""


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    kind: str
    confidence: float = 1.0
    evidence: str = ""


@dataclass
class Index:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    edge_keys: set[Edge] = field(default_factory=set)
    tests: dict[str, set[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.edge_keys.update(self.edges)

    def add_node(self, node: Node) -> None:
        # A forward call can create a placeholder; never downgrade an indexed definition.
        existing = self.nodes.get(node.id)
        if (
            existing
            and existing.kind in {"procedure", "function"}
            and node.kind == "symbol"
        ):
            return
        self.nodes[node.id] = node

    def add_edge(self, edge: Edge) -> None:
        if edge not in self.edge_keys:
            self.edge_keys.add(edge)
            self.edges.append(edge)

    def ordered_edges(self) -> list[Edge]:
        """Stable presentation order independent of parsing or insertion order."""
        return sorted(
            self.edges,
            key=lambda edge: (
                edge.source,
                edge.target,
                edge.kind,
                edge.confidence,
                edge.evidence,
            ),
        )

    def serializable(self) -> dict[str, object]:
        return {
            "nodes": [asdict(self.nodes[node_id]) for node_id in sorted(self.nodes)],
            "edges": [asdict(edge) for edge in self.ordered_edges()],
        }


class Analyzer:
    """Heuristic parser: reports evidence/confidence, never claims compilation accuracy."""

    def parse_module(
        self,
        index: Index,
        module_name: str,
        text: str,
        module_kind: str = "CommonModule",
        entrypoint: str | None = None,
    ) -> Index:
        index.add_node(Node(module_name, "module", module_name, module_kind))
        matches = list(PROC.finditer(text))
        for pos, match in enumerate(matches):
            name = match.group(2)
            start = match.end()
            end = matches[pos + 1].start() if pos + 1 < len(matches) else len(text)
            body = text[start:end]
            source = f"{module_name}.{name}"
            index.add_node(
                Node(
                    source,
                    "function" if match.group(1).lower() == "функция" else "procedure",
                    module_name,
                    name,
                )
            )
            if entrypoint:
                kind = (
                    "HTTP_ENTRYPOINT"
                    if HTTP.search(entrypoint)
                    else "SCHEDULED_ENTRYPOINT"
                    if SCHEDULED.search(entrypoint)
                    else "ENTRYPOINT"
                )
                index.add_node(Node(entrypoint, "entrypoint"))
                index.add_edge(Edge(entrypoint, source, kind, evidence=entrypoint))
            self._calls(index, source, module_name, body)
            self._metadata(index, source, body)
            self._queries(index, source, body)
        return index

    def index_directory(self, directory: str | Path) -> Index:
        index = Index()
        for source in sorted(Path(directory).rglob("*.bsl")):
            relative = (
                source.relative_to(directory)
                .with_suffix("")
                .as_posix()
                .replace("/", ".")
            )
            label = f"Module.{relative}"
            entry = (
                label
                if HTTP.search(source.name) or SCHEDULED.search(source.name)
                else None
            )
            self.parse_module(
                index, label, source.read_text(encoding="utf-8"), entrypoint=entry
            )
        return index

    def _calls(self, index: Index, source: str, module: str, body: str) -> None:
        for call in CALL.findall(body):
            if call in KEYWORDS:
                continue
            target = call if "." in call else f"{module}.{call}"
            index.add_node(
                Node(target, "symbol", module if "." not in call else "", call)
            )
            index.add_edge(Edge(source, target, "DIRECT", evidence=call))

    def _metadata(self, index: Index, source: str, body: str) -> None:
        for type_, object_ in META.findall(body):
            target = f"{type_}.{object_}"
            index.add_node(Node(target, "metadata", name=object_))
            action = re.search(
                rf"{re.escape(target)}[\s\S]{{0,180}}?(Создать(?:Документ|Элемент|НаборЗаписей)|Записать|Удалить)",
                body,
                re.IGNORECASE,
            )
            index.add_edge(Edge(source, target, "METADATA", evidence=target))
            index.add_edge(
                Edge(source, target, "WRITE" if action else "READ", evidence=target)
            )

    def _queries(self, index: Index, source: str, body: str) -> None:
        quoted = QUERY.findall(body)
        dynamic = " + " in body or "СтрШаблон" in body
        for query in quoted:
            qid = f"query:{source}:{sha(query)}"
            index.add_node(Node(qid, "query", source, qid))
            index.add_edge(
                Edge(source, qid, "QUERY", 0.55 if dynamic else 1.0, query[:80])
            )
            for target in QUERY_META.findall(query):
                index.add_node(Node(target, "metadata", name=target.split(".", 1)[1]))
                index.add_edge(
                    Edge(qid, target, "QUERY", 0.55 if dynamic else 1.0, target)
                )

    def reverse(self, index: Index) -> dict[str, list[Edge]]:
        result: dict[str, list[Edge]] = defaultdict(list)
        for edge in index.ordered_edges():
            result[edge.target].append(edge)
        return result

    def impact(
        self, index: Index, changed: str, max_depth: int = 4
    ) -> list[tuple[int, Edge]]:
        reverse, queue, seen, found = (
            self.reverse(index),
            deque([(changed, 0)]),
            {changed},
            [],
        )
        while queue:
            node, depth = queue.popleft()
            if depth >= max_depth:
                continue
            for edge in reverse.get(node, []):
                if edge.source not in seen:
                    seen.add(edge.source)
                    found.append((depth + 1, edge))
                    queue.append((edge.source, depth + 1))
        return found

    def blast_radius(
        self, index: Index, changed: str, max_depth: int = 4
    ) -> dict[str, object]:
        path = self.impact(index, changed, max_depth)
        affected = sorted({edge.source for _, edge in path})
        return {
            "changed": changed,
            "affected": affected,
            "count": len(affected),
            "paths": [
                {
                    "depth": d,
                    "source": e.source,
                    "edge_type": e.kind,
                    "evidence": e.evidence,
                }
                for d, e in path
            ],
        }

    def indirect_dependencies(self, index: Index, max_depth: int = 4) -> list[Edge]:
        """Materialize transitive symbol dependencies without altering the direct graph."""
        graph = defaultdict(list)
        for edge in index.ordered_edges():
            if edge.kind == "DIRECT":
                graph[edge.source].append(edge.target)
        result: list[Edge] = []
        for source in sorted(graph):
            queue = deque((target, 1) for target in graph[source])
            seen = {source}
            while queue:
                target, depth = queue.popleft()
                if target in seen or depth > max_depth:
                    continue
                seen.add(target)
                if depth > 1:
                    result.append(
                        Edge(source, target, "INDIRECT", evidence=f"depth={depth}")
                    )
                queue.extend(
                    (next_target, depth + 1) for next_target in graph.get(target, [])
                )
        return result

    def risk(self, index: Index, changed: str) -> dict[str, object]:
        impact = self.impact(index, changed)
        kinds = {edge.kind for _, edge in impact}
        score = min(30, len(impact) * 4)
        reasons = []
        for kind, points, reason in (
            ("HTTP_ENTRYPOINT", 25, "reachable from HTTP"),
            ("SCHEDULED_ENTRYPOINT", 15, "reachable from scheduled job"),
        ):
            if kind in kinds:
                score += points
                reasons.append(reason)
        if any(
            e.target == changed and e.kind == "WRITE" for e in index.ordered_edges()
        ):
            score += 25
            reasons.append("write dependency")
        if any(
            word in changed.lower()
            for word in ("платеж", "payment", "зарплат", "money")
        ):
            score += 20
            reasons.append("financial object")
        if not self.recommend_tests(index, changed):
            score += 10
            reasons.append("no mapped tests")
        score = min(score, 100)
        level = (
            "LOW"
            if score < 25
            else "MEDIUM"
            if score < 50
            else "HIGH"
            if score < 80
            else "CRITICAL"
        )
        return {
            "score": score,
            "level": level,
            "reasons": reasons,
            "incoming": len(impact),
        }

    def recommend_tests(self, index: Index, changed: str) -> list[str]:
        affected = {changed} | {edge.source for _, edge in self.impact(index, changed)}
        return sorted(name for name, covers in index.tests.items() if covers & affected)

    def cycles(self, index: Index) -> list[list[str]]:
        graph = defaultdict(list)
        for edge in index.ordered_edges():
            if edge.kind == "DIRECT":
                graph[edge.source].append(edge.target)
        found = []
        visiting = set()
        visited = set()

        def visit(node: str, stack: list[str]) -> None:
            if node in visiting:
                found.append(stack[stack.index(node) :] + [node])
                return
            if node in visited:
                return
            visiting.add(node)
            for target in graph[node]:
                visit(target, stack + [target])
            visiting.remove(node)
            visited.add(node)

        for node in list(graph):
            visit(node, [node])
        return found

    def dead_candidates(self, index: Index) -> list[str]:
        incoming = defaultdict(int)
        for edge in index.ordered_edges():
            incoming[edge.target] += 1
        return sorted(
            node.id
            for node in index.nodes.values()
            if node.kind in {"procedure", "function"} and incoming[node.id] == 0
        )

    dead_code = dead_candidates


def sha(text: str) -> str:
    import hashlib

    return hashlib.sha1(text.encode()).hexdigest()[:12]
