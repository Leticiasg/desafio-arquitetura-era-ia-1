"""Mede o acoplamento de cada módulo de app/helpdesk e desenha o gráfico A × I.

Uso: python metrics/coupling.py <caminho de app/helpdesk> <nome>
Grava metrics/results/<nome>.csv e metrics/results/<nome>.svg.

Régua:
- Componente: cada arquivo .py da pasta medida (subpastas incluídas), menos os __init__.py,
  identificado pelo caminho com pontos a partir dela (ex.: adapters.gateway).
- Dependência: um import, relativo ou absoluto, que aponta para outro componente.
  Bibliotecas externas e da biblioteca padrão não contam. Cada componente conta uma vez.
- Ca: quantos componentes importam este. Ce: quantos este importa.
- I = Ce / (Ce + Ca), ou 0 se os dois são 0.
- A = classes que herdam diretamente de Protocol ou ABC / total de classes do módulo, ou 0 sem classes.
- D = |A + I - 1|. Os três valores são arredondados para 2 casas no fim.
"""
import ast
import csv
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ABSTRACT_BASES = {"Protocol", "ABC"}
COLUMNS = [20, 30, 230, 270, 310]  # posição x de cada coluna da tabela no gráfico


def components(root: Path) -> dict[str, Path]:
    found = {}
    for path in sorted(root.rglob("*.py")):
        if path.name == "__init__.py":
            continue
        found[".".join(path.relative_to(root).with_suffix("").parts)] = path
    return found


def package_of(path: Path, root: Path) -> list[str]:
    """Pacote onde o módulo está, como lista de partes a partir da raiz medida."""
    return list(path.relative_to(root).parent.parts)


def imported_names(tree: ast.Module, package: list[str], root_name: str) -> set[str]:
    """Candidatos a componente para cada import, com o caminho a partir da raiz medida."""
    candidates = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] == root_name:
                    candidates.add(".".join(parts[1:]))
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # import relativo: sobe (level - 1) pacotes a partir do atual
                if node.level - 1 > len(package):
                    continue
                base = package[:len(package) - (node.level - 1)]
            else:
                parts = (node.module or "").split(".")
                if parts[0] != root_name:
                    continue  # biblioteca externa ou padrão
                base, node_module = [], ".".join(parts[1:])
            module = node.module if node.level else node_module
            target = base + (module.split(".") if module else [])
            candidates.add(".".join(target))  # "from x.y import Nome": o módulo x.y
            for alias in node.names:  # "from x import y": y pode ser um módulo
                candidates.add(".".join(target + [alias.name]))
    return candidates


def is_abstract(cls: ast.ClassDef) -> bool:
    for base in cls.bases:
        if isinstance(base, ast.Subscript):  # Protocol[T]
            base = base.value
        name = base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", None)
        if name in ABSTRACT_BASES:
            return True
    return False


def two_places(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def measure(root: Path) -> list[dict]:
    comps = components(root)
    deps: dict[str, set[str]] = {}
    abstractness: dict[str, float] = {}
    for name, path in comps.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        found = imported_names(tree, package_of(path, root), root.name)
        deps[name] = {c for c in found if c in comps and c != name}
        classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
        abstractness[name] = sum(map(is_abstract, classes)) / len(classes) if classes else 0.0
    rows = []
    for name in comps:
        ce = len(deps[name])
        ca = sum(1 for other in comps if name in deps[other])
        i = ce / (ce + ca) if ce + ca else 0.0
        a = abstractness[name]
        rows.append({"component": name, "ca": ca, "ce": ce, "i": two_places(i), "a": two_places(a),
                     "d": two_places(abs(a + i - 1))})
    return rows


def svg(rows: list[dict], title: str) -> str:
    size, pad = 520, 60
    x = lambda v: pad + float(v) * size  # noqa: E731
    y = lambda v: pad + (1 - float(v)) * size  # noqa: E731
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size + 2 * pad + 340}" height="{size + 2 * pad}" '
        'font-family="sans-serif" font-size="12">',
        '<rect width="100%" height="100%" fill="white"/>',
        f'<text x="{pad}" y="30" font-size="16">{title}: abstração (A) × instabilidade (I)</text>',
        # zona de dor: A < 0,5, I < 0,5 e D >= 0,5 (triângulo junto da origem)
        f'<polygon points="{x(0)},{y(0)} {x(0.5)},{y(0)} {x(0)},{y(0.5)}" fill="#f4c7c3"/>',
        f'<text x="{x(0.03)}" y="{y(0.42)}" fill="#a33">zona de dor</text>',
        f'<rect x="{x(0)}" y="{y(1)}" width="{size}" height="{size}" fill="none" stroke="#333"/>',
        f'<line x1="{x(0)}" y1="{y(1)}" x2="{x(1)}" y2="{y(0)}" stroke="#2a6" stroke-width="2"/>',
        f'<text x="{x(0.55)}" y="{y(0.5)}" fill="#2a6">Main Sequence (A + I = 1)</text>',
        f'<text x="{x(0.5)}" y="{y(0) + 40}" text-anchor="middle">I = Ce / (Ce + Ca)</text>',
        f'<text x="20" y="{y(0.5)}" transform="rotate(-90 20 {y(0.5)})" text-anchor="middle">A</text>',
    ]
    for tick in (0, 0.5, 1):
        out.append(f'<text x="{x(tick)}" y="{y(0) + 18}" text-anchor="middle">{tick}</text>')
        out.append(f'<text x="{x(0) - 8}" y="{y(tick) + 4}" text-anchor="end">{tick}</text>')
    # Pontos numerados; os nomes ficam na tabela ao lado, para não se sobreporem.
    ordered = sorted(rows, key=lambda r: r["component"])
    by_point: dict[tuple, list[str]] = {}
    for n, row in enumerate(ordered, start=1):
        by_point.setdefault((row["i"], row["a"]), []).append(str(n))
    for (i, a), numbers in sorted(by_point.items()):
        out.append(f'<circle cx="{x(i)}" cy="{y(a)}" r="5" fill="#246"/>')
        out.append(f'<text x="{x(i)}" y="{y(a) - 10}" text-anchor="middle">{",".join(numbers)}</text>')
    left = size + 2 * pad
    for col, (label, anchor) in enumerate([("#", "end"), ("componente", "start"), ("I", "end"),
                                           ("A", "end"), ("D", "end")]):
        out.append(f'<text x="{left + COLUMNS[col]}" y="{pad}" font-weight="bold" '
                   f'text-anchor="{anchor}">{label}</text>')
    for n, row in enumerate(ordered, start=1):
        values = [n, row["component"], row["i"], row["a"], row["d"]]
        anchors = ["end", "start", "end", "end", "end"]
        for col, value in enumerate(values):
            out.append(f'<text x="{left + COLUMNS[col]}" y="{pad + 18 * n}" '
                       f'text-anchor="{anchors[col]}">{value}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("uso: python metrics/coupling.py <caminho de app/helpdesk> <nome>")
    root, name = Path(sys.argv[1]).resolve(), sys.argv[2]
    rows = measure(root)
    results = Path(__file__).resolve().parent / "results"
    results.mkdir(exist_ok=True)
    with (results / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["component", "ca", "ce", "i", "a", "d"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (results / f"{name}.svg").write_text(svg(rows, name), encoding="utf-8")
    for row in rows:
        print(",".join(str(row[k]) for k in ("component", "ca", "ce", "i", "a", "d")))


if __name__ == "__main__":
    main()
