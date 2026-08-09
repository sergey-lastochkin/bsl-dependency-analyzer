from impact_analyzer.analyzer import Analyzer, Edge, Index

TEXT = """Процедура Entry() Экспорт
 Helper(); Документ.ПлатежноеПоручениеИсходящее.СоздатьДокумент();
КонецПроцедуры
Функция Helper()
 Запрос.Текст = "ВЫБРАТЬ * ИЗ РегистрСведений.СтатусыИнтеграции";
КонецФункции
Функция Dead()
 Возврат 1;
КонецФункции"""


def idx():
    i = Index()
    Analyzer().parse_module(i, "PaymentModule", TEXT)
    return i


def test_procedures_and_functions_indexed():
    assert {"PaymentModule.Entry", "PaymentModule.Helper", "PaymentModule.Dead"} <= set(
        idx().nodes
    )


def test_direct_call():
    assert any(
        e.target == "PaymentModule.Helper" and e.kind == "DIRECT" for e in idx().edges
    )


def test_metadata_read_write():
    edges = idx().edges
    assert (
        any(e.kind == "WRITE" for e in edges)
        and any(e.kind == "QUERY" for e in edges)
        and any(e.kind == "METADATA" for e in edges)
    )


def test_query_block_has_intermediate_node():
    assert any(n.kind == "query" for n in idx().nodes.values())


def test_outbound_impact_and_blast_paths():
    result = Analyzer().blast_radius(idx(), "PaymentModule.Helper")
    assert (
        "PaymentModule.Entry" in result["affected"]
        and result["paths"][0]["edge_type"] == "DIRECT"
    )


def test_cycle_safe_and_reported():
    i = idx()
    i.add_edge(Edge("PaymentModule.Helper", "PaymentModule.Entry", "DIRECT"))
    assert (
        Analyzer().cycles(i)
        and len(Analyzer().impact(i, "PaymentModule.Helper", 10)) < 10
    )


def test_test_selection_and_risk():
    i = idx()
    i.tests = {"payment_creation": {"PaymentModule.Entry"}, "other": {"X"}}
    assert Analyzer().recommend_tests(i, "PaymentModule.Helper") == ["payment_creation"]
    assert Analyzer().risk(
        i, "Документ.ПлатежноеПоручениеИсходящее"
    ) == Analyzer().risk(i, "Документ.ПлатежноеПоручениеИсходящее")


def test_dead_candidate():
    assert "PaymentModule.Dead" in Analyzer().dead_candidates(idx())


def test_http_scheduled_entrypoints_and_kinds():
    i = Index()
    a = Analyzer()
    a.parse_module(
        i,
        "Http",
        "Процедура Handle()\n X();\nКонецПроцедуры",
        entrypoint="HTTP payment",
    )
    a.parse_module(
        i, "Job", "Процедура Run()\nКонецПроцедуры", entrypoint="Регламент job"
    )
    assert {"HTTP_ENTRYPOINT", "SCHEDULED_ENTRYPOINT"} <= {e.kind for e in i.edges}


def test_indirect_dependencies_are_materialized_separately():
    i = Index()
    i.add_edge(Edge("A", "B", "DIRECT"))
    i.add_edge(Edge("B", "C", "DIRECT"))
    assert Edge(
        "A", "C", "INDIRECT", evidence="depth=2"
    ) in Analyzer().indirect_dependencies(i)


def test_directory_generator_fixture_contract(tmp_path):
    from scripts.generate_fixture import generate

    stats = generate(tmp_path)
    index = Analyzer().index_directory(tmp_path)
    assert (
        stats == {"objects": 30, "modules": 50, "symbols": 150, "query_blocks": 40}
        and len(list(tmp_path.glob("*.bsl"))) == 50
        and len(
            [n for n in index.nodes.values() if n.kind in {"procedure", "function"}]
        )
        >= 150
        and len([n for n in index.nodes.values() if n.kind == "query"]) >= 40
    )


def test_duplicate_edges_use_a_hash_set_and_serialize_deterministically():
    index = Index()
    duplicate = Edge("Z", "A", "DIRECT", evidence="same")
    for _ in range(20_000):
        index.add_edge(duplicate)
    index.add_edge(Edge("A", "Z", "DIRECT", evidence="other"))
    assert index.edges == [duplicate, Edge("A", "Z", "DIRECT", evidence="other")]
    assert len(index.edge_keys) == 2
    assert [edge["source"] for edge in index.serializable()["edges"]] == ["A", "Z"]
