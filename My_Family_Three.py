"""Պարզեցված տոհմածառի ծրագիր․ HTML/JSON, ծնող→երեխա կապ, արական/իգական սեռ։"""

import base64, json, os, tempfile
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import networkx as nx
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

COLORS = {
    "male":"#4A90D9", "female":"#E0607E", "edge":"#2C3E50",
    "bg":"#F5F5F0", "panel":"#FFFFFF", "accent":"#2C3E50",
    "add":"#27AE60", "del":"#E74C3C", "exp":"#2980B9"
}

class Person:
    def __init__(self, pid, name, birth_year="", death_year="", gender="male", notes=""):
        self.pid = pid
        self.name = name
        self.birth_year = birth_year
        self.death_year = death_year
        self.gender = gender if gender in ("male", "female") else "male"
        self.notes = notes

    def label(self):
        years = ""
        if self.birth_year:
            years = f"\n({self.birth_year}" + (f"–{self.death_year}" if self.death_year else "") + ")"
        return self.name + years

    def to_dict(self):
        return self.__dict__.copy()

    @staticmethod
    def from_dict(d):
        return Person(d["pid"], d["name"], d.get("birth_year", ""),
                      d.get("death_year", ""), d.get("gender", "male"), d.get("notes", ""))

class FamilyTree:
    def __init__(self):
        self.people = {}
        self.parent_edges = []
        self._next_id = 1

    def add_person(self, name, birth_year="", death_year="", gender="male", notes=""):
        p = Person(self._next_id, name, birth_year, death_year, gender, notes)
        self.people[p.pid] = p
        self._next_id += 1
        return p

    def remove_person(self, pid):
        if pid in self.people:
            del self.people[pid]
            self.parent_edges = [(a, b) for a, b in self.parent_edges if a != pid and b != pid]

    def add_parent_child(self, parent_id, child_id):
        edge = (parent_id, child_id)
        if parent_id != child_id and parent_id in self.people and child_id in self.people and edge not in self.parent_edges:
            self.parent_edges.append(edge)

    def remove_parent_child(self, parent_id, child_id):
        if (parent_id, child_id) in self.parent_edges:
            self.parent_edges.remove((parent_id, child_id))

    def build_graph(self):
        G = nx.DiGraph()
        for pid, p in self.people.items():
            G.add_node(pid, label=p.label(), gender=p.gender)
        G.add_edges_from(self.parent_edges)
        return G

    def to_dict(self):
        return {
            "people": [p.to_dict() for p in self.people.values()],
            "parent_edges": self.parent_edges,
            "next_id": self._next_id
        }

    def load_dict(self, d):
        self.people = {}
        for item in d.get("people", []):
            p = Person.from_dict(item)
            self.people[p.pid] = p
        self.parent_edges = [tuple(e) for e in d.get("parent_edges", [])
                             if len(e) == 2 and e[0] in self.people and e[1] in self.people and e[0] != e[1]]
        self._next_id = d.get("next_id", max(self.people.keys(), default=0) + 1)

# ── Գրաֆի դասավորություն ───────────────────────────────────────────────────
def hierarchical_layout(G):
    children = {n: [] for n in G.nodes()}
    parents = {n: [] for n in G.nodes()}
    for a, b in G.edges():
        children[a].append(b)
        parents[b].append(a)

    roots = [n for n in G.nodes() if not parents[n]] or list(G.nodes())[:1]
    levels, visited = {}, set()

    def dfs(node, depth):
        if node in visited:
            return
        visited.add(node)
        levels[node] = depth
        for child in children[node]:
            dfs(child, depth + 1)

    for root in roots:
        dfs(root, 0)
    for node in G.nodes():
        levels.setdefault(node, 0)

    by_level = {}
    for node, level in levels.items():
        by_level.setdefault(level, []).append(node)

    pos = {}
    for level, nodes in by_level.items():
        for i, node in enumerate(nodes):
            pos[node] = (i * 2.5 - len(nodes) * 1.25, -level * 2)
    return pos


def draw_tree(ft, ax, title="Տոհմածառ"):
    ax.clear()
    if not ft.people:
        ax.text(0.5, 0.5, "Տոհմածառը դատարկ է\nԱվելացրեք անդամ →",
                ha="center", va="center", fontsize=14, color="#888")
        ax.axis("off")
        return

    G, pos = ft.build_graph(), None
    pos = hierarchical_layout(G)
    nx.draw_networkx_edges(G, pos, ax=ax, edge_color=COLORS["edge"], arrows=True,
                           arrowstyle="-|>", arrowsize=18, width=1.8,
                           connectionstyle="arc3,rad=0.05")
    for gender in ("male", "female"):
        nodes = [n for n, d in G.nodes(data=True) if d["gender"] == gender]
        nx.draw_networkx_nodes(G, pos, nodelist=nodes, ax=ax, node_color=COLORS[gender],
                               node_size=2200, alpha=0.92, linewidths=2, edgecolors="white")
    nx.draw_networkx_labels(G, pos, {n: d["label"] for n, d in G.nodes(data=True)},
                            ax=ax, font_size=8, font_color="white", font_weight="bold")
    ax.legend(handles=[
        mpatches.Patch(color=COLORS["male"], label="Արական"),
        mpatches.Patch(color=COLORS["female"], label="Իգական"),
        mpatches.Patch(color=COLORS["edge"], label="Ծնող → Երեխա")],
        loc="upper right", fontsize=8, framealpha=0.9)
    ax.set_title(title, fontsize=16, fontweight="bold", pad=12, color=COLORS["accent"])
    ax.axis("off")
    ax.set_facecolor(COLORS["bg"])

class PersonDialog(tk.Toplevel):
    def __init__(self, parent, title="Անդամ", person=None):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.grab_set()
        self.result = None
        self.vars = {}
        fields = [("Անուն Ազգանուն *", "name"), ("Ծննդյան տարի", "birth_year"),
                  ("Մահվան տարի", "death_year"), ("Նշումներ", "notes")]
        for row, (text, key) in enumerate(fields):
            tk.Label(self, text=text, anchor="w").grid(row=row, column=0, padx=8, pady=4, sticky="w")
            var = tk.StringVar(value=getattr(person, key, "") if person else "")
            tk.Entry(self, textvariable=var, width=32).grid(row=row, column=1, padx=8, pady=4)
            self.vars[key] = var

        tk.Label(self, text="Սեռ").grid(row=4, column=0, padx=8, pady=4, sticky="w")
        self.gender_var = tk.StringVar(value=person.gender if person else "male")
        gf = tk.Frame(self)
        gf.grid(row=4, column=1, padx=8, pady=4, sticky="w")
        for val, text in [("male", "Արական"), ("female", "Իգական")]:
            tk.Radiobutton(gf, text=text, variable=self.gender_var, value=val).pack(side="left", padx=4)

        bf = tk.Frame(self)
        bf.grid(row=5, column=0, columnspan=2, pady=8)
        tk.Button(bf, text="✔ Պահել", command=self.save, bg=COLORS["add"], fg="white", width=12).pack(side="left", padx=6)
        tk.Button(bf, text="✖ Չեղ.", command=self.destroy, bg=COLORS["del"], fg="white", width=12).pack(side="left", padx=6)

    def save(self):
        name = self.vars["name"].get().strip()
        if not name:
            messagebox.showwarning("Սխալ", "Անունը պարտադիր է։", parent=self)
            return
        self.result = {k: v.get().strip() for k, v in self.vars.items()}
        self.result["gender"] = self.gender_var.get()
        self.destroy()

class RelationDialog(tk.Toplevel):
    def __init__(self, parent, people):
        super().__init__(parent)
        self.title("Ավելացնել ծնող → երեխա կապ")
        self.resizable(False, False)
        self.grab_set()
        self.result = None
        names = [f"{p.pid}: {p.name}" for p in people.values()]
        if len(names) < 2:
            messagebox.showinfo("Տեղեկացում", "Նախ ավելացրեք առնվազն 2 անդամ։", parent=parent)
            self.destroy()
            return

        tk.Label(self, text="Ծնող").grid(row=0, column=0, padx=8, pady=5)
        self.parent_cb = ttk.Combobox(self, values=names, state="readonly", width=30)
        self.parent_cb.grid(row=0, column=1, padx=8, pady=5)
        self.parent_cb.current(0)
        tk.Label(self, text="Երեխա").grid(row=1, column=0, padx=8, pady=5)
        self.child_cb = ttk.Combobox(self, values=names, state="readonly", width=30)
        self.child_cb.grid(row=1, column=1, padx=8, pady=5)
        self.child_cb.current(1)

        bf = tk.Frame(self)
        bf.grid(row=2, column=0, columnspan=2, pady=8)
        tk.Button(bf, text="✔ Ավելացնել", command=self.save, bg=COLORS["add"], fg="white", width=13).pack(side="left", padx=5)
        tk.Button(bf, text="✖ Չեղ.", command=self.destroy, bg=COLORS["del"], fg="white", width=13).pack(side="left", padx=5)

    def save(self):
        pid = lambda s: int(s.split(":")[0])
        parent_id, child_id = pid(self.parent_cb.get()), pid(self.child_cb.get())
        if parent_id == child_id:
            messagebox.showwarning("Սխալ", "Նույն անձը չի կարող լինել իր ծնողը։", parent=self)
            return
        self.result = (parent_id, child_id)
        self.destroy()

class ExportManager:
    @staticmethod
    def export_html(ft, fig, path, title):
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        fig.savefig(tmp.name, dpi=180, bbox_inches="tight", facecolor=COLORS["bg"])
        tmp.close()
        with open(tmp.name, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        os.unlink(tmp.name)

        rows = ""
        for p in ft.people.values():
            icon = "👨" if p.gender == "male" else "👩"
            gender = "Արական" if p.gender == "male" else "Իգական"
            rows += f"<tr><td>{p.pid}</td><td><b>{p.name}</b></td><td>{p.birth_year or '—'}</td><td>{p.death_year or '—'}</td><td>{icon} {gender}</td><td>{p.notes or ''}</td></tr>"

        rels = ""
        for a, b in ft.parent_edges:
            if a in ft.people and b in ft.people:
                rels += f"<li>↓ <b>{ft.people[a].name}</b> → <b>{ft.people[b].name}</b></li>"

        html = f"""<!DOCTYPE html><html lang="hy"><head><meta charset="UTF-8"><title>{title}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}} body{{font-family:'Segoe UI',sans-serif;background:#F0F4F8;color:#2C3E50}}
header{{background:linear-gradient(135deg,#2C3E50,#3498DB);color:white;padding:2rem;text-align:center}}
.container{{max-width:1100px;margin:2rem auto;padding:0 1rem}} .card{{background:white;border-radius:12px;box-shadow:0 2px 12px rgba(0,0,0,.1);padding:1.5rem;margin-bottom:1.5rem}}
.card h2{{border-bottom:2px solid #3498DB;padding-bottom:.5rem;margin-bottom:1rem}} img.tree{{width:100%;border-radius:8px;border:1px solid #ddd}}
table{{width:100%;border-collapse:collapse;font-size:.9rem}} th{{background:#2C3E50;color:white;padding:.6rem 1rem;text-align:left}} td{{padding:.5rem 1rem;border-bottom:1px solid #eee}} tr:nth-child(even) td{{background:#F7FAFC}}
ul{{list-style:none;columns:2}} li{{padding:.3rem 0}}
</style></head><body>
<header><h1>🌳 {title}</h1><p>Անդամ: {len(ft.people)} · Ծնող → Երեխա կապ: {len(ft.parent_edges)}</p></header>
<div class="container"><div class="card"><h2>📊 Տոհմածառի գրաֆ</h2><img class="tree" src="data:image/png;base64,{b64}"></div>
<div class="card"><h2>👥 Անդամներ</h2><table><tr><th>#</th><th>Անուն</th><th>Ծննդ.</th><th>Մահ.</th><th>Սեռ</th><th>Նշումներ</th></tr>{rows}</table></div>
<div class="card"><h2>🔗 Կապեր</h2><ul>{rels or '<li>Կապեր չկան</li>'}</ul></div></div>
</body></html>"""
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("🌳 Տոհմածառ")
        self.geometry("1280x760")
        self.configure(bg=COLORS["bg"])
        self.ft = FamilyTree()
        self.tree_title = tk.StringVar(value="Իմ Տոհմածառ")
        self.build_ui()
        self.refresh()

    def build_ui(self):
        top = tk.Frame(self, bg=COLORS["accent"], height=52)
        top.pack(fill="x")
        tk.Label(top, text="🌳 Տոհմածառ", font=("Helvetica", 17, "bold"), bg=COLORS["accent"], fg="white").pack(side="left", padx=16, pady=10)
        tk.Entry(top, textvariable=self.tree_title, font=("Helvetica", 11), width=30, relief="flat", bg="#3D5166", fg="white", insertbackground="white").pack(side="left", padx=8)
        tk.Label(top, text="(Վերնագիր)", bg=COLORS["accent"], fg="#aaa", font=("Helvetica", 9)).pack(side="left")

        main = tk.Frame(self, bg=COLORS["bg"])
        main.pack(fill="both", expand=True)
        left = tk.Frame(main, bg=COLORS["panel"], width=260)
        left.pack(side="left", fill="y", padx=(8, 4), pady=8)
        left.pack_propagate(False)
        tk.Label(left, text="👥 Անդամներ", font=("Helvetica", 12, "bold"), bg=COLORS["panel"], fg=COLORS["accent"]).pack(pady=(12, 4))

        lf = tk.Frame(left, bg=COLORS["panel"])
        lf.pack(fill="both", expand=True, padx=8)
        self.listbox = tk.Listbox(lf, selectmode="single", font=("Helvetica", 10), bg="#FAFAFA", selectbackground=COLORS["male"], bd=0, highlightthickness=1)
        sb = tk.Scrollbar(lf, command=self.listbox.yview)
        self.listbox.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.listbox.pack(fill="both", expand=True)

        def btn(parent, text, cmd, bg, row, col, colspan=1):
            tk.Button(parent, text=text, command=cmd, bg=bg, fg="white", relief="flat",
                      font=("Helvetica", 9, "bold"), cursor="hand2", padx=6, pady=4).grid(
                      row=row, column=col, columnspan=colspan, padx=3, pady=3, sticky="ew")

        bf = tk.Frame(left, bg=COLORS["panel"])
        bf.pack(pady=6, padx=8, fill="x")
        bf.columnconfigure((0, 1), weight=1)
        btn(bf, "➕ Ավելացնել", self.add_person, COLORS["add"], 0, 0)
        btn(bf, "✏️ Խմբ.", self.edit_person, "#F39C12", 0, 1)
        btn(bf, "🗑 Ջնջել", self.delete_person, COLORS["del"], 1, 0)
        btn(bf, "🔗 Կապ", self.add_relation, "#8E44AD", 1, 1)
        btn(bf, "🔗 Հեռ. կապ", self.delete_relation, "#95A5A6", 2, 0, 2)

        self.stats_var = tk.StringVar()
        tk.Label(left, textvariable=self.stats_var, bg=COLORS["panel"], fg="#666", font=("Helvetica", 8)).pack(pady=4)

        ef = tk.LabelFrame(left, text="📤 Արտահանում / JSON", bg=COLORS["panel"], font=("Helvetica", 9, "bold"), fg=COLORS["accent"])
        ef.pack(fill="x", padx=8, pady=(0, 6))
        ef.columnconfigure((0, 1), weight=1)
        btn(ef, "HTML", self.export_html, COLORS["exp"], 0, 0)
        btn(ef, "JSON", self.save_json, "#7F8C8D", 0, 1)
        btn(ef, "📂 Բացել JSON", self.load_json, "#95A5A6", 1, 0, 2)

        right = tk.Frame(main, bg=COLORS["bg"])
        right.pack(side="left", fill="both", expand=True, padx=(4, 8), pady=8)
        self.fig, self.ax = plt.subplots(figsize=(10, 6.5), facecolor=COLORS["bg"])
        self.canvas = FigureCanvasTkAgg(self.fig, master=right)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        NavigationToolbar2Tk(self.canvas, right).update()

    def refresh(self):
        self.listbox.delete(0, "end")
        for p in self.ft.people.values():
            icon = "👨" if p.gender == "male" else "👩"
            year = f" ({p.birth_year})" if p.birth_year else ""
            self.listbox.insert("end", f"{icon} {p.pid}. {p.name}{year}")
        draw_tree(self.ft, self.ax, self.tree_title.get())
        self.canvas.draw()
        self.stats_var.set(f"Անդամ: {len(self.ft.people)} | Ծնող → Երեխա կապ: {len(self.ft.parent_edges)}")

    def selected_pid(self):
        sel = self.listbox.curselection()
        if not sel:
            messagebox.showinfo("Ուշադրություն", "Ընտրեք անդամ։")
            return None
        return int(self.listbox.get(sel[0]).split(".")[0].replace("👨", "").replace("👩", "").strip())

    def add_person(self):
        d = PersonDialog(self, "Ավելացնել անդամ")
        self.wait_window(d)
        if d.result:
            self.ft.add_person(**d.result)
            self.refresh()

    def edit_person(self):
        pid = self.selected_pid()
        if pid is None:
            return
        p = self.ft.people[pid]
        d = PersonDialog(self, "Խմբագրել անդամ", p)
        self.wait_window(d)
        if d.result:
            for k, v in d.result.items():
                setattr(p, k, v)
            self.refresh()

    def delete_person(self):
        pid = self.selected_pid()
        if pid is not None and messagebox.askyesno("Հաստատում", f"Ջնջե՞լ «{self.ft.people[pid].name}»-ին։"):
            self.ft.remove_person(pid)
            self.refresh()

    def add_relation(self):
        d = RelationDialog(self, self.ft.people)
        self.wait_window(d)
        if d.result:
            self.ft.add_parent_child(*d.result)
            self.refresh()

    def delete_relation(self):
        if not self.ft.parent_edges:
            messagebox.showinfo("Տեղեկացում", "Կապեր չկան։")
            return
        win = tk.Toplevel(self)
        win.title("Հեռացնել կապ")
        win.grab_set()
        rels = [(a, b, f"↓ {self.ft.people[a].name} → {self.ft.people[b].name}")
                for a, b in self.ft.parent_edges if a in self.ft.people and b in self.ft.people]
        lb = tk.Listbox(win, width=48, height=min(len(rels) + 2, 12), font=("Helvetica", 10))
        lb.pack(padx=12, pady=8)
        for rel in rels:
            lb.insert("end", rel[2])

        def do_delete():
            sel = lb.curselection()
            if sel:
                self.ft.remove_parent_child(rels[sel[0]][0], rels[sel[0]][1])
                win.destroy()
                self.refresh()
        tk.Button(win, text="🗑 Հեռացնել", command=do_delete, bg=COLORS["del"], fg="white").pack(pady=(0, 8))

    def export_html(self):
        if not self.ft.people:
            messagebox.showwarning("Ուշադրություն", "Տոհմածառը դատարկ է։")
            return
        path = filedialog.asksaveasfilename(defaultextension=".html", filetypes=[("HTML", "*.html"), ("Բոլորը", "*.*")], initialfile="family_tree.html")
        if path:
            try:
                ExportManager.export_html(self.ft, self.fig, path, self.tree_title.get() or "Տոհմածառ")
                messagebox.showinfo("✅", f"Պահված է՝\n{path}")
            except Exception as e:
                messagebox.showerror("Սխալ", str(e))

    def save_json(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")], initialfile="family_tree.json")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.ft.to_dict(), f, ensure_ascii=False, indent=2)
            messagebox.showinfo("✅", f"Պահված է՝\n{path}")

    def load_json(self):
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json"), ("Բոլորը", "*.*")])
        if path:
            try:
                with open(path, encoding="utf-8") as f:
                    self.ft.load_dict(json.load(f))
                self.refresh()
                messagebox.showinfo("✅", "JSON ֆայլը բացված է։")
            except Exception as e:
                messagebox.showerror("Սխալ", str(e))

if __name__ == "__main__":
    App().mainloop()
