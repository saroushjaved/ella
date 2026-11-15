from localforge.context import PythonSymbolIndex


def test_symbol_index_resolves_relative_transitive_imports_and_cycles():
    files = {
        "src/acme/__init__.py": "",
        "src/acme/service.py": "from .math import add\n\ndef calculate_total():\n    return add(1, 2)\n",
        "src/acme/math.py": "from .cycle import marker\n\ndef add(a, b):\n    return a + b\n",
        "src/acme/cycle.py": "from .math import add\nmarker = 1\n",
    }
    index = PythonSymbolIndex.build(files)
    assert index.paths_for_symbols(("calculate_total",)) == ("src/acme/service.py",)
    assert index.imported_paths("src/acme/service.py") == ("src/acme/math.py",)
    assert index.import_closure(("src/acme/service.py",)) == (
        "src/acme/cycle.py",
        "src/acme/math.py",
    )
    assert index.definition_ranges("src/acme/service.py", ("calculate_total",)) == ((3, 4),)


def test_symbol_index_does_not_execute_or_resolve_dynamic_imports(tmp_path):
    sentinel = tmp_path / "executed"
    files = {
        "src/acme/dynamic.py": (
            "import importlib\n"
            f"open({str(sentinel)!r}, 'w').write('owned')\n"
            "loaded = importlib.import_module('acme.hidden')\n"
        ),
        "src/acme/hidden.py": "value = 1\n",
    }
    index = PythonSymbolIndex.build(files)
    assert index.imported_paths("src/acme/dynamic.py") == ()
    assert not sentinel.exists()


def test_symbol_index_order_is_independent_of_input_mapping_order():
    forward = {
        "src/pkg/b.py": "def beta():\n    pass\n",
        "src/pkg/a.py": "def alpha():\n    pass\n",
    }
    reverse = dict(reversed(tuple(forward.items())))
    assert PythonSymbolIndex.build(forward).modules == PythonSymbolIndex.build(reverse).modules
