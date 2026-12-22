"""Draws the notebook's images, from a small made-up model.

uv run --with matplotlib examples/images/make_images.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap

from lithovox_exports import CrossSection
from lithovox_exports.polygons import soil_polygons

HERE = Path(__file__).parent
SOILS = ["Sand", "Clay", "Peat", "Dike clay"]
COLORS = ["#F2C744", "#8DB580", "#8B5A2B", "#4E8F3A"]
CUT, WATER, TEXT = "#C0392B", "#5DA5DA", "#333333"
plt.rcParams.update({"font.size": 10, "text.color": TEXT, "axes.titlesize": 11, "axes.titleweight": "bold"})


def example_section() -> CrossSection:
    """A dike on clay with a peat lens, on sand; 12 m left to 18 m right."""
    dx, dz, x_min, z_min = 0.5, 0.25, -12.0, -6.0
    x = x_min + (np.arange(60) + 0.5) * dx
    z = z_min + (np.arange(40) + 0.5) * dz
    ground = np.interp(x, [-12, -7, -1.5, 1.5, 8, 18], [-1, -0.8, 2.6, 2.6, -0.4, -0.7])
    cells = np.full((60, 40), 1)
    cells[z[None, :] < (-4 + 0.5 * np.sin(x / 4))[:, None]] = 0
    cells[((x[:, None] - 6) / 6) ** 2 + ((z[None, :] + 2.4) / 0.8) ** 2 < 1] = 2
    cells[(z[None, :] > -0.8) & (np.abs(x)[:, None] < 9)] = 3
    cells[z[None, :] > ground[:, None]] = -1
    cells[8:10, 14] = 0  # a speck
    return CrossSection("example", 250, SOILS, cells, ground, x_min, dx, z_min, dz)


def draw_voxels(ax, section):
    columns, rows = section.cells.shape
    ax.pcolormesh(
        section.x_min + np.arange(columns + 1) * section.dx,
        section.z_min + np.arange(rows + 1) * section.dz,
        np.ma.masked_less(section.cells.T, 0),
        cmap=ListedColormap(COLORS), vmin=-0.5, vmax=3.5, edgecolors="white", linewidth=0.3,
    )


def draw_polygons(ax, section, smoothing):
    for p in soil_polygons(section, smoothing):
        ax.fill(*p.polygon.exterior.xy, facecolor=COLORS[SOILS.index(p.soil)], edgecolor="black", linewidth=0.8)


def section_axes(ax, title):
    ax.set(title=title, xlabel="x (m from the main line)", ylabel="z (m NAP)", ylim=(-6.3, 4.4))
    ax.spines[["top", "right"]].set_visible(False)


def save(fig, name):
    fig.savefig(HERE / name, dpi=130, facecolor="white", bbox_inches="tight")
    plt.close(fig)


def cut():
    section = example_section()
    fig, (top, side) = plt.subplots(1, 2, figsize=(11, 4), width_ratios=(1, 2), layout="constrained")
    top.fill_between([-12, 18], 0, 500, color="#E8E8E8")
    top.plot([0, 0], [0, 500], color="black", linewidth=2)
    for chainage in range(0, 501, 100):
        top.plot([-0.8, 0.8], [chainage] * 2, color="black")
        top.text(1.3, chainage, f"{chainage} m", va="center", fontsize=9)
    top.plot([-12, 18], [250, 250], color=CUT, linewidth=3)
    top.text(17.5, 262, "chainage 250", color=CUT, ha="right", weight="bold")
    top.annotate("", (-6, 420), (-6, 310), arrowprops={"arrowstyle": "->", "color": TEXT})
    top.text(-6, 430, "looking\nalong the\nchainage", ha="center", va="bottom", fontsize=8)
    top.set(title="1. The model from above", xlabel="x (m from the main line)", ylim=(-15, 515), yticks=[])
    top.spines[["top", "right", "left"]].set_visible(False)

    draw_voxels(side, section)
    side.axvline(0, color="black", linestyle="--", linewidth=1)
    side.text(0, 4.5, "main line, x = 0", ha="center", va="bottom", fontsize=9)
    side.text(-11.8, 3.6, "← left: negative x", fontsize=9)
    side.text(17.8, 3.6, "right: positive x →", ha="right", fontsize=9)
    section_axes(side, "2. The slice of voxels at that chainage\n")
    save(fig, "cut.png")


def polygons():
    section = example_section()
    fig, axes = plt.subplots(1, 3, figsize=(14, 3.6), sharey=True, layout="constrained")
    draw_voxels(axes[0], section)
    x = section.x_min + (np.arange(len(section.ground)) + 0.5) * section.dx
    axes[0].plot(x, section.ground, color=CUT, linewidth=2)
    axes[0].text(3, 3, "ground level", color=CUT, weight="bold")
    axes[0].annotate("speck", (-7.5, -2.4), (-10.5, -3.5), fontsize=9, arrowprops={"arrowstyle": "->"})
    section_axes(axes[0], "1. Voxels")
    draw_polygons(axes[1], section, 0)
    section_axes(axes[1], "2. Polygons, smoothing = 0")
    draw_polygons(axes[2], section, 2)
    section_axes(axes[2], "3. Polygons, smoothing = 2 (default)")
    for ax in axes[1:]:
        ax.set_ylabel("")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in COLORS]
    fig.legend(handles, SOILS, loc="outside lower center", ncols=4, frameon=False)
    save(fig, "polygons.png")


def soils():
    fig, ax = plt.subplots(figsize=(11, 3.8), layout="constrained")
    ax.set(xlim=(0, 11), ylim=(0, 4.5))
    ax.axis("off")

    def box(x, y, width, text, color="#F4F4F4", edge="#999999"):
        ax.add_patch(plt.Rectangle((x, y - 0.32), width, 0.64, facecolor=color, edgecolor=edge))
        ax.text(x + width / 2, y, text, ha="center", va="center")

    def arrow(start, end, color):
        ax.annotate("", end, start, arrowprops={"arrowstyle": "->", "color": color, "linewidth": 1.8})

    for x, width, title in ((0.1, 2, "Name in LithoVox"), (3.3, 2, "Name in the .stix"), (7, 3.9, "In the export")):
        ax.text(x + width / 2, 4.15, title, ha="center", weight="bold")
    good, lstab, zero = "#2E7D32", "#1F6FB2", CUT
    rows = (
        (3.4, "Peat", "Peat", good, "same name", "the .stix soil, copied whole"),
        (2.4, "Clay", "clay", lstab, "not the same: in the .lstab", "the .lstab parameters"),
        (1.4, "Sand", "Sand (D)", zero, "not the same: nowhere", "zeros, with a warning"),
    )
    for y, model, stix, color, why, result in rows:
        box(0.1, y, 2, model)
        box(3.3, y, 2, stix)
        ax.text(2.7, y, "=" if color == good else "≠", ha="center", va="center", fontsize=18, color=color)
        arrow((5.4, y - 0.12), (6.9, y - 0.12), color)
        ax.text(6.15, y + 0.02, why.replace(": ", ":\n"), ha="center", va="bottom", fontsize=8, color=color)
        box(7, y, 3.9, result, "white", color)
    ax.text(0.1, 0.5, "Only the name counts, not the code. Capitals, spaces and additions such as “(D)” make a name different.",
            fontsize=9)
    save(fig, "soils.png")


def river():
    section = example_section()
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.4), sharey=True, layout="constrained")
    for ax, shown, title, side in (
        (axes[0], section, "LithoVox: river on the right", 1),
        (axes[1], section.mirrored(), "Export: mirrored, river on the left", -1),
    ):
        x = shown.x_min + (np.arange(len(shown.ground)) + 0.5) * shown.dx
        ax.fill_between(x, shown.ground, 1, where=(shown.ground < 1) & (x * side > 0), color=WATER, alpha=0.5, linewidth=0)
        ax.text(12 * side, 0.2, "river", ha="center", va="center", weight="bold", color="#1F4E79")
        draw_polygons(ax, shown, 2)
        ax.axvline(0, color="black", linestyle="--", linewidth=1)
        section_axes(ax, title)
    axes[1].set_ylabel("")
    save(fig, "river.png")


if __name__ == "__main__":
    cut()
    polygons()
    soils()
    river()
