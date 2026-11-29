# Family Tree Visualizer

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Tests](https://img.shields.io/badge/Pytest-40%20tests-green)

A Tkinter desktop app for building, exploring, and sharing family trees with a
strict single-parent model and a Unicode-aware tidy-tree layout. It exports a
single self-contained HTML file with a zoomable SVG view and a click-to-drill
Explorer view, so a tree can be edited locally and shared anywhere.

## Features

## Screenshots

### Desktop Application (Tkinter + Dynamic Tidy-Tree Layout)
![Desktop Family Tree Visualizer](docs/screenshots/desktop-app.png)

### Interactive HTML Export — Full Tree (SVG with Zoom, Pan & Search)
![Interactive SVG Tree View](docs/screenshots/html-svg-view.png)

### Interactive HTML Export — Explorer View (Parent → Children Drill-Down)
![Explorer View](docs/screenshots/html-explorer-view.png)

- **Desktop GUI:** add, edit, and delete people; connect parents to children;
  navigate a scrollable, dynamically sized canvas with Windows/Mac/Linux zoom
  controls (Zoom In / Zoom Out / Fit / 100% and Ctrl + Mouse Wheel).
- **Unicode-aware card sizing:** label-aware box measurement keeps long Armenian
  and English names plus `(birth–death)` ranges fully inside their cards, with
  orthogonal connectors and crisp, zoom-reactive text.
- **Dual-mode HTML export:** a self-contained report with a zoomable/pannable
  inline SVG tree, a clickable Parent → Children Explorer with breadcrumbs, and
  live case-insensitive search across Armenian and English names.
- **JSON import/export:** save a complete tree and restore it later; malformed
  or unsafe input is sanitized on load.

## Quick Start

### Option A — Fast setup with uv (recommended)

```bash
git clone https://github.com/Armine05/family-tree-visualizer.git
cd family-tree-visualizer
uv sync
uv run python app.py
```

### Option B — Standard pip + venv

```bash
git clone https://github.com/Armine05/family-tree-visualizer.git
cd family-tree-visualizer
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

> **Ubuntu / Debian / Linux Mint note:** Tkinter is a system package, not a PyPI
> dependency. If the GUI fails to start, install it with
> `sudo apt install python3-tk`.

Typical workflow: use **Add** to create people, **Relation** to connect a parent
to a child, **HTML** to export a shareable report, and **JSON** / **Open JSON**
to save and restore your work.

## Architecture & Engineering Decisions

### Strict single-parent forest invariant

`FamilyTree.add_parent_child()` rejects missing IDs, self-loops, duplicate
edges, a second parent for the same child, and any edge that would create a
cycle. Cycle detection is a breadth-first search with $O(V + E)$ complexity, so
the graph always remains a cycle-free forest where every person has at most one
parent. `load_dict()` treats JSON as untrusted input and skips malformed people
and invalid, duplicate, second-parent, or cyclic edges.

### Variable-width Reingold–Tilford layout

`hierarchical_layout()` assigns roots by earliest valid birth year (then largest
branch, then smallest pid), orders children by birth year and pid, and packs
subtrees bottom-up from their actual measured widths. Every card is sized from
its own label by `estimate_node_size()` / `compute_node_sizes()`, with generous
per-character allowances for Armenian and English Unicode text. A guaranteed
horizontal gap between sibling boxes, plus parent centring and global x=0
centering, keeps even 40+ person trees readable without overlap.

### Security-first HTML export

Every user-controlled field is escaped with `html.escape(..., quote=True)` in
SVG text, tooltips, tables, and relationship lists. The Explorer and search UI
builds nodes with `document.createElement` and `textContent` (never `innerHTML`
with user data), and embedded JSON escapes `<`, `>`, `&`, U+2028, and U+2029 so a
`</script>` payload can never break out of its script tag. The report has no
external CSS, JavaScript, fonts, or images.

## Project Structure

```text
.
├── app.py                  # Tkinter GUI, canvas zoom, draw_tree()
├── exporter.py             # Dual-view, XSS-safe HTML/SVG export
├── models.py               # Person, FamilyTree, tidy-tree layout
├── tests/
│   └── test_family_tree.py # 40 unit tests
├── pyproject.toml          # uv / PEP 621 project metadata
├── requirements.txt        # pip-compatible dependencies
└── README.md
```

## Running Tests

```bash
uv run pytest -v
```

or, with a plain virtualenv:

```bash
pytest -v
```

The 40 unit tests cover graph invariants, cycle rejection, defensive JSON
loading, layout geometry and Unicode label sizing, zoom helpers, and XSS-safe
HTML export. They run headlessly with Matplotlib's Agg backend.
