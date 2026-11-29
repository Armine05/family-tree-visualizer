"""Unit tests for the family tree model, layout, and HTML exporter."""

import json
import re

import matplotlib

matplotlib.use("Agg")

from matplotlib.figure import Figure
import networkx as nx
import pytest

from exporter import ExportManager
from models import (
    MAX_ZOOM_SCALE,
    MIN_H_GAP,
    MIN_ZOOM_SCALE,
    FamilyTree,
    Person,
    Y_SPACING,
    clamp_zoom,
    compute_node_sizes,
    estimate_node_size,
    hierarchical_layout,
    zoom_by,
)


def make_figure():
    """Return a headless Matplotlib figure suitable for export tests."""
    figure = Figure(figsize=(4, 3))
    axis = figure.add_subplot(111)
    axis.plot([0, 1], [0, 1])
    return figure


# ---------------------------------------------------------------------------
# Person and basic tree operations
# ---------------------------------------------------------------------------


def test_person_label_formats_years():
    assert Person(1, "Alice", "1950", "2020").label() == "Alice\n(1950–2020)"
    assert Person(2, "Bob", "1975").label() == "Bob\n(1975)"
    assert Person(3, "Carol").label() == "Carol"


def test_person_normalises_unknown_gender():
    assert Person(1, "Alice", gender="other").gender == "male"


def test_zoom_helpers_clamp_and_step():
    assert clamp_zoom(0.1) == MIN_ZOOM_SCALE
    assert clamp_zoom(5.0) == MAX_ZOOM_SCALE
    assert clamp_zoom(1.5) == 1.5
    assert zoom_by(1.0) == 1.25
    assert zoom_by(1.0, 1 / 1.25) == pytest.approx(0.8)
    assert zoom_by(2.9) == MAX_ZOOM_SCALE
    assert zoom_by(0.26, 1 / 1.25) == MIN_ZOOM_SCALE


def test_add_person_assigns_sequential_ids():
    tree = FamilyTree()
    alice = tree.add_person("Alice", "1950", gender="female")
    bob = tree.add_person("Bob", "1975")

    assert (alice.pid, bob.pid) == (1, 2)
    assert tree.people == {1: alice, 2: bob}
    assert alice.gender == "female"
    assert bob.gender == "male"


def test_remove_person_cascades_edge_removal():
    tree = FamilyTree()
    alice = tree.add_person("Alice")
    bob = tree.add_person("Bob")
    carol = tree.add_person("Carol")
    dave = tree.add_person("Dave")

    tree.add_parent_child(alice.pid, bob.pid)
    tree.add_parent_child(alice.pid, carol.pid)
    tree.add_parent_child(bob.pid, dave.pid)

    tree.remove_person(bob.pid)

    assert bob.pid not in tree.people
    assert tree.parent_edges == [(alice.pid, carol.pid)]


def test_remove_missing_person_is_a_no_op():
    tree = FamilyTree()
    alice = tree.add_person("Alice")

    tree.remove_person(999)

    assert tree.people == {alice.pid: alice}


def test_add_and_remove_parent_child_edge():
    tree = FamilyTree()
    alice = tree.add_person("Alice")
    bob = tree.add_person("Bob")

    tree.add_parent_child(alice.pid, bob.pid)
    assert tree.parent_edges == [(alice.pid, bob.pid)]

    tree.remove_parent_child(alice.pid, bob.pid)
    assert tree.parent_edges == []

    tree.remove_parent_child(alice.pid, bob.pid)
    assert tree.parent_edges == []


# ---------------------------------------------------------------------------
# Strict single-parent tree invariant
# ---------------------------------------------------------------------------


def test_add_parent_child_rejects_self_loop():
    tree = FamilyTree()
    alice = tree.add_person("Alice")

    with pytest.raises(ValueError, match="own parent"):
        tree.add_parent_child(alice.pid, alice.pid)

    assert tree.parent_edges == []


def test_add_parent_child_rejects_duplicate_edge():
    tree = FamilyTree()
    alice = tree.add_person("Alice")
    bob = tree.add_person("Bob")

    tree.add_parent_child(alice.pid, bob.pid)

    with pytest.raises(ValueError, match="already exists"):
        tree.add_parent_child(alice.pid, bob.pid)

    assert tree.parent_edges == [(alice.pid, bob.pid)]


def test_add_parent_child_rejects_second_parent():
    tree = FamilyTree()
    alice = tree.add_person("Alice")
    bob = tree.add_person("Bob")
    carol = tree.add_person("Carol")

    tree.add_parent_child(alice.pid, carol.pid)

    with pytest.raises(ValueError, match="already has a parent"):
        tree.add_parent_child(bob.pid, carol.pid)

    assert tree.parent_edges == [(alice.pid, carol.pid)]


def test_add_parent_child_rejects_missing_people():
    tree = FamilyTree()
    alice = tree.add_person("Alice")

    with pytest.raises(ValueError, match="does not exist"):
        tree.add_parent_child(999, alice.pid)

    with pytest.raises(ValueError, match="does not exist"):
        tree.add_parent_child(alice.pid, 999)

    assert tree.parent_edges == []


def test_add_parent_child_rejects_multi_hop_cycle():
    tree = FamilyTree()
    alice = tree.add_person("Alice")
    bob = tree.add_person("Bob")
    carol = tree.add_person("Carol")

    tree.add_parent_child(alice.pid, bob.pid)
    tree.add_parent_child(bob.pid, carol.pid)

    with pytest.raises(ValueError, match="cycle"):
        tree.add_parent_child(carol.pid, alice.pid)

    assert tree.parent_edges == [
        (alice.pid, bob.pid),
        (bob.pid, carol.pid),
    ]


def test_creates_cycle_uses_bfs_reachability():
    tree = FamilyTree()
    alice = tree.add_person("Alice")
    bob = tree.add_person("Bob")
    carol = tree.add_person("Carol")

    tree.add_parent_child(alice.pid, bob.pid)
    tree.add_parent_child(bob.pid, carol.pid)

    assert tree.creates_cycle(carol.pid, alice.pid) is True
    assert tree.creates_cycle(alice.pid, carol.pid) is False
    assert tree.creates_cycle(alice.pid, alice.pid) is True


# ---------------------------------------------------------------------------
# Serialisation and defensive loading
# ---------------------------------------------------------------------------


def build_sample_tree():
    tree = FamilyTree()
    alice = tree.add_person("Alice", "1950", gender="female")
    bob = tree.add_person("Bob", "1975")
    carol = tree.add_person("Carol", "2000", gender="female")
    tree.add_parent_child(alice.pid, bob.pid)
    tree.add_parent_child(bob.pid, carol.pid)
    return tree


def test_to_dict_load_dict_round_trip():
    tree = build_sample_tree()
    data = tree.to_dict()

    restored = FamilyTree()
    restored.load_dict(data)

    assert restored.to_dict() == data


def test_json_round_trip_preserves_edges():
    tree = build_sample_tree()
    payload = json.loads(json.dumps(tree.to_dict()))

    restored = FamilyTree()
    restored.load_dict(payload)

    assert restored.to_dict() == tree.to_dict()


def test_build_graph_attaches_person_attributes():
    tree = FamilyTree()
    person = tree.add_person(
        "Alice", "1950", "2020", gender="female", notes="Founder"
    )

    graph = tree.build_graph()
    data = graph.nodes[person.pid]

    assert data["name"] == "Alice"
    assert data["birth_year"] == "1950"
    assert data["death_year"] == "2020"
    assert data["gender"] == "female"
    assert data["label"] == "Alice\n(1950–2020)"


def test_load_dict_skips_invalid_duplicate_and_cyclic_edges():
    payload = {
        "people": [
            {"pid": 1, "name": "Alice"},
            {"pid": 2, "name": "Bob"},
            {"pid": 3, "name": "Carol"},
            {"pid": 4, "name": "Dave"},
        ],
        "parent_edges": [
            [1, 2],  # valid
            [1, 2],  # duplicate
            [1, 1],  # self-loop
            [2, 3],  # valid
            [3, 1],  # would close a cycle
            [1, 99],  # missing child
            [2],  # malformed
            "not-an-edge",  # malformed
            [3, 4],  # valid
        ],
    }

    tree = FamilyTree()
    tree.load_dict(payload)

    assert tree.parent_edges == [(1, 2), (2, 3), (3, 4)]
    assert len(tree.people) == 4


def test_load_dict_skips_second_parent_edge():
    payload = {
        "people": [
            {"pid": 1, "name": "Alice"},
            {"pid": 2, "name": "Bob"},
            {"pid": 3, "name": "Carol"},
        ],
        "parent_edges": [
            [1, 3],  # valid
            [2, 3],  # Carol already has a parent
            [2, 1],  # still valid: Bob is a root
        ],
    }

    tree = FamilyTree()
    tree.load_dict(payload)

    assert tree.parent_edges == [(1, 3), (2, 1)]


def test_load_dict_ignores_malformed_people():
    payload = {
        "people": [
            {"pid": 1, "name": "Valid"},
            {"name": "Missing id"},
            {"pid": "not-a-number", "name": "Bad id"},
            {"pid": 2, "name": 42},
            {"pid": "3", "name": "String id"},
            {"pid": 1, "name": "Duplicate"},
            "not-a-person",
        ],
        "parent_edges": [[1, 3], [1, 2]],
    }

    tree = FamilyTree()
    tree.load_dict(payload)

    assert sorted(tree.people) == [1, 3]
    assert tree.parent_edges == [(1, 3)]


def test_load_dict_repairs_next_id():
    tree = FamilyTree()
    tree.load_dict(
        {
            "people": [
                {"pid": 5, "name": "Alice"},
                {"pid": 9, "name": "Bob"},
            ],
            "next_id": 2,
        }
    )

    new_person = tree.add_person("Carol")

    assert new_person.pid == 10


def test_load_dict_rejects_non_object_payload():
    tree = FamilyTree()

    with pytest.raises(ValueError, match="JSON object"):
        tree.load_dict([])


# ---------------------------------------------------------------------------
# Hierarchical layout
# ---------------------------------------------------------------------------


def test_hierarchical_layout_empty_graph():
    assert hierarchical_layout(nx.DiGraph()) == {}


def test_hierarchical_layout_places_every_parent_above_children():
    tree = FamilyTree()
    alice = tree.add_person("Alice")
    bob = tree.add_person("Bob")
    carol = tree.add_person("Carol")
    dave = tree.add_person("Dave")

    tree.add_parent_child(alice.pid, bob.pid)
    tree.add_parent_child(alice.pid, carol.pid)
    tree.add_parent_child(bob.pid, dave.pid)

    positions = hierarchical_layout(tree.build_graph())

    for parent_id, child_id in tree.parent_edges:
        assert positions[parent_id][1] > positions[child_id][1]

    assert positions[dave.pid][1] == pytest.approx(-2 * Y_SPACING)


def test_hierarchical_layout_uses_depth_from_single_parent():
    tree = FamilyTree()
    alice = tree.add_person("Alice")
    bob = tree.add_person("Bob")
    carol = tree.add_person("Carol")

    tree.add_parent_child(alice.pid, bob.pid)
    tree.add_parent_child(bob.pid, carol.pid)

    positions = hierarchical_layout(tree.build_graph())

    assert positions[alice.pid][1] == pytest.approx(0.0)
    assert positions[bob.pid][1] == pytest.approx(-Y_SPACING)
    assert positions[carol.pid][1] == pytest.approx(-2 * Y_SPACING)


def test_hierarchical_layout_centres_each_generation():
    tree = FamilyTree()
    root = tree.add_person("Root")
    left = tree.add_person("Left")
    right = tree.add_person("Right")
    tree.add_parent_child(root.pid, left.pid)
    tree.add_parent_child(root.pid, right.pid)

    positions = hierarchical_layout(tree.build_graph())

    assert positions[root.pid][0] == pytest.approx(0.0)
    assert positions[left.pid][0] + positions[right.pid][0] == pytest.approx(0.0)

    by_y = {}
    for x, y in positions.values():
        by_y.setdefault(y, []).append(x)
    for xs in by_y.values():
        assert sum(xs) == pytest.approx(0.0)


def test_hierarchical_layout_centers_children_under_parent():
    tree = FamilyTree()
    vache = tree.add_person("Vache", "1920")
    suren = tree.add_person("Suren", "1950")
    karen = tree.add_person("Karen", "1955")

    tree.add_parent_child(vache.pid, suren.pid)
    tree.add_parent_child(vache.pid, karen.pid)

    positions = hierarchical_layout(tree.build_graph())

    assert positions[vache.pid][0] == pytest.approx(
        (positions[suren.pid][0] + positions[karen.pid][0]) / 2.0
    )
    assert positions[vache.pid][1] > positions[suren.pid][1]
    assert positions[vache.pid][1] > positions[karen.pid][1]
    assert positions[suren.pid][0] < positions[karen.pid][0]


def test_hierarchical_layout_keeps_sibling_branches_contiguous():
    tree = FamilyTree()
    artak = tree.add_person("Artak", "1900")
    nane = tree.add_person("Nane", "1910")
    vache = tree.add_person("Vache", "1920")
    suren = tree.add_person("Suren", "1925")
    karen = tree.add_person("Karen", "1930")
    ani = tree.add_person("Ani", "1935")
    aram = tree.add_person("Aram", "1945")
    anahit = tree.add_person("Anahit", "1948")
    lilit = tree.add_person("Lilit", "1950")

    tree.add_parent_child(artak.pid, vache.pid)
    tree.add_parent_child(artak.pid, suren.pid)
    tree.add_parent_child(vache.pid, aram.pid)
    tree.add_parent_child(vache.pid, anahit.pid)
    tree.add_parent_child(nane.pid, karen.pid)
    tree.add_parent_child(nane.pid, ani.pid)
    tree.add_parent_child(karen.pid, lilit.pid)

    positions = hierarchical_layout(tree.build_graph())

    artak_branch = [
        positions[artak.pid][0],
        positions[vache.pid][0],
        positions[suren.pid][0],
        positions[aram.pid][0],
        positions[anahit.pid][0],
    ]
    nane_branch = [
        positions[nane.pid][0],
        positions[karen.pid][0],
        positions[ani.pid][0],
        positions[lilit.pid][0],
    ]

    # Every node in Artak's branch stays left of every node in Nane's branch.
    assert max(artak_branch) < min(nane_branch)
    assert positions[vache.pid][0] < positions[suren.pid][0]
    assert positions[karen.pid][0] < positions[ani.pid][0]


def test_hierarchical_layout_orders_roots_by_earliest_birth_year():
    tree = FamilyTree()
    artak = tree.add_person("Artak", "1900")
    nane = tree.add_person("Nane", "1910")
    unknown = tree.add_person("Unknown")

    artak_child = tree.add_person("Artak Child", "1930")
    nane_child_one = tree.add_person("Nane Child One", "1935")
    nane_child_two = tree.add_person("Nane Child Two", "1938")
    nane_child_three = tree.add_person("Nane Child Three", "1940")
    unknown_child = tree.add_person("Unknown Child", "1945")

    tree.add_parent_child(artak.pid, artak_child.pid)
    for child in (nane_child_one, nane_child_two, nane_child_three):
        tree.add_parent_child(nane.pid, child.pid)
    tree.add_parent_child(unknown.pid, unknown_child.pid)

    positions = hierarchical_layout(tree.build_graph())

    # Artak is oldest despite having the smallest branch. A missing birth
    # year is ordered last.
    assert positions[artak.pid][0] < positions[nane.pid][0]
    assert positions[nane.pid][0] < positions[unknown.pid][0]


def test_hierarchical_layout_root_ties_prefer_larger_branch():
    tree = FamilyTree()
    small = tree.add_person("Small Branch", "1900")
    large = tree.add_person("Large Branch", "1900")

    small_child = tree.add_person("Small Child", "1930")
    large_child_one = tree.add_person("Large Child One", "1931")
    large_child_two = tree.add_person("Large Child Two", "1932")
    large_child_three = tree.add_person("Large Child Three", "1933")

    tree.add_parent_child(small.pid, small_child.pid)
    for child in (large_child_one, large_child_two, large_child_three):
        tree.add_parent_child(large.pid, child.pid)

    positions = hierarchical_layout(tree.build_graph())

    assert positions[large.pid][0] < positions[small.pid][0]


def test_hierarchical_layout_keeps_40_node_tree_readable():
    tree = FamilyTree()
    root = tree.add_person("Root", "1900")

    generation_one = [
        tree.add_person(f"G1-{index}", str(1920 + index)) for index in range(3)
    ]
    for parent in generation_one:
        tree.add_parent_child(root.pid, parent.pid)

    generation_two = []
    for parent_index, parent in enumerate(generation_one):
        for child_index in range(3):
            child = tree.add_person(
                f"G2-{parent_index}-{child_index}",
                str(1940 + parent_index * 3 + child_index),
            )
            tree.add_parent_child(parent.pid, child.pid)
            generation_two.append(child)

    generation_three = []
    for index in range(12):
        parent = generation_two[index % len(generation_two)]
        child = tree.add_person(f"G3-{index}", str(1960 + index))
        tree.add_parent_child(parent.pid, child.pid)
        generation_three.append(child)

    for index in range(15):
        parent = generation_three[index % len(generation_three)]
        child = tree.add_person(f"G4-{index}", str(1980 + index))
        tree.add_parent_child(parent.pid, child.pid)

    assert len(tree.people) == 40
    assert len(tree.parent_edges) == 39

    graph = tree.build_graph()
    positions = hierarchical_layout(graph)
    assert len(positions) == 40
    sizes = compute_node_sizes(graph)

    levels = {}
    for node, (x, y) in positions.items():
        levels.setdefault(y, []).append(node)
    assert len(levels) == 5

    for nodes in levels.values():
        nodes.sort(key=lambda node: positions[node][0])
        for left, right in zip(nodes, nodes[1:]):
            gap = (positions[right][0] - sizes[right][0] / 2) - (
                positions[left][0] + sizes[left][0] / 2
            )
            assert gap >= MIN_H_GAP - 1e-9


def test_estimate_node_size_scales_with_label():
    short = estimate_node_size("Եղո")
    medium = estimate_node_size("Մարգարիտ")
    long_two_line = estimate_node_size(
        "Ալեքսանդր Հովհաննիսյան\n(1922–1998)"
    )

    assert short[0] < medium[0] < long_two_line[0]
    assert short[1] == pytest.approx(0.78)
    assert long_two_line[1] == pytest.approx(1.08)
    assert long_two_line[1] > short[1]


def test_hierarchical_layout_spaces_boxes_not_centres():
    tree = FamilyTree()
    root = tree.add_person("Root")
    left = tree.add_person("Եղո")
    right = tree.add_person("Ալեքսանդր Հովհաննիսյան")
    tree.add_parent_child(root.pid, left.pid)
    tree.add_parent_child(root.pid, right.pid)

    graph = tree.build_graph()
    positions = hierarchical_layout(graph)
    sizes = compute_node_sizes(graph)

    gap = (positions[right.pid][0] - sizes[right.pid][0] / 2) - (
        positions[left.pid][0] + sizes[left.pid][0] / 2
    )
    assert gap >= MIN_H_GAP - 1e-9
    assert positions[root.pid][1] - positions[left.pid][1] == pytest.approx(
        Y_SPACING
    )


def test_hierarchical_layout_long_armenian_siblings_do_not_overlap():
    tree = FamilyTree()
    parent = tree.add_person("Ալեքսանդր Հովհաննիսյան", "1900")
    names = ["Նուբար", "Շուշան", "Վարդուհի", "Մարգարիտ", "Վաղթաղ"]
    children = [
        tree.add_person(name, str(1930 + index))
        for index, name in enumerate(names)
    ]
    for child in children:
        tree.add_parent_child(parent.pid, child.pid)

    graph = tree.build_graph()
    positions = hierarchical_layout(graph)
    sizes = compute_node_sizes(graph)

    ordered = sorted(children, key=lambda child: positions[child.pid][0])
    for left, right in zip(ordered, ordered[1:]):
        gap = (positions[right.pid][0] - sizes[right.pid][0] / 2) - (
            positions[left.pid][0] + sizes[left.pid][0] / 2
        )
        assert gap >= MIN_H_GAP - 1e-9


# ---------------------------------------------------------------------------
# HTML export
# ---------------------------------------------------------------------------


def test_export_html_escapes_xss_payloads(tmp_path):
    tree = FamilyTree()
    tree.add_person(
        "<script>alert(1)</script>",
        birth_year='<img src=x onerror="alert(2)">',
        death_year="2000 & <b>bad</b>",
        gender="female",
        notes="</td><script>alert(3)</script>",
    )

    output = tmp_path / "tree.html"
    ExportManager.export_html(
        tree,
        make_figure(),
        output,
        title='<script>alert("title")</script>',
    )
    document = output.read_text(encoding="utf-8")

    # The only script tag is the exporter's own viewer code.
    assert document.count("<script>") == 1
    assert "<script>alert(1)</script>" not in document
    assert "<script>alert(3)</script>" not in document
    assert "<img src=x" not in document
    assert "<svg" in document
    assert 'id="tree-svg"' in document
    assert "<title>" in document
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in document
    assert (
        document.count("&lt;script&gt;alert(1)&lt;/script&gt;") >= 2
    )  # SVG tooltip and people table
    assert "&lt;script&gt;alert(&quot;title&quot;)&lt;/script&gt;" in document
    assert "&lt;img src=x onerror=&quot;alert(2)&quot;&gt;" in document
    assert "2000 &amp; &lt;b&gt;bad&lt;/b&gt;" in document
    assert "&lt;/td&gt;&lt;script&gt;alert(3)&lt;/script&gt;" in document
    assert (
        document.count("&lt;/td&gt;&lt;script&gt;alert(3)&lt;/script&gt;") >= 2
    )  # SVG tooltip and people table


def test_export_html_escapes_relationship_names(tmp_path):
    tree = FamilyTree()
    parent = tree.add_person("<b>Parent</b>")
    child = tree.add_person("<script>Child</script>")
    tree.add_parent_child(parent.pid, child.pid)

    output = tmp_path / "relationships.html"
    ExportManager.export_html(tree, make_figure(), output, "Relationships")
    document = output.read_text(encoding="utf-8")

    assert "&lt;b&gt;Parent&lt;/b&gt;" in document
    assert "&lt;script&gt;Child&lt;/script&gt;" in document
    assert document.count("&lt;b&gt;Parent&lt;/b&gt;") >= 2
    assert document.count("&lt;script&gt;Child&lt;/script&gt;") >= 2
    assert document.count("<script>") == 1
    assert "<b>Parent</b>" not in document
    assert "<script>Child</script>" not in document


def test_export_html_is_self_contained(tmp_path):
    tree = build_sample_tree()

    output = tmp_path / "family.html"
    # ``fig`` is accepted for backward compatibility but is ignored.
    ExportManager.export_html(tree, None, output, "Sample Family")
    document = output.read_text(encoding="utf-8")

    assert document.startswith("<!DOCTYPE html>")
    assert 'lang="en"' in document
    assert "<svg" in document
    assert 'id="tree-svg"' in document
    assert 'id="tree-group"' in document
    assert 'id="tree-viewport"' in document
    assert 'id="zoom-in"' in document
    assert 'id="zoom-out"' in document
    assert 'id="fit-view"' in document
    assert 'id="reset-zoom"' in document
    assert "addEventListener(\"wheel\"" in document
    assert 'marker-end="url(#tree-arrow)"' in document
    assert "data:image/png;base64," not in document
    assert "People: 3" in document
    assert "Parent → Child links: 2" in document
    assert "Alice" in document
    assert "Bob" in document
    assert "Carol" in document


def test_exported_svg_uses_dynamic_rect_widths(tmp_path):
    tree = FamilyTree()
    short = tree.add_person("Եղո", "1930")
    long = tree.add_person("Ալեքսանդր Հովհաննիսյան", "1922", "1998")

    graph = tree.build_graph()

    def expected_width(label):
        max_chars = max(len(line) for line in label.split("\n"))
        return max(120, int(max_chars * 10.5 + 36))

    output = tmp_path / "dynamic.html"
    ExportManager.export_html(tree, None, output, "Dynamic Cards")
    document = output.read_text(encoding="utf-8")
    svg = re.search(r"<svg\b.*?</svg>", document, re.DOTALL).group(0)
    rect_widths = sorted(
        float(value)
        for value in re.findall(r"<rect[^>]*? width=\"([\d.]+)\"", svg)
    )

    assert len(rect_widths) == 2
    assert rect_widths[1] > rect_widths[0]
    assert rect_widths[0] == pytest.approx(
        expected_width(graph.nodes[short.pid]["label"]), abs=0.2
    )
    assert rect_widths[1] == pytest.approx(
        expected_width(graph.nodes[long.pid]["label"]), abs=0.2
    )
    assert "font: 700 14px" in document
    assert "font: 12px" in document
    assert "function focusRoot()" in document
    assert "__ROOT_X__" not in document and "__ROOT_Y__" not in document


def test_export_html_has_dual_views_and_search(tmp_path):
    tree = build_sample_tree()

    output = tmp_path / "views.html"
    ExportManager.export_html(tree, None, output, "Dual View")
    document = output.read_text(encoding="utf-8")

    assert 'id="tab-svg"' in document
    assert 'id="tab-explorer"' in document
    assert "Full Tree (SVG)" in document
    assert "Explorer View" in document
    assert 'id="person-search"' in document
    assert "Search person by name..." in document
    assert 'id="zoom-in"' in document
    assert 'id="zoom-out"' in document
    assert 'id="zoom-readout"' in document
    assert 'id="explorer-content"' in document
    assert "var DATA = {" in document
    assert "__TREE_DATA__" not in document
    assert "createElement" in document
    assert "textContent" in document
    assert "innerHTML" not in document


def test_export_html_script_payload_cannot_break_out(tmp_path):
    payload = "</script><script>alert(1)</script>"
    tree = FamilyTree()
    tree.add_person(payload, birth_year="1922", notes=payload)

    output = tmp_path / "breakout.html"
    ExportManager.export_html(tree, None, output, "Breakout")
    document = output.read_text(encoding="utf-8")

    assert payload not in document
    assert "\\u003c/script\\u003e" in document
    assert "\\u003cscript\\u003ealert(1)\\u003c/script\\u003e" in document
    assert "&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in document
    assert document.count("<script>") == 1


def test_export_html_handles_empty_tree(tmp_path):
    tree = FamilyTree()

    output = tmp_path / "empty.html"
    ExportManager.export_html(tree, make_figure(), output, "Empty Tree")
    document = output.read_text(encoding="utf-8")

    assert "<svg" not in document
    assert 'id="tree-viewport"' not in document
    assert "empty-state" in document
    assert "No family members yet" in document
    assert "No people recorded" in document
    assert "No relationships recorded" in document
    assert "data:image/png;base64," not in document
