"""Generate a compact, deterministic synthetic BSL corpus; no customer sources included."""

from __future__ import annotations

import argparse
from pathlib import Path


def generate(output: str | Path) -> dict[str, int]:
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    objects = [f"Документ.Объект{i:02d}" for i in range(30)]
    queries = 0
    for module in range(50):
        lines = []
        for symbol in range(3):
            name = f"Proc{module:02d}_{symbol}"
            lines.append(f"Процедура {name}() Экспорт")
            if symbol:
                lines.append(f" Proc{module:02d}_{symbol - 1}();")
            if module:
                lines.append(f" Module{module - 1:02d}.Proc{module - 1:02d}_0();")
            object_ = objects[(module * 3 + symbol) % len(objects)]
            lines.append(
                f" {object_}.СоздатьДокумент();" if symbol == 0 else f" X = {object_};"
            )
            if queries < 40:
                lines.append(
                    f' Запрос.Текст = "ВЫБРАТЬ * ИЗ РегистрСведений.Регистр{queries:02d} JOIN {object_}";'
                )
                queries += 1
            lines.append("КонецПроцедуры")
        (output / f"Module{module:02d}.bsl").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
    return {"objects": 30, "modules": 50, "symbols": 150, "query_blocks": queries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="fixtures/generated")
    args = parser.parse_args()
    print(generate(args.output))
