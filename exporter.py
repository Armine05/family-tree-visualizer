"""Self-contained HTML export for family trees.

The exported report contains an inline, interactive SVG tree rendered directly
from the model. It has no external scripts, styles, or images, so the file can
be opened offline or shared as-is.
"""

import html
import json

from models import COLORS, hierarchical_layout


PX_PER_UNIT_X = 64
PX_PER_UNIT_Y = 72
SVG_PADDING = 40


def _svg_box_size(label):
    """Return pixel ``(width, height)`` sized for 14px/12px SVG labels."""
    lines = str(label).split("\n")
    max_chars = max((len(line) for line in lines), default=0)
    return max(120, int(max_chars * 10.5 + 36)), (48 if len(lines) == 1 else 68)


def _text(value):
    """Return a plain string for possibly untrusted input."""
    return "" if value is None else str(value)


def _escaped(value, fallback="—"):
    """Escape a user-controlled value for safe insertion into HTML or SVG."""
    text = _text(value)
    if not text:
        return fallback
    return html.escape(text, quote=True)


def _year_label(birth, death):
    """Build an escaped year label such as ``(1932–2008)``."""
    birth = _text(birth)
    death = _text(death)
    if birth and death:
        return f"({html.escape(birth, quote=True)}–{html.escape(death, quote=True)})"
    if birth:
        return f"({html.escape(birth, quote=True)})"
    if death:
        return f"(?–{html.escape(death, quote=True)})"
    return ""


def _embedded_json(ft):
    """Return a script-safe JSON literal describing people and relationships.

    Characters that could terminate a <script> element or corrupt the JavaScript
    string are escaped as Unicode sequences before the JSON is embedded.
    """
    parent_of = {child: parent for parent, child in ft.parent_edges}
    people = []
    for pid, person in ft.people.items():
        people.append(
            {
                "pid": pid,
                "name": person.name,
                "birth": person.birth_year,
                "death": person.death_year,
                "notes": person.notes,
                "gender": person.gender,
                "parent": parent_of.get(pid),
                "children": [
                    child for parent, child in ft.parent_edges if parent == pid
                ],
            }
        )
    raw = json.dumps({"people": people}, ensure_ascii=False)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _svg_tree(ft):
    """Return ``(svg, width, height, root_x, root_y)`` for the tree.

    Cards are sized directly for 14px names / 12px years, while layout centres
    still come from the width-aware tidy tree. Returns zeroed values when the
    tree is empty.
    """
    graph = ft.build_graph()
    positions = hierarchical_layout(graph)
    if not positions:
        return "", 0, 0, 0.0, 0.0

    labels = {
        node: (
            graph.nodes[node].get("label")
            or graph.nodes[node].get("name")
            or str(node)
        )
        for node in graph.nodes()
    }
    boxes = {node: _svg_box_size(label) for node, label in labels.items()}

    min_x = min(x for x, _ in positions.values())
    max_x = max(x for x, _ in positions.values())
    min_y = min(y for _, y in positions.values())
    max_y = max(y for _, y in positions.values())
    widest = max(box[0] for box in boxes.values())
    tallest = max(box[1] for box in boxes.values())

    width = int((max_x - min_x) * PX_PER_UNIT_X + widest + 2 * SVG_PADDING)
    height = int((max_y - min_y) * PX_PER_UNIT_Y + tallest + 2 * SVG_PADDING)

    def to_svg(x, y):
        return (
            SVG_PADDING + widest / 2.0 + (x - min_x) * PX_PER_UNIT_X,
            SVG_PADDING + tallest / 2.0 + (max_y - y) * PX_PER_UNIT_Y,
        )

    # The oldest root sits at the top-left of the drawing; centre on it.
    top_nodes = [node for node, (_, y) in positions.items() if y == max_y]
    primary_root = min(top_nodes, key=lambda node: positions[node][0])
    root_x, root_y = to_svg(*positions[primary_root])

    edges = []
    for parent_id, child_id in ft.parent_edges:
        if parent_id not in positions or child_id not in positions:
            continue
        parent_x, parent_y = to_svg(*positions[parent_id])
        child_x, child_y = to_svg(*positions[child_id])
        parent_bottom = parent_y + boxes[parent_id][1] / 2.0
        child_top = child_y - boxes[child_id][1] / 2.0
        mid_y = (parent_bottom + child_top) / 2.0
        path = (
            f"M {parent_x:.1f} {parent_bottom:.1f} "
            f"V {mid_y:.1f} H {child_x:.1f} V {child_top:.1f}"
        )
        edges.append(
            f'<path class="tree-edge" d="{path}" '
            'marker-end="url(#tree-arrow)"/>'
        )

    cards = []
    for pid in graph.nodes():
        if pid not in positions:
            continue
        person = ft.people.get(pid)
        if person is None:
            continue

        centre_x, centre_y = to_svg(*positions[pid])
        rect_w, rect_h = boxes[pid]
        left = centre_x - rect_w / 2.0
        top = centre_y - rect_h / 2.0
        colour = COLORS.get(person.gender, "#4A90D9")

        name = html.escape(_text(person.name), quote=True)
        full_name = html.escape(_text(person.name), quote=True)
        birth = html.escape(_text(person.birth_year), quote=True)
        death = html.escape(_text(person.death_year), quote=True)
        notes = html.escape(_text(person.notes), quote=True)
        years = _year_label(person.birth_year, person.death_year)

        tooltip = (
            f"Name: {full_name}\n"
            f"Birth: {birth or '—'}\n"
            f"Death: {death or '—'}\n"
            f"Notes: {notes or '—'}"
        )

        if years:
            name_y = top + rect_h * 0.35
            years_y = top + rect_h * 0.72
            years_text = (
                f'<text class="node-years" x="{centre_x:.1f}" '
                f'y="{years_y:.1f}">{years}</text>'
            )
        else:
            name_y = centre_y
            years_text = ""

        cards.append(
            f'<g class="tree-node" data-pid="{pid}">'
            f"<title>{tooltip}</title>"
            f'<rect x="{left:.1f}" y="{top:.1f}" '
            f'width="{rect_w:.1f}" height="{rect_h:.1f}" '
            'rx="10" ry="10" fill="' + colour + '" '
            'stroke="#ffffff" stroke-width="2" '
            'filter="url(#card-shadow)"/>'
            f'<text class="node-name" x="{centre_x:.1f}" '
            f'y="{name_y:.1f}">{name}</text>'
            + years_text
            + "</g>"
        )

    svg_markup = (
        f'<svg id="tree-svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" '
        'xmlns="http://www.w3.org/2000/svg" role="img" '
        'aria-label="Interactive family tree">'
        "<defs>"
        '<filter id="card-shadow" x="-20%" y="-20%" '
        'width="140%" height="140%">'
        '<feDropShadow dx="0" dy="3" stdDeviation="3" '
        'flood-color="#1f2d3d" flood-opacity="0.28"/>'
        "</filter>"
        '<filter id="gold-glow" x="-30%" y="-30%" '
        'width="160%" height="160%">'
        '<feDropShadow dx="0" dy="0" stdDeviation="5" '
        'flood-color="#F1C40F" flood-opacity="0.95"/>'
        "</filter>"
        '<marker id="tree-arrow" viewBox="0 0 8 8" '
        'refX="8" refY="4" markerWidth="8" markerHeight="8" '
        'orient="auto">'
        '<path d="M 0 0 L 8 4 L 0 8 z" fill="#2C3E50"/>'
        "</marker>"
        "</defs>"
        '<g id="tree-group">'
        + "".join(edges)
        + "".join(cards)
        + "</g></svg>"
    )
    return svg_markup, width, height, root_x, root_y


_TREE_SCRIPT = r"""
<script>
(function () {
  var DATA = __TREE_DATA__;
  var people = DATA.people || [];
  var byId = {};
  people.forEach(function (person) { byId[person.pid] = person; });

  function validYear(value) {
    var text = String(value == null ? "" : value).trim();
    if (!text || !/^[-+]?\d+$/.test(text)) { return null; }
    return parseInt(text, 10);
  }

  var descendantCache = {};
  function descendants(pid) {
    if (descendantCache[pid] !== undefined) { return descendantCache[pid]; }
    var total = 0;
    people.forEach(function (person) {
      if (person.parent === pid) { total += 1 + descendants(person.pid); }
    });
    descendantCache[pid] = total;
    return total;
  }
  people.forEach(function (person) { person.descendants = descendants(person.pid); });

  function comparePeople(a, b) {
    var ay = validYear(a.birth);
    var by = validYear(b.birth);
    if (ay !== by) {
      if (ay === null) { return 1; }
      if (by === null) { return -1; }
      return ay - by;
    }
    if (a.descendants !== b.descendants) { return b.descendants - a.descendants; }
    return a.pid - b.pid;
  }

  var roots = people.filter(function (person) {
    return person.parent === null || byId[person.parent] === undefined;
  });
  roots.sort(comparePeople);
  function primaryRoot() { return roots[0] || people[0]; }

  function pathTo(pid) {
    var path = [];
    var current = byId[pid];
    var guard = 0;
    while (current && guard++ < 1000) {
      path.unshift(current.pid);
      current = (current.parent !== null && byId[current.parent]) ? byId[current.parent] : null;
    }
    var startsAtRoot = path.length && roots.some(function (root) { return root.pid === path[0]; });
    if (!startsAtRoot) {
      path = [primaryRoot().pid];
      if (byId[pid] && path[0] !== pid) { path.push(pid); }
    }
    return path;
  }

  function formatYears(person) {
    var birth = person.birth ? String(person.birth) : "";
    var death = person.death ? String(person.death) : "";
    if (birth && death) { return "(" + birth + "–" + death + ")"; }
    if (birth) { return "(" + birth + ")"; }
    if (death) { return "(?–" + death + ")"; }
    return "";
  }

  // ---------------- Full tree SVG viewer ----------------
  var viewport = document.getElementById("tree-viewport");
  var svg = document.getElementById("tree-svg");
  var group = document.getElementById("tree-group");
  var readout = document.getElementById("zoom-readout");
  var W = __SVG_W__;
  var H = __SVG_H__;
  var ROOT_X = __ROOT_X__;
  var ROOT_Y = __ROOT_Y__;
  var scale = 1;
  var tx = 0;
  var ty = 0;
  var currentView = "svg";

  function apply() {
    group.setAttribute("transform", "translate(" + tx + " " + ty + ") scale(" + scale + ")");
    if (readout) { readout.textContent = Math.round(scale * 100) + "%"; }
  }

  function svgPoint(clientX, clientY) {
    var point = svg.createSVGPoint();
    point.x = clientX;
    point.y = clientY;
    var matrix = svg.getScreenCTM();
    return matrix ? point.matrixTransform(matrix.inverse()) : point;
  }

  function zoomAt(factor, clientX, clientY) {
    var point = svgPoint(clientX, clientY);
    var next = Math.max(0.25, Math.min(3, scale * factor));
    var ratio = next / scale;
    tx = point.x - ratio * (point.x - tx);
    ty = point.y - ratio * (point.y - ty);
    scale = next;
    apply();
  }

  function centreAt(nextScale) {
    scale = nextScale;
    tx = (viewport.clientWidth - W * scale) / 2;
    ty = (viewport.clientHeight - H * scale) / 2;
    apply();
  }

  function fit() {
    var ratio = Math.min(viewport.clientWidth / W, viewport.clientHeight / H);
    centreAt(Math.min(1, ratio * 0.96));
  }

  function focusRoot() {
    scale = 1;
    tx = viewport.clientWidth / 2 - ROOT_X;
    ty = 60;
    apply();
  }

  function highlight(pid) {
    var nodes = svg.querySelectorAll(".tree-node");
    for (var i = 0; i < nodes.length; i++) { nodes[i].classList.remove("highlighted"); }
    var node = svg.querySelector('.tree-node[data-pid="' + pid + '"]');
    if (node) { node.classList.add("highlighted"); }
  }

  function focusPersonInSvg(pid) {
    var node = svg.querySelector('.tree-node[data-pid="' + pid + '"]');
    if (!node) { return; }
    highlight(pid);
    var rect = node.querySelector("rect");
    var cx = parseFloat(rect.getAttribute("x")) + parseFloat(rect.getAttribute("width")) / 2;
    var cy = parseFloat(rect.getAttribute("y")) + parseFloat(rect.getAttribute("height")) / 2;
    scale = Math.max(1, scale);
    tx = viewport.clientWidth / 2 - cx * scale;
    ty = viewport.clientHeight / 2 - cy * scale;
    apply();
  }

  function buttonZoom(id, factor) {
    var target = document.getElementById(id);
    if (!target) { return; }
    target.addEventListener("click", function () {
      var rect = viewport.getBoundingClientRect();
      zoomAt(factor, rect.left + rect.width / 2, rect.top + rect.height / 2);
    });
  }
  buttonZoom("zoom-in", 1.25);
  buttonZoom("zoom-out", 1 / 1.25);
  document.getElementById("fit-view").addEventListener("click", fit);
  document.getElementById("reset-zoom").addEventListener("click", focusRoot);

  var dragging = false;
  var last = null;
  viewport.addEventListener("pointerdown", function (event) {
    if (event.button !== 0) { return; }
    dragging = true;
    last = svgPoint(event.clientX, event.clientY);
    viewport.setPointerCapture(event.pointerId);
    viewport.style.cursor = "grabbing";
  });
  viewport.addEventListener("pointermove", function (event) {
    if (!dragging) { return; }
    var point = svgPoint(event.clientX, event.clientY);
    tx += point.x - last.x;
    ty += point.y - last.y;
    last = point;
    apply();
  });
  function stopDrag(event) {
    dragging = false;
    viewport.style.cursor = "grab";
    if (event && viewport.hasPointerCapture(event.pointerId)) {
      viewport.releasePointerCapture(event.pointerId);
    }
  }
  viewport.addEventListener("pointerup", stopDrag);
  viewport.addEventListener("pointercancel", stopDrag);
  viewport.addEventListener("wheel", function (event) {
    event.preventDefault();
    zoomAt(event.deltaY < 0 ? 1.1 : 1 / 1.1, event.clientX, event.clientY);
  }, { passive: false });

  // ---------------- Explorer view ----------------
  var breadcrumb = [];

  function clearNode(node) {
    while (node.firstChild) { node.removeChild(node.firstChild); }
  }

  function createPersonCard(person, prominent) {
    var card = document.createElement("div");
    card.className = "explorer-card" + (prominent ? " prominent" : "");
    card.style.backgroundColor = person.gender === "female" ? "#E0607E" : "#4A90D9";

    var name = document.createElement("div");
    name.className = "explorer-name";
    name.textContent = person.name;
    card.appendChild(name);

    var years = document.createElement("div");
    years.className = "explorer-years";
    years.textContent = formatYears(person);
    card.appendChild(years);

    if (person.notes) {
      var notes = document.createElement("div");
      notes.className = "explorer-notes";
      notes.textContent = person.notes;
      card.appendChild(notes);
    }

    if (!prominent) {
      card.addEventListener("click", function () {
        breadcrumb = pathTo(person.pid);
        renderExplorer();
      });
    }
    return card;
  }

  function renderExplorer() {
    if (!breadcrumb.length) { breadcrumb = [primaryRoot().pid]; }

    var select = document.getElementById("root-select");
    if (select) {
      clearNode(select);
      roots.forEach(function (root) {
        var option = document.createElement("option");
        option.value = String(root.pid);
        option.textContent = root.name;
        select.appendChild(option);
      });
      select.value = String(breadcrumb[0]);
    }

    var crumbs = document.getElementById("breadcrumb");
    if (crumbs) {
      clearNode(crumbs);
      breadcrumb.forEach(function (pid, index) {
        if (index > 0) {
          var separator = document.createElement("span");
          separator.className = "crumb-separator";
          separator.textContent = "›";
          crumbs.appendChild(separator);
        }
        var crumb = document.createElement("button");
        crumb.type = "button";
        crumb.className = "crumb";
        crumb.textContent = (index === 0 ? "🏠 " : "") + (byId[pid] ? byId[pid].name : pid);
        (function (keep) {
          crumb.addEventListener("click", function () {
            breadcrumb = breadcrumb.slice(0, keep + 1);
            renderExplorer();
          });
        })(index);
        crumbs.appendChild(crumb);
      });
    }

    var content = document.getElementById("explorer-content");
    if (!content) { return; }
    clearNode(content);
    var current = byId[breadcrumb[breadcrumb.length - 1]];
    if (!current) { return; }

    content.appendChild(createPersonCard(current, true));
    var arrow = document.createElement("div");
    arrow.className = "explorer-arrow";
    arrow.textContent = "↓";
    content.appendChild(arrow);

    var children = people.filter(function (person) { return person.parent === current.pid; });
    if (!children.length) {
      var empty = document.createElement("div");
      empty.className = "empty-branch";
      empty.textContent = "No children recorded in this branch.";
      content.appendChild(empty);
    } else {
      var row = document.createElement("div");
      row.className = "child-row";
      children.forEach(function (child) { row.appendChild(createPersonCard(child, false)); });
      content.appendChild(row);
    }
  }

  var rootSelect = document.getElementById("root-select");
  if (rootSelect) {
    rootSelect.addEventListener("change", function (event) {
      breadcrumb = [parseInt(event.target.value, 10)];
      renderExplorer();
    });
  }
  var backButton = document.getElementById("explorer-back");
  if (backButton) {
    backButton.addEventListener("click", function () {
      if (breadcrumb.length > 1) { breadcrumb.pop(); }
      else { breadcrumb = [primaryRoot().pid]; }
      renderExplorer();
    });
  }

  // ---------------- Shared live search ----------------
  var search = document.getElementById("person-search");
  var results = document.getElementById("search-results");
  function clearResults() {
    if (results) {
      results.style.display = "none";
      clearNode(results);
    }
  }
  function choosePerson(pid) {
    clearResults();
    if (search) { search.value = ""; }
    if (currentView === "explorer") {
      breadcrumb = pathTo(pid);
      renderExplorer();
    } else {
      focusPersonInSvg(pid);
    }
  }
  function renderResults(query) {
    clearResults();
    if (!results || !query.trim()) { return; }
    var needle = query.toLocaleLowerCase();
    var matches = people.filter(function (person) {
      return person.name && person.name.toLocaleLowerCase().indexOf(needle) >= 0;
    }).slice(0, 12);
    matches.forEach(function (person) {
      var item = document.createElement("button");
      item.type = "button";
      item.className = "search-item";
      var name = document.createElement("span");
      name.className = "search-name";
      name.textContent = person.name;
      item.appendChild(name);
      var meta = document.createElement("small");
      var parent = (person.parent !== null && byId[person.parent]) ? byId[person.parent].name : "";
      meta.textContent = formatYears(person) + (parent ? " · Parent: " + parent : "");
      item.appendChild(meta);
      item.addEventListener("click", function () { choosePerson(person.pid); });
      results.appendChild(item);
    });
    results.style.display = matches.length ? "block" : "none";
  }
  if (search) {
    search.addEventListener("input", function (event) { renderResults(event.target.value); });
    search.addEventListener("keydown", function (event) {
      if (event.key === "Enter" && results) {
        var first = results.querySelector(".search-item");
        if (first) { first.click(); }
      }
    });
  }

  // ---------------- View tabs ----------------
  var tabSvg = document.getElementById("tab-svg");
  var tabExplorer = document.getElementById("tab-explorer");
  var svgView = document.getElementById("svg-view");
  var explorerView = document.getElementById("explorer-view");
  function showView(name) {
    currentView = name;
    svgView.style.display = name === "svg" ? "block" : "none";
    explorerView.style.display = name === "explorer" ? "block" : "none";
    tabSvg.classList.toggle("active", name === "svg");
    tabExplorer.classList.toggle("active", name === "explorer");
    if (name === "explorer") { renderExplorer(); }
  }
  tabSvg.addEventListener("click", function () { showView("svg"); });
  tabExplorer.addEventListener("click", function () { showView("explorer"); });

  focusRoot();
})();
</script>
"""


class ExportManager:
    """Render a family tree and a Matplotlib figure into one HTML document."""

    @staticmethod
    def export_html(ft, fig=None, path=None, title="Family Tree"):
        """Write a standalone HTML report with an interactive inline SVG tree.

        ``fig`` is accepted for backward compatibility with callers that pass
        the Matplotlib figure, but it is intentionally ignored: the tree is
        drawn as scalable vector graphics instead of a raster image. Every
        user-controlled field is HTML-escaped, so no script can be injected.
        """
        del fig  # Kept only for API compatibility.

        safe_title = html.escape(_text(title), quote=True)
        svg_markup, svg_width, svg_height, root_x, root_y = _svg_tree(ft)

        if svg_markup:
            script = (
                _TREE_SCRIPT.replace("__SVG_W__", str(svg_width))
                .replace("__SVG_H__", str(svg_height))
                .replace("__ROOT_X__", f"{root_x:.1f}")
                .replace("__ROOT_Y__", f"{root_y:.1f}")
                .replace("__TREE_DATA__", _embedded_json(ft))
            )
            tree_view = (
                '<div class="search-bar">'
                '<input id="person-search" type="search" '
                'placeholder="Search person by name..." autocomplete="off" '
                'aria-label="Search person by name">'
                '<div id="search-results" class="search-results"></div>'
                "</div>"
                '<div class="view-tabs">'
                '<button type="button" id="tab-svg" class="active">'
                "Full Tree (SVG)</button>"
                '<button type="button" id="tab-explorer">Explorer View</button>'
                "</div>"
                '<div id="svg-view">'
                '<div class="tree-toolbar">'
                '<div class="zoom-buttons">'
                '<button type="button" id="zoom-in" aria-label="Zoom In" '
                'title="Zoom In">+</button>'
                '<button type="button" id="zoom-out" aria-label="Zoom Out" '
                'title="Zoom Out">−</button>'
                '<button type="button" id="fit-view">Fit to View</button>'
                '<button type="button" id="reset-zoom">100%</button>'
                '<span id="zoom-readout" class="zoom-readout">100%</span>'
                "</div>"
                '<div class="legend">'
                '<span><i class="swatch male"></i> Male</span>'
                '<span><i class="swatch female"></i> Female</span>'
                '<span><i class="swatch edge"></i> Parent → Child</span>'
                "</div>"
                "</div>"
                '<div id="tree-viewport" class="tree-viewport">'
                + svg_markup
                + "</div></div>"
                '<div id="explorer-view" style="display:none">'
                '<div class="explorer-top">'
                '<button type="button" id="explorer-back">⬅ Back</button>'
                '<select id="root-select" aria-label="Choose root ancestor">'
                "</select>"
                "</div>"
                '<div id="breadcrumb" class="breadcrumb"></div>'
                '<div id="explorer-content" class="explorer-content"></div>'
                "</div>"
                + script
            )
        else:
            tree_view = (
                '<div class="empty-state">'
                '<div class="empty-icon">🌳</div>'
                "<strong>No family members yet</strong>"
                "<span>Add people in the desktop app, then export again.</span>"
                "</div>"
            )

        rows = []
        for person in ft.people.values():
            icon = "👨" if person.gender == "male" else "👩"
            gender = "Male" if person.gender == "male" else "Female"
            rows.append(
                "<tr>"
                f"<td>{html.escape(_text(person.pid), quote=True)}</td>"
                f"<td><b>{html.escape(_text(person.name), quote=True)}</b></td>"
                f"<td>{_escaped(person.birth_year)}</td>"
                f"<td>{_escaped(person.death_year)}</td>"
                f"<td>{icon} {gender}</td>"
                f"<td>{_escaped(person.notes, fallback='')}</td>"
                "</tr>"
            )
        rows_html = "".join(rows) or (
            '<tr><td colspan="6">No people recorded</td></tr>'
        )

        relationships = []
        for parent_id, child_id in ft.parent_edges:
            if parent_id not in ft.people or child_id not in ft.people:
                continue
            parent_name = html.escape(_text(ft.people[parent_id].name), quote=True)
            child_name = html.escape(_text(ft.people[child_id].name), quote=True)
            relationships.append(
                f"<li><b>{parent_name}</b> → <b>{child_name}</b></li>"
            )
        relationships_html = "".join(relationships) or (
            "<li>No relationships recorded</li>"
        )

        document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: 'Segoe UI', sans-serif; background: #F0F4F8; color: #2C3E50; }}
header {{ background: linear-gradient(135deg, #2C3E50, #3498DB); color: white; padding: 2rem; text-align: center; }}
.container {{ max-width: 1100px; margin: 2rem auto; padding: 0 1rem; }}
.card {{ background: white; border-radius: 12px; box-shadow: 0 2px 12px rgba(0, 0, 0, .1); padding: 1.5rem; margin-bottom: 1.5rem; }}
.card h2 {{ border-bottom: 2px solid #3498DB; padding-bottom: .5rem; margin-bottom: 1rem; }}
.tree-toolbar {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .75rem; margin-bottom: .75rem; }}
.zoom-buttons {{ display: flex; gap: .35rem; }}
.zoom-buttons button {{ border: 1px solid #cfd8dc; background: #f8fafc; color: #2C3E50; border-radius: 6px; padding: .35rem .7rem; font-size: .85rem; cursor: pointer; }}
.zoom-buttons button:hover {{ background: #e8f1f8; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 1rem; font-size: .82rem; color: #52616b; }}
.legend span {{ display: inline-flex; align-items: center; gap: .35rem; }}
.swatch {{ width: 14px; height: 14px; border-radius: 4px; display: inline-block; border: 1px solid white; }}
.swatch.male {{ background: #4A90D9; }}
.swatch.female {{ background: #E0607E; }}
.swatch.edge {{ height: 3px; background: #2C3E50; border: none; border-radius: 2px; }}
.tree-viewport {{ height: 620px; overflow: hidden; cursor: grab; background: #F5F5F0; border-radius: 8px; border: 1px solid #d5dce0; touch-action: none; }}
.tree-viewport:active {{ cursor: grabbing; }}
.tree-edge {{ fill: none; stroke: #2C3E50; stroke-width: 1.6; }}
.node-name {{ font: 700 14px 'Segoe UI', sans-serif; fill: #ffffff; text-anchor: middle; }}
.node-years {{ font: 12px 'Segoe UI', sans-serif; fill: #ffffff; opacity: .92; text-anchor: middle; }}
.empty-state {{ min-height: 220px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: .5rem; text-align: center; color: #6b7a85; }}
.empty-icon {{ font-size: 2.4rem; }}
.zoom-readout {{ font-variant-numeric: tabular-nums; font-weight: 700; color: #2980B9; padding-left: .25rem; }}
.tree-node.highlighted rect {{ stroke: #F1C40F; stroke-width: 4; filter: url(#gold-glow); }}
.search-bar {{ position: relative; margin-bottom: .75rem; }}
.search-bar input {{ width: 100%; padding: .6rem .8rem; border: 1px solid #cfd8dc; border-radius: 8px; font-size: .9rem; }}
.search-results {{ display: none; position: absolute; top: 100%; left: 0; right: 0; z-index: 20; max-height: 260px; overflow-y: auto; background: white; border: 1px solid #cfd8dc; border-radius: 8px; box-shadow: 0 6px 18px rgba(0, 0, 0, .12); }}
.search-item {{ display: block; width: 100%; text-align: left; border: none; border-bottom: 1px solid #eef2f5; background: white; padding: .5rem .75rem; cursor: pointer; }}
.search-item:hover {{ background: #f2f7fb; }}
.search-name {{ display: block; font-weight: 700; }}
.search-results small {{ color: #6b7a85; }}
.view-tabs {{ display: flex; gap: .5rem; margin-bottom: .75rem; }}
.view-tabs button {{ border: 1px solid #cfd8dc; background: #f8fafc; border-radius: 8px 8px 0 0; padding: .45rem .9rem; font-size: .85rem; cursor: pointer; }}
.view-tabs button.active {{ background: #3498DB; color: white; border-color: #3498DB; font-weight: 700; }}
.explorer-top {{ display: flex; align-items: center; gap: .6rem; margin-bottom: .75rem; }}
.explorer-top button, .explorer-top select {{ border: 1px solid #cfd8dc; background: #f8fafc; color: #2C3E50; border-radius: 6px; padding: .35rem .7rem; font-size: .85rem; cursor: pointer; }}
.breadcrumb {{ display: flex; flex-wrap: wrap; align-items: center; gap: .35rem; margin-bottom: 1rem; }}
.crumb {{ border: none; background: #eef3f7; color: #2C3E50; border-radius: 14px; padding: .25rem .6rem; font-size: .82rem; cursor: pointer; }}
.crumb:hover {{ background: #dceaf5; }}
.crumb-separator {{ color: #90a4ae; }}
.explorer-content {{ min-height: 420px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1rem; background: #F5F5F0; border-radius: 8px; border: 1px solid #d5dce0; padding: 1.5rem; }}
.explorer-card {{ width: 190px; min-height: 84px; border-radius: 12px; padding: .8rem; color: white; border: 2px solid white; box-shadow: 0 3px 10px rgba(0, 0, 0, .18); overflow: hidden; }}
.explorer-card.prominent {{ width: 280px; min-height: 110px; }}
.explorer-card:not(.prominent) {{ cursor: pointer; }}
.explorer-name {{ font-weight: 700; font-size: 1rem; }}
.explorer-years {{ font-size: .85rem; opacity: .92; }}
.explorer-notes {{ font-size: .78rem; margin-top: .35rem; opacity: .9; }}
.explorer-arrow {{ font-size: 2rem; color: #3498DB; }}
.child-row {{ display: flex; flex-wrap: wrap; gap: 1rem; justify-content: center; }}
.empty-branch {{ color: #6b7a85; text-align: center; }}
table {{ width: 100%; border-collapse: collapse; font-size: .9rem; }}
th {{ background: #2C3E50; color: white; padding: .6rem 1rem; text-align: left; }}
td {{ padding: .5rem 1rem; border-bottom: 1px solid #eee; }}
tr:nth-child(even) td {{ background: #F7FAFC; }}
ul {{ list-style: none; columns: 2; }}
li {{ padding: .3rem 0; }}
</style>
</head>
<body>
<header>
<h1>🌳 {safe_title}</h1>
<p>People: {len(ft.people)} · Parent → Child links: {len(ft.parent_edges)}</p>
</header>
<div class="container">
<section class="card tree-card">
<h2>📊 Family tree graph</h2>
{tree_view}
</section>
<section class="card">
<h2>👥 People</h2>
<table>
<thead>
<tr><th>#</th><th>Name</th><th>Birth</th><th>Death</th><th>Gender</th><th>Notes</th></tr>
</thead>
<tbody>
{rows_html}
</tbody>
</table>
</section>
<section class="card">
<h2>🔗 Relationships</h2>
<ul>
{relationships_html}
</ul>
</section>
</div>
</body>
</html>
"""

        if path is None:
            raise ValueError("An output path is required.")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(document)
