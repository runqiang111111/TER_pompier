"""Interface graphique (Tkinter + Pillow).

Toute la logique est dans ``Simulation`` ; cette fenêtre ne fait que
l'afficher et traduire les actions de l'utilisateur en appels de méthodes.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import ImageTk

from .events import PROTOCOL, STATE, FIRE, Event
from .manager import STRATEGIES
from .render import Renderer
from .robot import RobotFactory, RobotProfile
from .scenario import ScenarioError, load_scenario, save_scenario
from .simulation import Simulation, SimulationError, SimulationStatus
from .terrain import Terrain, TerrainError

MODE_FIRE, MODE_BASE, MODE_REMOVE = "fire", "base", "remove"


class AddRobotDialog(simpledialog.Dialog):
    """Saisie du profil d'un robot."""

    def __init__(self, parent, default_name: str):
        self.default_name = default_name
        self.result: RobotProfile | None = None
        super().__init__(parent, "Ajouter un robot")

    def body(self, master):
        labels = ("Nom", "Type", "Vitesse (vide = défaut)", "Capacité du réservoir (L)",
                  "Débit (L/tick)", "Icône (image, facultatif)")
        for i, text in enumerate(labels):
            ttk.Label(master, text=text).grid(row=i, column=0, sticky="w", padx=4, pady=2)
        self.name = tk.StringVar(value=self.default_name)
        self.type = tk.StringVar(value="tracked")
        self.speed, self.tank, self.flow, self.icon = (tk.StringVar() for _ in range(4))
        ttk.Entry(master, textvariable=self.name).grid(row=0, column=1, pady=2)
        ttk.Combobox(master, textvariable=self.type, state="readonly",
                     values=[f"{k}" for k in RobotFactory.REGISTRY]).grid(row=1, column=1, pady=2)
        for i, var in enumerate((self.speed, self.tank, self.flow), start=2):
            ttk.Entry(master, textvariable=var).grid(row=i, column=1, pady=2)
        row = ttk.Frame(master)
        row.grid(row=5, column=1, sticky="ew")
        ttk.Entry(row, textvariable=self.icon, width=18).pack(side="left")
        ttk.Button(row, text="…", width=3, command=self._browse).pack(side="left")
        return master

    def _browse(self):
        p = filedialog.askopenfilename(filetypes=[("Images", "*.png *.gif *.jpg *.jpeg")])
        if p:
            self.icon.set(p)

    def validate(self):
        try:
            self._profile = RobotProfile(
                name=self.name.get().strip(),
                robot_type=self.type.get(),
                speed=float(self.speed.get()) if self.speed.get().strip() else None,
                tank_capacity=float(self.tank.get()) if self.tank.get().strip() else None,
                flow_rate=float(self.flow.get()) if self.flow.get().strip() else None,
                icon=self.icon.get().strip() or None,
            )
        except ValueError:
            messagebox.showerror("Saisie invalide", "Les valeurs numériques sont incorrectes.", parent=self)
            return False
        if not self._profile.name:
            messagebox.showerror("Saisie invalide", "Le nom est obligatoire.", parent=self)
            return False
        return True

    def apply(self):
        self.result = self._profile


class App(tk.Tk):
    """Fenêtre principale."""

    CELL_PX = 14

    def __init__(self, sim: Simulation):
        super().__init__()
        self.title("Robots pompiers — simulateur")
        self.sim = sim
        self.renderer = Renderer(sim, self.CELL_PX)
        self.mode = MODE_FIRE
        self._after_id = None
        self._photo = None
        self._dirty = True
        self._build_widgets()
        sim.subscribe(self._mark_dirty)
        sim.log.subscribe(self._on_event)
        for e in sim.log.events:
            self._on_event(e)
        self._refresh_all()
        self.after(50, self._redraw_loop)

    # ------------------------------------------------------------------ #
    # Construction
    # ------------------------------------------------------------------ #
    def _build_widgets(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        left = ttk.Frame(self)
        left.grid(row=0, column=0, sticky="nsew")
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(left, bg="#222", highlightthickness=0)
        hbar = ttk.Scrollbar(left, orient="horizontal", command=self.canvas.xview)
        vbar = ttk.Scrollbar(left, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.canvas.bind("<Motion>", self._on_motion)
        self.coord_var = tk.StringVar(value="")
        ttk.Label(left, textvariable=self.coord_var).grid(row=2, column=0, sticky="w")

        side = ttk.Frame(self, padding=6)
        side.grid(row=0, column=1, sticky="ns")

        # --- scénario
        f = ttk.LabelFrame(side, text="Scénario", padding=4)
        f.pack(fill="x", pady=2)
        for text, cmd in (("Charger une carte…", self._load_map), ("Carte aléatoire", self._random_map),
                          ("Ouvrir un scénario…", self._open_scenario),
                          ("Enregistrer le scénario…", self._save_scenario)):
            ttk.Button(f, text=text, command=cmd).pack(fill="x", pady=1)

        # --- édition
        f = ttk.LabelFrame(side, text="Édition", padding=4)
        f.pack(fill="x", pady=2)
        ttk.Button(f, text="Ajouter un robot…", command=self._add_robot).pack(fill="x", pady=1)
        self.mode_var = tk.StringVar(value=MODE_FIRE)
        for text, val in (("Clic gauche : placer un feu", MODE_FIRE),
                          ("Clic gauche : déplacer la base", MODE_BASE),
                          ("Clic gauche : retirer un feu", MODE_REMOVE)):
            ttk.Radiobutton(f, text=text, value=val, variable=self.mode_var,
                            command=lambda: setattr(self, "mode", self.mode_var.get())).pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Label(row, text="Intensité du feu (L) :").pack(side="left")
        self.intensity = tk.StringVar(value="80")
        ttk.Spinbox(row, from_=5, to=1000, increment=5, width=6, textvariable=self.intensity).pack(side="left")
        ttk.Label(f, text="Clic droit : informations", foreground="#555").pack(anchor="w")

        # --- exécution
        f = ttk.LabelFrame(side, text="Exécution", padding=4)
        f.pack(fill="x", pady=2)
        row = ttk.Frame(f)
        row.pack(fill="x")
        self.btn_start = ttk.Button(row, text="▶ Lancer", command=self._start)
        self.btn_pause = ttk.Button(row, text="⏸ Pause", command=self._pause)
        self.btn_step = ttk.Button(row, text="⏭ Pas", command=self._step)
        for b in (self.btn_start, self.btn_pause, self.btn_step):
            b.pack(side="left", expand=True, fill="x")
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Button(row, text="⏹ Arrêter", command=self._stop).pack(side="left", expand=True, fill="x")
        ttk.Button(row, text="↺ Réinitialiser", command=self._reset).pack(side="left", expand=True, fill="x")
        ttk.Label(f, text="Vitesse de simulation (×) :").pack(anchor="w")
        self.speed_var = tk.DoubleVar(value=self.sim.clock.speed)
        ttk.Scale(f, from_=0.5, to=40, variable=self.speed_var, command=self._speed_changed).pack(fill="x")
        self.speed_label = ttk.Label(f, text="")
        self.speed_label.pack(anchor="w")
        ttk.Label(f, text="Stratégie du manager :").pack(anchor="w")
        self.strategy_var = tk.StringVar()
        cb = ttk.Combobox(f, textvariable=self.strategy_var, state="readonly",
                          values=[f"{k} — {c.label}" for k, c in STRATEGIES.items()])
        cb.pack(fill="x")
        cb.bind("<<ComboboxSelected>>", self._strategy_changed)
        self._sync_strategy_combo()

        # --- état
        f = ttk.LabelFrame(side, text="Robots", padding=4)
        f.pack(fill="both", pady=2)
        cols = ("nom", "type", "etat", "eau")
        self.tree = ttk.Treeview(f, columns=cols, show="headings", height=6)
        for c, t, w in (("nom", "Nom", 60), ("type", "Type", 70), ("etat", "État", 130), ("eau", "Eau", 60)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="x")
        self.stats_var = tk.StringVar()
        ttk.Label(f, textvariable=self.stats_var, justify="left").pack(anchor="w")
        self.status_var = tk.StringVar()
        ttk.Label(f, textvariable=self.status_var, font=("TkDefaultFont", 10, "bold")).pack(anchor="w")

        # --- journal
        f = ttk.LabelFrame(side, text="Journal", padding=4)
        f.pack(fill="both", expand=True, pady=2)
        self.show_protocol = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="Détail du protocole", variable=self.show_protocol).pack(anchor="w")
        self.log_text = tk.Text(f, width=52, height=12, state="disabled", wrap="none")
        sb = ttk.Scrollbar(f, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")

    # ------------------------------------------------------------------ #
    # Rafraîchissement
    # ------------------------------------------------------------------ #
    def _mark_dirty(self) -> None:
        self._dirty = True

    def _redraw_loop(self) -> None:
        if self._dirty:
            self._dirty = False
            self._refresh_all()
        self.after(40, self._redraw_loop)

    def _refresh_all(self) -> None:
        img = self.renderer.render()
        self._photo = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self._photo, anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, *img.size))
        self.tree.delete(*self.tree.get_children())
        for r in self.sim.robots:
            self.tree.insert("", "end", values=(r.name, r.TYPE_KEY, r.state.value,
                                                f"{r.tank_level:.0f}/{r.tank_capacity:.0f}"))
        s = self.sim.statistics()
        self.stats_var.set(f"Tick {s.ticks} — feux éteints {s.fires_out}/{s.fires_total} — eau {s.water_delivered:.0f} L")
        self.status_var.set(f"Simulation : {self.sim.status.value}")
        self.speed_label.configure(text=f"× {self.sim.clock.speed:.1f}  ({self.sim.clock.frequency:.1f} ticks/s)")
        st = self.sim.status
        self.btn_start.state(["!disabled"] if st in (SimulationStatus.READY, SimulationStatus.PAUSED) else ["disabled"])
        self.btn_pause.state(["!disabled"] if st is SimulationStatus.RUNNING else ["disabled"])

    def _on_event(self, event: Event) -> None:
        if event.category == PROTOCOL and not self.show_protocol.get():
            if "affecte" not in event.message:
                return
        self.log_text.configure(state="normal")
        self.log_text.insert("end", str(event) + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    # ------------------------------------------------------------------ #
    # Boucle de simulation : l'horloge est pilotée par ``after``
    # ------------------------------------------------------------------ #
    def _schedule_tick(self) -> None:
        if self.sim.status is SimulationStatus.RUNNING:
            self.sim.clock.advance()
            self._after_id = self.after(int(self.sim.clock.period_seconds * 1000), self._schedule_tick)
        else:
            self._after_id = None

    def _start(self) -> None:
        try:
            self.sim.start()
        except SimulationError as exc:
            messagebox.showwarning("Impossible de lancer", str(exc))
            return
        if self._after_id is None:
            self._schedule_tick()

    def _pause(self) -> None:
        self.sim.pause()

    def _step(self) -> None:
        self.sim.step()

    def _stop(self) -> None:
        self.sim.stop()

    def _reset(self) -> None:
        self.sim.reset()
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
        self._refresh_all()

    def _speed_changed(self, _value=None) -> None:
        self.sim.set_speed(self.speed_var.get())

    def _strategy_changed(self, _evt=None) -> None:
        self.sim.set_strategy(self.strategy_var.get().split(" — ")[0])

    def _sync_strategy_combo(self) -> None:
        key = self.sim.manager.strategy.key
        self.strategy_var.set(f"{key} — {STRATEGIES[key].label}")

    # ------------------------------------------------------------------ #
    # Édition
    # ------------------------------------------------------------------ #
    def _cell_from_event(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        cell = self.renderer.cell_at(x, y)
        return cell if self.sim.terrain.in_bounds(cell) else None

    def _on_motion(self, event) -> None:
        cell = self._cell_from_event(event)
        if cell:
            d = self.sim.terrain.difficulty_at(cell)
            self.coord_var.set(f"case ({cell.x}, {cell.y}) — difficulté {d:.2f}")

    def _on_click(self, event) -> None:
        cell = self._cell_from_event(event)
        if cell is None:
            return
        try:
            if self.mode == MODE_FIRE:
                if self.sim.terrain.is_obstacle(cell):
                    raise SimulationError("On ne peut pas placer un feu sur un obstacle.")
                self.sim.add_fire(cell, float(self.intensity.get()))
            elif self.mode == MODE_BASE:
                self.sim.set_base(cell)
            elif self.mode == MODE_REMOVE:
                self.sim.remove_fire_at(cell)
        except (SimulationError, ValueError) as exc:
            messagebox.showwarning("Action impossible", str(exc))

    def _on_right_click(self, event) -> None:
        cell = self._cell_from_event(event)
        if cell is None:
            return
        lines = [f"Case ({cell.x}, {cell.y}) — difficulté {self.sim.terrain.difficulty_at(cell):.2f}"]
        lines += [repr(f) for f in self.sim.fires if f.cell == cell]
        lines += [f"{r.name}: {r.state.value}, eau {r.tank_level:.0f} L" for r in self.sim.robots if r.position == cell]
        messagebox.showinfo("Informations", "\n".join(lines))

    def _add_robot(self) -> None:
        dlg = AddRobotDialog(self, f"R{len(self.sim.robots) + 1}")
        if dlg.result:
            try:
                self.sim.add_robot(dlg.result)
            except (SimulationError, ValueError) as exc:
                messagebox.showwarning("Robot refusé", str(exc))

    # ------------------------------------------------------------------ #
    # Fichiers
    # ------------------------------------------------------------------ #
    def _load_map(self) -> None:
        path = filedialog.askopenfilename(title="Carte (image)",
                                          filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.gif")])
        if not path:
            return
        try:
            self.sim.load_terrain(Terrain.from_image(path), {"image": path, "max_size": 100})
        except (TerrainError, SimulationError) as exc:
            messagebox.showerror("Carte", str(exc))

    def _random_map(self) -> None:
        import random
        seed = random.randrange(10_000)
        try:
            self.sim.load_terrain(Terrain.generate(60, 40, seed), {"generate": {"width": 60, "height": 40, "seed": seed}})
        except SimulationError as exc:
            messagebox.showwarning("Carte", str(exc))

    def _open_scenario(self) -> None:
        path = filedialog.askopenfilename(title="Scénario", filetypes=[("Scénario JSON", "*.json")])
        if not path:
            return
        try:
            new = load_scenario(path)
        except (ScenarioError, TerrainError, SimulationError) as exc:
            messagebox.showerror("Scénario", str(exc))
            return
        self._cancel_ticks()
        self.sim = new
        self.renderer = Renderer(new, self.CELL_PX)
        new.subscribe(self._mark_dirty)
        new.log.subscribe(self._on_event)
        self._sync_strategy_combo()
        self.speed_var.set(new.clock.speed)
        self._refresh_all()

    def _save_scenario(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Scénario JSON", "*.json")])
        if path:
            save_scenario(self.sim, path)

    def _cancel_ticks(self) -> None:
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None


def run_gui(sim: Simulation) -> None:
    App(sim).mainloop()
