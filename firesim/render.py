"""Rendu de la simulation en image (Pillow).

Le même rendu sert à l'interface graphique (image affichée dans un canvas
Tk), à l'export GIF/PNG et aux tests : il ne dépend d'aucun toolkit graphique.
"""

from __future__ import annotations

import math
import os
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from .geometry import Cell
from .robot import Robot, RobotState
from .simulation import Simulation
from .terrain import Terrain

EASY = (205, 232, 190)
HARD = (120, 88, 52)
OBSTACLE = (38, 58, 88)
STATE_COLORS = {
    RobotState.IDLE: (60, 190, 90),
    RobotState.EN_ROUTE: (245, 200, 40),
    RobotState.EXTINGUISHING: (40, 200, 230),
    RobotState.RETURNING: (150, 150, 150),
}


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("DejaVuSans.ttf", "Arial.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # très vieilles versions de Pillow
        return ImageFont.load_default()


class Renderer:
    """Dessine carte, base, feux, robots (avec état et réservoir) et trajets."""

    def __init__(self, sim: Simulation, cell_px: int = 14):
        self.sim = sim
        self.cell_px = cell_px
        self._background: Optional[Image.Image] = None
        self._background_key: Optional[tuple] = None
        self._icons: dict[str, Optional[Image.Image]] = {}
        self._font = _font(max(9, cell_px - 3))

    # ------------------------------------------------------------------ #
    @property
    def size(self) -> tuple[int, int]:
        t = self.sim.terrain
        return t.width * self.cell_px, t.height * self.cell_px

    def cell_at(self, px: int, py: int) -> Cell:
        """Case située sous le pixel (px, py) de l'image rendue."""
        return Cell(int(px // self.cell_px), int(py // self.cell_px))

    def center(self, cell: Cell) -> tuple[float, float]:
        return ((cell[0] + 0.5) * self.cell_px, (cell[1] + 0.5) * self.cell_px)

    # ------------------------------------------------------------------ #
    def _terrain_image(self) -> Image.Image:
        terrain = self.sim.terrain
        key = (id(terrain), self.cell_px)
        if self._background is None or self._background_key != key:
            small = Image.new("RGB", (terrain.width, terrain.height))
            data = []
            for y in range(terrain.height):
                for x in range(terrain.width):
                    d = terrain.difficulty_at(Cell(x, y))
                    if d >= Terrain.OBSTACLE_THRESHOLD:
                        data.append(OBSTACLE)
                    else:
                        t = min(1.0, d / 0.9)
                        data.append(tuple(round(EASY[i] + (HARD[i] - EASY[i]) * t) for i in range(3)))
            small.putdata(data)
            self._background = small.resize(self.size, Image.NEAREST)
            self._background_key = key
        return self._background

    def _icon(self, robot: Robot) -> Optional[Image.Image]:
        path = robot.profile.icon
        if not path:
            return None
        if path not in self._icons:
            try:
                self._icons[path] = Image.open(path).convert("RGBA")
            except OSError:
                self._icons[path] = None
        return self._icons[path]

    # ------------------------------------------------------------------ #
    def render(self, show_paths: bool = True, show_labels: bool = True) -> Image.Image:
        img = self._terrain_image().copy()
        draw = ImageDraw.Draw(img, "RGBA")
        c = self.cell_px

        if show_paths:
            for robot in self.sim.robots:
                if robot.path:
                    pts = [self.center(robot.position)] + [self.center(p) for p in robot.path]
                    draw.line(pts, fill=robot.COLOR + (150,), width=max(1, c // 7))

        # base
        bx, by = self.sim.base
        draw.rectangle([bx * c + 1, by * c + 1, (bx + 1) * c - 2, (by + 1) * c - 2],
                       fill=(20, 40, 90, 255), outline=(255, 255, 255, 255))
        draw.text(self.center(self.sim.base), "B", fill=(255, 255, 255, 255), font=self._font, anchor="mm")

        # feux (taille proportionnelle à ce qu'il reste à éteindre)
        for fire in self.sim.fires:
            cx, cy = self.center(fire.cell)
            if fire.is_out:
                draw.ellipse([cx - c * .25, cy - c * .25, cx + c * .25, cy + c * .25],
                             fill=(90, 90, 90, 200))
                continue
            ratio = math.sqrt(max(0.15, fire.remaining / fire.intensity))
            for scale, color in ((0.95, (230, 60, 20, 235)), (0.65, (255, 150, 20, 245)), (0.35, (255, 235, 90, 255))):
                r = c * 0.5 * scale * (0.6 + 0.8 * ratio)
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
            if show_labels:
                draw.text((cx + c * 0.55, cy - c * 0.9), f"{fire.name}:{fire.remaining:.0f}L",
                          fill=(120, 20, 0, 255), font=self._font)

        # robots
        for robot in self.sim.robots:
            cx, cy = self.center(robot.position)
            r = c * 0.42
            ring = STATE_COLORS[robot.state]
            draw.ellipse([cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2], fill=ring + (255,))
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=robot.COLOR + (255,))
            icon = self._icon(robot)
            if icon is not None:
                size = max(4, int(r * 1.6))
                small = icon.resize((size, size))
                img.paste(small, (int(cx - size / 2), int(cy - size / 2)), small)
            else:
                draw.text((cx, cy), robot.name[:1].upper(), fill=(255, 255, 255, 255),
                          font=self._font, anchor="mm")
            # jauge de réservoir
            w = c * 0.9
            x0, y0 = cx - w / 2, cy - r - 5
            draw.rectangle([x0, y0, x0 + w, y0 + 3], fill=(0, 0, 0, 160))
            draw.rectangle([x0, y0, x0 + w * robot.tank_level / robot.tank_capacity, y0 + 3],
                           fill=(60, 160, 255, 255))
            if show_labels:
                draw.text((cx, cy + r + 6), robot.name, fill=(0, 0, 0, 255), font=self._font, anchor="mm")
        return img


def record_gif(
    sim: Simulation,
    path: str,
    every: int = 2,
    max_ticks: int = 5000,
    cell_px: int = 10,
    fps: int = 15,
) -> int:
    """Exécute la simulation et enregistre un GIF animé (une image tous les
    ``every`` ticks). Retourne le nombre de ticks simulés."""
    renderer = Renderer(sim, cell_px)
    frames = [renderer.render()]
    sim.start()

    def snap(tick: int) -> None:
        if tick % every == 0:
            frames.append(renderer.render())

    ticks = sim.clock.run(max_ticks, on_frame=snap)
    frames.append(renderer.render())
    frames[0].save(
        path, save_all=True, append_images=frames[1:],
        duration=int(1000 / fps), loop=0, optimize=False,
    )
    return ticks


def save_snapshot(sim: Simulation, path: str, cell_px: int = 14) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    Renderer(sim, cell_px).render().save(path)
