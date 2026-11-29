"""Tkinter desktop application for building and exporting family trees."""

import json
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from types import SimpleNamespace

import matplotlib

matplotlib.use("TkAgg")

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
from matplotlib.backend_bases import ResizeEvent
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.path import Path

from exporter import ExportManager
from models import (
    COLORS,
    FamilyTree,
    clamp_zoom,
    compute_node_sizes,
    hierarchical_layout,
    zoom_by,
)


DPI = 100
PX_PER_X = 56
PX_PER_Y = 66
CANVAS_PAD_PX = 120
MAX_PX_W = 14000
MAX_PX_H = 8000
MIN_FONT_PT = 5.0
MAX_FONT_PT = 18.0
CARD_ROUNDING = 0.16
CARD_PAD = 0.05


def figure_size(span_x, span_y):
    """Return ``(fig_w, fig_h)`` in inches for a layout span.

    The canvas is sized in pixels at a fixed 100 dpi scale so cards never get
    squished, with a generous pixel cap for very large trees.
    """
    px_w = min(MAX_PX_W, max(1000, int(span_x * PX_PER_X + 2 * CANVAS_PAD_PX)))
    px_h = min(MAX_PX_H, max(650, int(span_y * PX_PER_Y + 2 * CANVAS_PAD_PX)))
    return px_w / DPI, px_h / DPI


def _update_label_fonts(ax, text_items, node_sizes):
    """Fit each label to its box using the axes' current pixel scale.

    Font sizes are recomputed whenever the x/y limits change (i.e. when the
    user zooms with the toolbar), so labels stay large and legible instead of
    being permanently shrunk for the widest tree.
    """
    if not text_items or not node_sizes:
        return

    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    x_span = abs(x1 - x0)
    y_span = abs(y1 - y0)
    if x_span <= 0 or y_span <= 0:
        return

    bbox = ax.get_window_extent()
    if bbox.width <= 0 or bbox.height <= 0:
        return

    px_per_x = bbox.width / x_span
    px_per_y = bbox.height / y_span
    dpi = ax.figure.dpi

    for node, text in text_items.items():
        if node not in node_sizes:
            continue
        width, height = node_sizes[node]
        lines = max(1, text.get_text().count("\n") + 1)
        max_chars = max(
            (len(line) for line in text.get_text().split("\n")), default=1
        )
        max_chars = max(1, max_chars)

        target_h_px = 0.68 * height * px_per_y
        target_w_px = 0.80 * width * px_per_x
        pts_h = target_h_px * 72.0 / dpi / (1.35 * lines)
        pts_w = target_w_px * 72.0 / dpi / (0.55 * max_chars)
        fontsize = max(MIN_FONT_PT, min(MAX_FONT_PT, min(pts_h, pts_w)))
        text.set_fontsize(fontsize)


def _on_limits_changed(ax):
    """Callback wrapper connected to both axes limit changes."""
    _update_label_fonts(
        ax,
        getattr(ax, "_family_label_texts", {}),
        getattr(ax, "_family_node_sizes", {}),
    )


def draw_tree(ft, ax, title="Family Tree"):
    """Draw a clean, card-based hierarchical family tree.

    Returns the horizontal and vertical coordinate span so the caller can size
    the Matplotlib figure for large trees.
    """
    ax.clear()
    if not ft.people:
        ax.text(
            0.5,
            0.5,
            "The family tree is empty\nAdd a member to get started.",
            ha="center",
            va="center",
            fontsize=14,
            color="#888",
        )
        ax.set_facecolor(COLORS["bg"])
        ax.axis("off")
        return 0.0, 0.0

    graph = ft.build_graph()
    positions = hierarchical_layout(graph)
    if not positions:
        return 0.0, 0.0

    sizes = compute_node_sizes(graph)
    x_values = [x for x, _ in positions.values()]
    y_values = [y for _, y in positions.values()]
    x_span = max(x_values) - min(x_values)
    y_span = max(y_values) - min(y_values)
    text_items = {}

    # Rounded person cards, each using its own measured size.
    for node, (x, y) in positions.items():
        data = graph.nodes[node]
        gender = data.get("gender", "male")
        colour = COLORS.get(gender, "#4A90D9")
        label = data.get("label") or data.get("name") or str(node)
        width, height = sizes[node]
        card = mpatches.FancyBboxPatch(
            (x - width / 2, y - height / 2),
            width,
            height,
            boxstyle=f"round,pad={CARD_PAD},rounding_size={CARD_ROUNDING}",
            linewidth=1.8,
            edgecolor="white",
            facecolor=colour,
            zorder=3,
        )
        ax.add_patch(card)
        text_items[node] = ax.text(
            x,
            y,
            label,
            ha="center",
            va="center",
            fontsize=10,
            fontweight="bold",
            color="white",
            linespacing=1.35,
            clip_on=True,
            zorder=4,
        )

    # Orthogonal elbow connectors anchored to each card's individual border.
    for child in graph.nodes():
        parents = list(graph.predecessors(child))
        if not parents:
            continue

        parent = parents[0]
        parent_x, parent_y = positions[parent]
        child_x, child_y = positions[child]
        parent_bottom = parent_y - sizes[parent][1] / 2.0
        child_top = child_y + sizes[child][1] / 2.0
        if parent_bottom <= child_top:
            continue

        mid_y = (parent_bottom + child_top) / 2.0
        path = Path(
            [
                (parent_x, parent_bottom),
                (parent_x, mid_y),
                (child_x, mid_y),
                (child_x, child_top),
            ],
            [Path.MOVETO, Path.LINETO, Path.LINETO, Path.LINETO],
        )
        arrow = mpatches.FancyArrowPatch(
            path=path,
            arrowstyle="-|>",
            mutation_scale=13,
            linewidth=1.5,
            color=COLORS["edge"],
            shrinkA=0,
            shrinkB=0,
            zorder=4,
        )
        ax.add_patch(arrow)

    ax.legend(
        handles=[
            mpatches.Patch(color=COLORS["male"], label="Male"),
            mpatches.Patch(color=COLORS["female"], label="Female"),
            mpatches.Patch(color=COLORS["edge"], label="Parent → Child"),
        ],
        loc="upper right",
        fontsize=8,
        framealpha=0.9,
    )

    # Generous limits keep every card, arrowhead, and label inside the viewport.
    left_edges = [x - sizes[node][0] / 2.0 for node, (x, _) in positions.items()]
    right_edges = [x + sizes[node][0] / 2.0 for node, (x, _) in positions.items()]
    bottom_edges = [y - sizes[node][1] / 2.0 for node, (_, y) in positions.items()]
    top_edges = [y + sizes[node][1] / 2.0 for node, (_, y) in positions.items()]
    box_w = max(right_edges) - min(left_edges)
    box_h = max(top_edges) - min(bottom_edges)
    x_padding = max(0.6, box_w * 0.06)
    y_padding = max(0.5, box_h * 0.08)
    ax._family_label_texts = text_items
    ax._family_node_sizes = sizes
    ax.set_xlim(min(left_edges) - x_padding, max(right_edges) + x_padding)
    ax.set_ylim(min(bottom_edges) - y_padding, max(top_edges) + y_padding)
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_title(title, fontsize=16, fontweight="bold", pad=12, color=COLORS["accent"])
    ax.axis("off")
    ax.set_facecolor(COLORS["bg"])
    _update_label_fonts(ax, text_items, sizes)
    return x_span, y_span


class PersonDialog(tk.Toplevel):
    """Modal dialog for adding or editing a person."""

    def __init__(self, parent, title="Person", person=None):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.grab_set()
        self.result = None
        self.vars = {}

        fields = [
            ("Full name *", "name"),
            ("Birth year", "birth_year"),
            ("Death year", "death_year"),
            ("Notes", "notes"),
        ]
        for row, (text, key) in enumerate(fields):
            tk.Label(self, text=text, anchor="w").grid(
                row=row, column=0, padx=8, pady=4, sticky="w"
            )
            var = tk.StringVar(value=getattr(person, key, "") if person else "")
            tk.Entry(self, textvariable=var, width=32).grid(
                row=row, column=1, padx=8, pady=4
            )
            self.vars[key] = var

        tk.Label(self, text="Gender").grid(
            row=4, column=0, padx=8, pady=4, sticky="w"
        )
        self.gender_var = tk.StringVar(value=person.gender if person else "male")
        gender_frame = tk.Frame(self)
        gender_frame.grid(row=4, column=1, padx=8, pady=4, sticky="w")
        for value, text in (("male", "Male"), ("female", "Female")):
            tk.Radiobutton(
                gender_frame,
                text=text,
                variable=self.gender_var,
                value=value,
            ).pack(side="left", padx=4)

        button_frame = tk.Frame(self)
        button_frame.grid(row=5, column=0, columnspan=2, pady=8)
        tk.Button(
            button_frame,
            text="✔ Save",
            command=self.save,
            bg=COLORS["add"],
            fg="white",
            width=12,
        ).pack(side="left", padx=6)
        tk.Button(
            button_frame,
            text="✖ Cancel",
            command=self.destroy,
            bg=COLORS["del"],
            fg="white",
            width=12,
        ).pack(side="left", padx=6)

    def save(self):
        name = self.vars["name"].get().strip()
        if not name:
            messagebox.showwarning(
                "Invalid input", "Name is required.", parent=self
            )
            return
        self.result = {key: var.get().strip() for key, var in self.vars.items()}
        self.result["gender"] = self.gender_var.get()
        self.destroy()


class RelationDialog(tk.Toplevel):
    """Modal dialog for creating a parent -> child relationship."""

    def __init__(self, parent, people):
        super().__init__(parent)
        self.title("Add parent → child relationship")
        self.resizable(False, False)
        self.grab_set()
        self.result = None

        if len(people) < 2:
            messagebox.showinfo(
                "Not enough people",
                "Add at least two people first.",
                parent=parent,
            )
            self.destroy()
            return

        self._choices = {
            f"{person.pid}: {person.name}": person.pid
            for person in people.values()
        }
        names = list(self._choices)

        tk.Label(self, text="Parent").grid(row=0, column=0, padx=8, pady=5)
        self.parent_cb = ttk.Combobox(
            self, values=names, state="readonly", width=30
        )
        self.parent_cb.grid(row=0, column=1, padx=8, pady=5)
        self.parent_cb.current(0)

        tk.Label(self, text="Child").grid(row=1, column=0, padx=8, pady=5)
        self.child_cb = ttk.Combobox(
            self, values=names, state="readonly", width=30
        )
        self.child_cb.grid(row=1, column=1, padx=8, pady=5)
        self.child_cb.current(1)

        button_frame = tk.Frame(self)
        button_frame.grid(row=2, column=0, columnspan=2, pady=8)
        tk.Button(
            button_frame,
            text="✔ Add",
            command=self.save,
            bg=COLORS["add"],
            fg="white",
            width=13,
        ).pack(side="left", padx=5)
        tk.Button(
            button_frame,
            text="✖ Cancel",
            command=self.destroy,
            bg=COLORS["del"],
            fg="white",
            width=13,
        ).pack(side="left", padx=5)

    def save(self):
        parent_id = self._choices.get(self.parent_cb.get())
        child_id = self._choices.get(self.child_cb.get())
        if parent_id is None or child_id is None:
            messagebox.showwarning(
                "Invalid relationship",
                "Select both a parent and a child.",
                parent=self,
            )
            return
        if parent_id == child_id:
            messagebox.showwarning(
                "Invalid relationship",
                "A person cannot be their own parent.",
                parent=self,
            )
            return
        self.result = (parent_id, child_id)
        self.destroy()


class App(tk.Tk):
    """Main application window."""

    def __init__(self):
        super().__init__()
        self.title("🌳 Family Tree")
        self.geometry("1280x760")
        self.configure(bg=COLORS["bg"])
        self.ft = FamilyTree()
        self.tree_title = tk.StringVar(value="My Family Tree")
        self._list_pids = []
        self.zoom_scale = 1.0
        self._base_fig_w = 10.0
        self._base_fig_h = 6.5
        self.build_ui()
        self.refresh()

    def build_ui(self):
        top = tk.Frame(self, bg=COLORS["accent"], height=52)
        top.pack(fill="x")
        tk.Label(
            top,
            text="🌳 Family Tree",
            font=("Helvetica", 17, "bold"),
            bg=COLORS["accent"],
            fg="white",
        ).pack(side="left", padx=16, pady=10)
        tk.Entry(
            top,
            textvariable=self.tree_title,
            font=("Helvetica", 11),
            width=30,
            relief="flat",
            bg="#3D5166",
            fg="white",
            insertbackground="white",
        ).pack(side="left", padx=8)
        tk.Label(
            top,
            text="(Title)",
            bg=COLORS["accent"],
            fg="#aaa",
            font=("Helvetica", 9),
        ).pack(side="left")

        main = tk.Frame(self, bg=COLORS["bg"])
        main.pack(fill="both", expand=True)
        left = tk.Frame(main, bg=COLORS["panel"], width=260)
        left.pack(side="left", fill="y", padx=(8, 4), pady=8)
        left.pack_propagate(False)
        tk.Label(
            left,
            text="👥 People",
            font=("Helvetica", 12, "bold"),
            bg=COLORS["panel"],
            fg=COLORS["accent"],
        ).pack(pady=(12, 4))

        list_frame = tk.Frame(left, bg=COLORS["panel"])
        list_frame.pack(fill="both", expand=True, padx=8)
        self.listbox = tk.Listbox(
            list_frame,
            selectmode="single",
            font=("Helvetica", 10),
            bg="#FAFAFA",
            selectbackground=COLORS["male"],
            bd=0,
            highlightthickness=1,
        )
        scrollbar = tk.Scrollbar(list_frame, command=self.listbox.yview)
        self.listbox.config(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.listbox.pack(fill="both", expand=True)

        def button(parent, text, command, background, row, column, colspan=1):
            tk.Button(
                parent,
                text=text,
                command=command,
                bg=background,
                fg="white",
                relief="flat",
                font=("Helvetica", 9, "bold"),
                cursor="hand2",
                padx=6,
                pady=4,
            ).grid(
                row=row,
                column=column,
                columnspan=colspan,
                padx=3,
                pady=3,
                sticky="ew",
            )

        button_frame = tk.Frame(left, bg=COLORS["panel"])
        button_frame.pack(pady=6, padx=8, fill="x")
        button_frame.columnconfigure((0, 1), weight=1)
        button(button_frame, "➕ Add", self.add_person, COLORS["add"], 0, 0)
        button(button_frame, "✏️ Edit", self.edit_person, "#F39C12", 0, 1)
        button(button_frame, "🗑 Delete", self.delete_person, COLORS["del"], 1, 0)
        button(button_frame, "🔗 Relation", self.add_relation, "#8E44AD", 1, 1)
        button(
            button_frame,
            "🔗 Remove relation",
            self.delete_relation,
            "#95A5A6",
            2,
            0,
            2,
        )

        self.stats_var = tk.StringVar()
        tk.Label(
            left,
            textvariable=self.stats_var,
            bg=COLORS["panel"],
            fg="#666",
            font=("Helvetica", 8),
        ).pack(pady=4)

        export_frame = tk.LabelFrame(
            left,
            text="📤 Export / JSON",
            bg=COLORS["panel"],
            font=("Helvetica", 9, "bold"),
            fg=COLORS["accent"],
        )
        export_frame.pack(fill="x", padx=8, pady=(0, 6))
        export_frame.columnconfigure((0, 1), weight=1)
        button(export_frame, "HTML", self.export_html, COLORS["exp"], 0, 0)
        button(export_frame, "JSON", self.save_json, "#7F8C8D", 0, 1)
        button(
            export_frame,
            "📂 Open JSON",
            self.load_json,
            "#95A5A6",
            1,
            0,
            2,
        )

        right = tk.Frame(main, bg=COLORS["bg"])
        right.pack(side="left", fill="both", expand=True, padx=(4, 8), pady=8)
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)

        # Dedicated zoom bar above the scrollable tree canvas.
        zoom_bar = tk.Frame(right, bg=COLORS["panel"])
        zoom_bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        tk.Label(
            zoom_bar,
            text="Zoom",
            bg=COLORS["panel"],
            fg=COLORS["accent"],
            font=("Helvetica", 9, "bold"),
        ).pack(side="left", padx=(6, 4))
        for text, command in (
            ("+", self.zoom_in),
            ("−", self.zoom_out),
            ("100%", self.zoom_reset),
            ("Fit", self.zoom_fit),
        ):
            tk.Button(
                zoom_bar,
                text=text,
                command=command,
                bg="#ECF1F5",
                fg=COLORS["accent"],
                relief="flat",
                font=("Helvetica", 9, "bold"),
                width=5 if len(text) < 3 else 6,
                cursor="hand2",
            ).pack(side="left", padx=2, pady=3)
        self.zoom_var = tk.StringVar(value="100%")
        tk.Label(
            zoom_bar,
            textvariable=self.zoom_var,
            bg=COLORS["panel"],
            fg=COLORS["accent"],
            font=("Helvetica", 9, "bold"),
            width=7,
        ).pack(side="left", padx=6)

        # A scrollable canvas keeps large trees at their natural pixel size
        # instead of shrinking every card to fit the window.
        self.scroll_canvas = tk.Canvas(
            right, bg=COLORS["bg"], highlightthickness=0, bd=0
        )
        self.scroll_canvas.grid(row=1, column=0, sticky="nsew")
        horizontal = tk.Scrollbar(
            right, orient="horizontal", command=self.scroll_canvas.xview
        )
        horizontal.grid(row=2, column=0, sticky="ew")
        vertical = tk.Scrollbar(
            right, orient="vertical", command=self.scroll_canvas.yview
        )
        vertical.grid(row=1, column=1, sticky="ns")
        self.scroll_canvas.configure(
            xscrollcommand=horizontal.set,
            yscrollcommand=vertical.set,
        )

        self.fig, self.ax = plt.subplots(
            figsize=(10, 6.5), facecolor=COLORS["bg"]
        )
        self.ax.callbacks.connect("xlim_changed", _on_limits_changed)
        self.ax.callbacks.connect("ylim_changed", _on_limits_changed)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.scroll_canvas)
        self.canvas_widget = self.canvas.get_tk_widget()
        self._canvas_window_id = self.scroll_canvas.create_window(
            (0, 0), window=self.canvas_widget, anchor="nw"
        )
        self.canvas_widget.bind("<Configure>", self._update_scroll_region)
        self.scroll_canvas.bind("<Configure>", self._update_scroll_region)

        toolbar_frame = tk.Frame(right, bg=COLORS["bg"])
        toolbar_frame.grid(row=3, column=0, columnspan=2, sticky="ew")
        toolbar = NavigationToolbar2Tk(self.canvas, toolbar_frame)
        toolbar.update()

        for widget in (self.scroll_canvas, self.canvas_widget):
            widget.bind("<MouseWheel>", self._scroll_vertical)
            widget.bind("<Shift-MouseWheel>", self._scroll_horizontal)
            widget.bind("<Button-4>", self._scroll_vertical)
            widget.bind("<Button-5>", self._scroll_vertical)
            widget.bind("<Shift-Button-4>", self._scroll_horizontal)
            widget.bind("<Shift-Button-5>", self._scroll_horizontal)
            widget.bind("<Control-MouseWheel>", self._ctrl_zoom_wheel)
            widget.bind("<Control-Button-4>", self._ctrl_zoom_wheel)
            widget.bind("<Control-Button-5>", self._ctrl_zoom_wheel)

        for shortcut, handler in (
            ("<Control-plus>", self.zoom_in),
            ("<Control-equal>", self.zoom_in),
            ("<Control-KP_Add>", self.zoom_in),
            ("<Control-minus>", self.zoom_out),
            ("<Control-KP_Subtract>", self.zoom_out),
            ("<Control-0>", self.zoom_reset),
            ("<Control-KP_0>", self.zoom_reset),
        ):
            self.bind(shortcut, lambda _event, action=handler: action())

    def _update_scroll_region(self, _event=None):
        """Keep the scrollable area matched to the embedded figure."""
        width = getattr(self, "_figure_width_px", None)
        height = getattr(self, "_figure_height_px", None)
        region = (
            (0, 0, width, height)
            if width and height
            else self.scroll_canvas.bbox("all")
        )
        if region:
            self.scroll_canvas.configure(scrollregion=region)

    def _scroll_vertical(self, event):
        if getattr(event, "state", 0) & 0x0004:  # Ctrl is for zooming.
            return
        scrolling_up = (
            getattr(event, "delta", 0) > 0 or getattr(event, "num", None) == 4
        )
        self.scroll_canvas.yview_scroll(-1 if scrolling_up else 1, "units")

    def _scroll_horizontal(self, event):
        if getattr(event, "state", 0) & 0x0004:  # Ctrl is for zooming.
            return
        scrolling_up = (
            getattr(event, "delta", 0) > 0 or getattr(event, "num", None) == 4
        )
        self.scroll_canvas.xview_scroll(-1 if scrolling_up else 1, "units")

    def _ctrl_zoom_wheel(self, event):
        delta = getattr(event, "delta", 0)
        button = getattr(event, "num", None)
        zoom_in = delta > 0 or button == 4
        self.set_zoom(zoom_by(self.zoom_scale, 1.25 if zoom_in else 1 / 1.25))

    def _update_zoom_label(self):
        self.zoom_var.set(f"{int(round(self.zoom_scale * 100))}%")

    def zoom_in(self):
        self.set_zoom(zoom_by(self.zoom_scale, 1.25))

    def zoom_out(self):
        self.set_zoom(zoom_by(self.zoom_scale, 1 / 1.25))

    def zoom_reset(self):
        self.set_zoom(1.0)

    def zoom_fit(self):
        view_w = max(1, self.scroll_canvas.winfo_width())
        view_h = max(1, self.scroll_canvas.winfo_height())
        base_px_w = int(self._base_fig_w * self.fig.dpi)
        base_px_h = int(self._base_fig_h * self.fig.dpi)
        scale = min(view_w / base_px_w, view_h / base_px_h)
        self.set_zoom(scale)
        self.scroll_canvas.xview_moveto(0.0)
        self.scroll_canvas.yview_moveto(0.0)

    def set_zoom(self, scale):
        """Apply a clamped zoom factor while preserving the viewed region."""
        target = clamp_zoom(scale)
        if abs(target - self.zoom_scale) < 1e-6:
            self._update_zoom_label()
            return
        self.zoom_scale = target
        self._apply_figure_geometry()

    def _apply_figure_geometry(self, recentre=False):
        """Resize figure/widget to the current zoom and redraw everything."""
        old_x = self.scroll_canvas.xview()[0]
        old_y = self.scroll_canvas.yview()[0]

        fig_w = self._base_fig_w * self.zoom_scale
        fig_h = self._base_fig_h * self.zoom_scale
        self.fig.set_size_inches(fig_w, fig_h, forward=False)
        self.fig.subplots_adjust(left=0.02, right=0.98, top=0.92, bottom=0.03)

        dpi = self.fig.dpi
        px_w = int(fig_w * dpi)
        px_h = int(fig_h * dpi)
        self._figure_width_px = px_w
        self._figure_height_px = px_h
        self.canvas_widget.configure(width=px_w, height=px_h)
        self.scroll_canvas.itemconfigure(
            self._canvas_window_id, width=px_w, height=px_h
        )

        self.scroll_canvas.update_idletasks()
        self.scroll_canvas.configure(scrollregion=(0, 0, px_w, px_h))
        self.canvas.resize(SimpleNamespace(width=px_w, height=px_h))
        self.canvas.callbacks.process(
            "resize_event", ResizeEvent("resize_event", self.canvas)
        )
        _update_label_fonts(
            self.ax,
            getattr(self.ax, "_family_label_texts", {}),
            getattr(self.ax, "_family_node_sizes", {}),
        )
        self.canvas.draw()

        if recentre:
            view_w = self.scroll_canvas.winfo_width()
            if px_w > view_w:
                self.scroll_canvas.xview_moveto(
                    max(0.0, (px_w - view_w) / (2.0 * px_w))
                )
            self.scroll_canvas.yview_moveto(0.0)
        else:
            self.scroll_canvas.xview_moveto(old_x)
            self.scroll_canvas.yview_moveto(old_y)
        self._update_zoom_label()

    def refresh(self):
        self.listbox.delete(0, "end")
        self._list_pids = []
        for person in self.ft.people.values():
            icon = "👨" if person.gender == "male" else "👩"
            year = f" ({person.birth_year})" if person.birth_year else ""
            self.listbox.insert("end", f"{icon} {person.pid}. {person.name}{year}")
            self._list_pids.append(person.pid)

        span_x, span_y = draw_tree(self.ft, self.ax, self.tree_title.get())

        # Cache the 100% size, then apply the current zoom factor.
        self._base_fig_w, self._base_fig_h = figure_size(span_x, span_y)
        self._apply_figure_geometry(recentre=True)

        self.stats_var.set(
            f"People: {len(self.ft.people)} | "
            f"Parent → Child links: {len(self.ft.parent_edges)}"
        )

    def selected_pid(self):
        selection = self.listbox.curselection()
        if not selection:
            messagebox.showinfo("No selection", "Please select a person.")
            return None
        index = selection[0]
        if index >= len(self._list_pids):
            return None
        return self._list_pids[index]

    def add_person(self):
        dialog = PersonDialog(self, "Add person")
        self.wait_window(dialog)
        if dialog.result:
            self.ft.add_person(**dialog.result)
            self.refresh()

    def edit_person(self):
        pid = self.selected_pid()
        if pid is None:
            return
        person = self.ft.people[pid]
        dialog = PersonDialog(self, "Edit person", person)
        self.wait_window(dialog)
        if dialog.result:
            for key, value in dialog.result.items():
                setattr(person, key, value)
            self.refresh()

    def delete_person(self):
        pid = self.selected_pid()
        if pid is None:
            return
        if messagebox.askyesno(
            "Confirm deletion",
            f'Delete "{self.ft.people[pid].name}"?',
        ):
            self.ft.remove_person(pid)
            self.refresh()

    def add_relation(self):
        dialog = RelationDialog(self, self.ft.people)
        self.wait_window(dialog)
        if not dialog.result:
            return
        try:
            self.ft.add_parent_child(*dialog.result)
        except ValueError as error:
            messagebox.showwarning("Invalid relationship", str(error))
            return
        self.refresh()

    def delete_relation(self):
        if not self.ft.parent_edges:
            messagebox.showinfo("No relationships", "There are no relationships to remove.")
            return
        window = tk.Toplevel(self)
        window.title("Remove relationship")
        window.grab_set()
        relationships = [
            (
                parent_id,
                child_id,
                f"{self.ft.people[parent_id].name} → {self.ft.people[child_id].name}",
            )
            for parent_id, child_id in self.ft.parent_edges
            if parent_id in self.ft.people and child_id in self.ft.people
        ]
        listbox = tk.Listbox(
            window,
            width=48,
            height=min(len(relationships) + 2, 12),
            font=("Helvetica", 10),
        )
        listbox.pack(padx=12, pady=8)
        for relationship in relationships:
            listbox.insert("end", relationship[2])

        def do_delete():
            selection = listbox.curselection()
            if selection:
                parent_id, child_id, _ = relationships[selection[0]]
                self.ft.remove_parent_child(parent_id, child_id)
                window.destroy()
                self.refresh()

        tk.Button(
            window,
            text="🗑 Remove",
            command=do_delete,
            bg=COLORS["del"],
            fg="white",
        ).pack(pady=(0, 8))

    def export_html(self):
        if not self.ft.people:
            messagebox.showwarning(
                "Empty family tree", "The family tree is empty."
            )
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".html",
            filetypes=[("HTML files", "*.html"), ("All files", "*.*")],
            initialfile="family_tree.html",
        )
        if not path:
            return
        try:
            ExportManager.export_html(
                self.ft,
                self.fig,
                path,
                self.tree_title.get().strip() or "Family Tree",
            )
            messagebox.showinfo("Export complete", f"Saved to:\n{path}")
        except Exception as error:
            messagebox.showerror("Export failed", str(error))

    def save_json(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            initialfile="family_tree.json",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(self.ft.to_dict(), handle, ensure_ascii=False, indent=2)
            messagebox.showinfo("Save complete", f"Saved to:\n{path}")
        except OSError as error:
            messagebox.showerror("Save failed", str(error))

    def load_json(self):
        path = filedialog.askopenfilename(
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as handle:
                self.ft.load_dict(json.load(handle))
            self.refresh()
            messagebox.showinfo("Load complete", "The JSON file was loaded.")
        except (OSError, ValueError) as error:
            messagebox.showerror("Load failed", str(error))


if __name__ == "__main__":
    App().mainloop()
