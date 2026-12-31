"""Every name a function uses exists: a missing import shows here and not when somebody presses the button."""
import builtins
import symtable
from pathlib import Path

CORE = Path(__file__).parents[1] / "forgehub_core"


def missing(table: symtable.SymbolTable, known: set[str]) -> list[str]:
    here = [f"{table.get_name()}: {s.get_name()}" for s in table.get_symbols() if s.is_global() and s.is_referenced() and s.get_name() not in known]
    return here + [x for child in table.get_children() for x in missing(child, known)]


def test_no_name_is_missing():
    found = []
    for f in CORE.rglob("*.py"):
        if f.parent.name == "gnm":                                  # taken from elsewhere, unchanged
            continue
        table = symtable.symtable(f.read_text(encoding="utf-8"), str(f), "exec")
        found += [f"{f.name} {x}" for x in missing(table, {s.get_name() for s in table.get_symbols()} | set(dir(builtins)) | {"__file__"})]
    assert not found
