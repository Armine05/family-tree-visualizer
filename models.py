"""Core data model and layout utilities for the family tree application.

The family tree is a strict single-parent forest: every person has at most one
parent, and edges point from a parent to a child. All structural validation
lives in this module so the GUI and exporters can rely on a consistent model.
"""

from collections import deque

import networkx as nx


COLORS = {
    "male": "#4A90D9",
    "female": "#E0607E",
    "edge": "#2C3E50",
    "bg": "#F5F5F0",
    "panel": "#FFFFFF",
    "accent": "#2C3E50",
    "add": "#27AE60",
    "del": "#E74C3C",
    "exp": "#2980B9",
}

MIN_H_GAP = 0.65
ROOT_GAP = 1.4
Y_SPACING = 2.2

MIN_ZOOM_SCALE = 0.25
MAX_ZOOM_SCALE = 3.0
ZOOM_STEP = 1.25


def clamp_zoom(scale):
    """Clamp a zoom factor to the supported range."""
    return max(MIN_ZOOM_SCALE, min(MAX_ZOOM_SCALE, float(scale)))


def zoom_by(scale, factor=ZOOM_STEP):
    """Return ``scale`` multiplied by ``factor``, clamped to the zoom range."""
    return clamp_zoom(float(scale) * float(factor))


def _coerce_pid(value):
    """Return a validated integer person id from possibly untrusted input."""
    if isinstance(value, bool):
        raise ValueError("Person ids must be integers.")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text and text.lstrip("+-").isdigit():
            return int(text)
    raise ValueError(f"Invalid person id: {value!r}")


class Person:
    """A single member of a family tree."""

    def __init__(
        self,
        pid,
        name,
        birth_year="",
        death_year="",
        gender="male",
        notes="",
    ):
        self.pid = pid
        self.name = name
        self.birth_year = birth_year
        self.death_year = death_year
        self.gender = gender if gender in ("male", "female") else "male"
        self.notes = notes

    def label(self):
        """Return the display label used on graph nodes."""
        years = ""
        if self.birth_year:
            years = f"\n({self.birth_year}" + (
                f"–{self.death_year}" if self.death_year else ""
            ) + ")"
        return self.name + years

    def to_dict(self):
        """Return a JSON-serialisable representation of the person."""
        return self.__dict__.copy()

    @staticmethod
    def from_dict(data):
        """Build a Person from a dictionary, raising ValueError if invalid."""
        if not isinstance(data, dict):
            raise ValueError("Person record must be a JSON object.")
        if "pid" not in data or "name" not in data:
            raise ValueError("Person record requires 'pid' and 'name'.")

        pid = _coerce_pid(data["pid"])
        name = data["name"]
        if not isinstance(name, str):
            raise ValueError("Person name must be a string.")

        def text_field(key):
            value = data.get(key, "")
            return "" if value is None else str(value)

        gender = data.get("gender", "male")
        if gender not in ("male", "female"):
            gender = "male"

        return Person(
            pid,
            name,
            text_field("birth_year"),
            text_field("death_year"),
            gender,
            text_field("notes"),
        )


class FamilyTree:
    """A collection of people and parent -> child relationships.

    The relationships form a strict single-parent forest: each person has at
    most one parent. ``add_parent_child`` validates every prospective edge, and
    ``load_dict`` defensively skips bad edges from untrusted JSON input.
    """

    def __init__(self):
        self.people = {}
        self.parent_edges = []
        self._next_id = 1

    def add_person(
        self,
        name,
        birth_year="",
        death_year="",
        gender="male",
        notes="",
    ):
        """Add a person and return the new Person instance."""
        person = Person(
            self._next_id,
            name,
            birth_year,
            death_year,
            gender,
            notes,
        )
        self.people[person.pid] = person
        self._next_id += 1
        return person

    def remove_person(self, pid):
        """Remove a person and every edge that references them."""
        if pid not in self.people:
            return
        del self.people[pid]
        self.parent_edges = [
            (parent, child)
            for parent, child in self.parent_edges
            if parent != pid and child != pid
        ]

    def creates_cycle(self, parent_id, child_id):
        """Return True if adding parent_id -> child_id would create a cycle.

        The check is a breadth-first search that starts at the prospective
        child and follows existing parent -> child edges. If the prospective
        parent is reachable from the child, the new edge would close a cycle.
        The traversal is O(V + E).
        """
        if parent_id == child_id:
            return True

        adjacency = {}
        for source, target in self.parent_edges:
            adjacency.setdefault(source, []).append(target)

        queue = deque([child_id])
        visited = {child_id}
        while queue:
            node = queue.popleft()
            if node == parent_id:
                return True
            for neighbour in adjacency.get(node, ()):
                if neighbour not in visited:
                    visited.add(neighbour)
                    queue.append(neighbour)
        return False

    def add_parent_child(self, parent_id, child_id):
        """Add a parent -> child edge after enforcing the tree invariant.

        Every person may have at most one parent. Raises ValueError for missing
        people, self-loops, duplicate edges, children that already have a
        parent, or edges that would introduce an indirect cycle.
        """
        try:
            parent_exists = parent_id in self.people
            child_exists = child_id in self.people
        except TypeError:
            raise ValueError("Parent and child ids must be valid person ids.") from None
        if not parent_exists:
            raise ValueError(f"Parent with id {parent_id!r} does not exist.")
        if not child_exists:
            raise ValueError(f"Child with id {child_id!r} does not exist.")
        if parent_id == child_id:
            raise ValueError("A person cannot be their own parent (self-loop).")
        if (parent_id, child_id) in self.parent_edges:
            raise ValueError(
                "This parent-child relationship already exists (duplicate edge)."
            )
        if any(child == child_id for _, child in self.parent_edges):
            raise ValueError("This person already has a parent.")
        if self.creates_cycle(parent_id, child_id):
            raise ValueError("Adding this relationship would create a cycle.")

        self.parent_edges.append((parent_id, child_id))

    def remove_parent_child(self, parent_id, child_id):
        """Remove an existing parent -> child edge, if present."""
        edge = (parent_id, child_id)
        if edge in self.parent_edges:
            self.parent_edges.remove(edge)

    def build_graph(self):
        """Return a NetworkX DiGraph containing the current tree.

        Node attributes include the display label and the raw person fields
        needed by the layout and renderer (name, birth/death years, gender).
        """
        graph = nx.DiGraph()
        for pid, person in self.people.items():
            graph.add_node(
                pid,
                label=person.label(),
                name=person.name,
                birth_year=person.birth_year,
                death_year=person.death_year,
                gender=person.gender,
            )
        graph.add_edges_from(
            (parent, child)
            for parent, child in self.parent_edges
            if parent in self.people and child in self.people
        )
        return graph

    def to_dict(self):
        """Return a JSON-serialisable representation of the tree."""
        return {
            "people": [person.to_dict() for person in self.people.values()],
            "parent_edges": list(self.parent_edges),
            "next_id": self._next_id,
        }

    def load_dict(self, data):
        """Load a tree from a dictionary, skipping unsafe relationships.

        Invalid person records are ignored. Invalid, duplicate, self-referencing,
        second-parent, or cycle-creating edges are skipped instead of corrupting
        the strict single-parent forest.
        """
        if not isinstance(data, dict):
            raise ValueError("Family tree data must be a JSON object.")

        self.people = {}
        self.parent_edges = []

        raw_people = data.get("people", [])
        if not isinstance(raw_people, list):
            raw_people = []

        for item in raw_people:
            try:
                person = Person.from_dict(item)
            except (KeyError, TypeError, ValueError):
                continue
            if person.pid in self.people:
                continue
            self.people[person.pid] = person

        max_pid = max(self.people, default=0)
        try:
            next_id = int(data.get("next_id", max_pid + 1))
        except (TypeError, ValueError):
            next_id = max_pid + 1
        self._next_id = max(next_id, max_pid + 1)

        raw_edges = data.get("parent_edges", [])
        if not isinstance(raw_edges, list):
            raw_edges = []

        for edge in raw_edges:
            if not isinstance(edge, (list, tuple)) or len(edge) != 2:
                continue
            try:
                self.add_parent_child(edge[0], edge[1])
            except (TypeError, ValueError):
                continue


def _valid_birth_year(value):
    """Return an integer birth year, or None when the value is not numeric."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text and text.lstrip("+-").isdigit():
            return int(text)
    return None


def _birth_sort_key(value):
    """Sort key placing valid years first, missing or invalid years last."""
    year = _valid_birth_year(value)
    return (1, 0) if year is None else (0, year)


def _node_id_sort_key(node):
    """Stable sort key for integer person ids and fallback node labels."""
    if isinstance(node, int) and not isinstance(node, bool):
        return (0, node)
    return (1, str(node))


def estimate_node_size(label):
    """Estimate a node card's ``(width, height)`` in layout data units.

    The per-character allowance is deliberately generous so wide Unicode
    scripts such as Armenian fit, and two-line labels (name plus years) get a
    taller box.
    """
    lines = str(label).split("\n")
    max_chars = max((len(line) for line in lines), default=0)
    num_lines = len(lines)

    char_w = 0.24
    pad_x = 0.9
    width = max(2.2, max_chars * char_w + pad_x)
    height = 0.48 + 0.30 * num_lines
    return width, height


def compute_node_sizes(graph):
    """Return ``{node: (width, height)}`` using each node's display label."""
    sizes = {}
    for node in graph.nodes():
        data = graph.nodes[node]
        label = data.get("label") or data.get("name") or str(node)
        sizes[node] = estimate_node_size(label)
    return sizes


def hierarchical_layout(graph, x_spacing=None, y_spacing=Y_SPACING):
    """Compute a width-aware tidy layout for a strict single-parent forest.

    ``x_spacing`` is accepted for backward compatibility but ignored: horizontal
    placement now comes from each node's measured card width. Roots are ordered
    by earliest valid birth year, largest descendant count, then pid; children
    are ordered by birth year then pid.

    Subtree widths are computed bottom-up from the real node boxes:
    ``max(node_width, sum(child_widths) + MIN_H_GAP * (children - 1))``. Children
    are packed with ``MIN_H_GAP`` between boxes and each parent is centred over
    the midpoint of its children. Separate root trees get ``ROOT_GAP`` extra
    space. The finished drawing is centred around ``x = 0``.

    Returns ``{node: (x, y)}``.
    """
    del x_spacing  # Kept only for API compatibility.

    if graph.number_of_nodes() == 0:
        return {}

    nodes = list(graph.nodes())

    # Longest-path generation assignment. With the strict single-parent
    # invariant this is each node's depth below its root.
    indegree = {node: 0 for node in nodes}
    for _, child in graph.edges():
        indegree[child] += 1

    level = {node: 0 for node in nodes}
    queue = deque(node for node in nodes if indegree[node] == 0)
    topo_order = []

    while queue:
        node = queue.popleft()
        topo_order.append(node)
        for child in graph.successors(node):
            level[child] = max(level[child], level[node] + 1)
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)

    # Defensive fallback for cyclic input: keep the layout finite.
    if len(topo_order) < len(nodes):
        fallback_level = max(level.values(), default=-1) + 1
        for node in nodes:
            if indegree[node] > 0:
                level[node] = fallback_level

    # Descendant counts break root-order ties.
    descendants = {node: set() for node in nodes}
    for node in reversed(topo_order):
        for child in graph.successors(node):
            descendants[node].add(child)
            descendants[node].update(descendants[child])

    def birth_key(node):
        return _birth_sort_key(graph.nodes[node].get("birth_year", ""))

    def root_key(node):
        return (
            birth_key(node),
            -len(descendants[node]),
            _node_id_sort_key(node),
        )

    def child_key(node):
        return (birth_key(node), _node_id_sort_key(node))

    roots = [node for node in nodes if graph.in_degree(node) == 0]
    roots.sort(key=root_key)

    ordered_children = {
        node: sorted(graph.successors(node), key=child_key)
        for node in nodes
    }
    sizes = compute_node_sizes(graph)

    positions = {}
    cursor = 0.0

    def layout_subtree(node):
        """Place one subtree and return ``(subtree_width, node_ids)``."""
        nonlocal cursor

        start_x = cursor
        children = ordered_children[node]
        subtree_nodes = []

        for index, child in enumerate(children):
            _, descendants_of_child = layout_subtree(child)
            subtree_nodes.extend(descendants_of_child)
            if index < len(children) - 1:
                cursor += MIN_H_GAP

        children_span = cursor - start_x
        node_w = sizes[node][0]

        if children:
            centres = [positions[child][0] for child in children]
            midpoint = (centres[0] + centres[-1]) / 2.0
            half_w = node_w / 2.0
            extra_left = max(0.0, start_x + half_w - midpoint)
            extra_right = max(
                0.0, (midpoint + half_w) - (start_x + children_span)
            )
            if extra_left:
                for descendant in subtree_nodes:
                    dx, dy = positions[descendant]
                    positions[descendant] = (dx + extra_left, dy)
                midpoint += extra_left
            parent_x = midpoint
            width = max(node_w, children_span + extra_left + extra_right)
        else:
            parent_x = start_x + node_w / 2.0
            width = node_w

        positions[node] = (parent_x, -level[node] * y_spacing)
        cursor = start_x + width
        subtree_nodes.append(node)
        return width, subtree_nodes

    for index, root in enumerate(roots):
        layout_subtree(root)
        if index < len(roots) - 1:
            cursor += ROOT_GAP  # extra gap between separate root trees

    if not positions:
        return {}

    left_edge = min(x - sizes[node][0] / 2.0 for node, (x, _) in positions.items())
    right_edge = max(x + sizes[node][0] / 2.0 for node, (x, _) in positions.items())
    centre = (left_edge + right_edge) / 2.0
    for node, (x, y) in positions.items():
        positions[node] = (x - centre, y)

    return positions
