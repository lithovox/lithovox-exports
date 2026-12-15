"""A cross-section's voxels as the soil polygons D-Stability takes.

D-Stability needs polygons without holes or gaps whose neighbours share every
point of their common edge. The voxels are therefore treated as one coverage:
specks are removed, regions around other regions are cut open, the stepped
boundaries are simplified for all regions together, and the top is cut off
along the ground line.
"""

from dataclasses import dataclass

import numpy as np
import shapely
from scipy import ndimage
from shapely.geometry import Polygon

from .project import CrossSection, ProjectError

MIN_REGION_VOXELS = 6
"""Regions of fewer voxels are noise and take the soil around them."""
SMOOTHING = 2.0
"""Default simplification of the soil boundaries (voxels)."""
PADDING = 4
"""Columns added on either side and cut off again, so the sides stay straight."""
MIN_AREA = 0.01
"""Pieces smaller than this (m2), left by the ground line, join a neighbour."""
DECIMALS = 3
"""Points are rounded to the millimetre."""


@dataclass(frozen=True)
class SoilPolygon:
    soil: str
    polygon: Polygon


def soil_polygons(section: CrossSection, smoothing: float = SMOOTHING) -> list[SoilPolygon]:
    """The soil polygons of `section`, from the top down."""
    first, cells, ground = _filled_columns(section)
    x0 = section.x_min + first * section.dx
    x1 = x0 + len(cells) * section.dx

    # Fill every column with its top soil to above the ground (which may lie
    # above or below the top voxel); the ground line makes the real top.
    rows = int(np.ceil((ground.max() - section.z_min) / section.dz)) + PADDING
    cells = _fill_up(cells, max(rows, cells.shape[1]))
    cells = np.pad(cells, ((PADDING, PADDING), (0, 0)), mode="edge")
    cells = _without_specks(cells)

    labels, regions = _regions_without_holes(cells)
    shapes = shapely.coverage_simplify(regions, smoothing) if smoothing > 0 else np.array(regions)
    scale = np.array([section.dx, section.dz])
    origin = np.array([x0 - PADDING * section.dx, section.z_min])
    shapes = shapely.transform(shapes, lambda points: points * scale + origin)

    centres = x0 + (np.arange(len(ground)) + 0.5) * section.dx
    below_ground = Polygon(
        [
            (x0, section.z_min - 1),
            (x0, ground[0]),
            *zip(centres, ground),
            (x1, ground[-1]),
            (x1, section.z_min - 1),
        ]
    )
    pieces = [
        (soil, piece)
        for soil, shape in zip(labels, shapely.intersection(shapes, below_ground))
        for piece in shapely.get_parts(shape)
        if piece.geom_type == "Polygon" and piece.area > 0
    ]
    result = [
        SoilPolygon(section.soils[soil], rounded)
        for soil, piece in _join_slivers(pieces)
        if (rounded := _rounded(piece)).area > 0
    ]
    _check([p.polygon for p in result])
    return sorted(result, key=lambda p: -p.polygon.centroid.y)


def _filled_columns(section: CrossSection) -> tuple[int, np.ndarray, np.ndarray]:
    """The columns with soil (the first one's index, cells, ground), without
    the empty ones at the sides."""
    filled = np.flatnonzero((section.cells >= 0).any(axis=1))
    if not len(filled):
        raise ProjectError(f"The cross-section at {section.chainage:g} m has no soil")
    first, last = filled[0], filled[-1] + 1
    if len(filled) != last - first:
        raise ProjectError(
            f"The cross-section at {section.chainage:g} m is in separate parts (columns without soil)"
        )
    cells = section.cells[first:last]
    ground = section.ground[first:last].copy()
    # Without a ground level: the top of the highest voxel.
    top_row = cells.shape[1] - np.argmax(cells[:, ::-1] >= 0, axis=1)
    unknown = ~np.isfinite(ground)
    ground[unknown] = section.z_min + top_row[unknown] * section.dz
    return int(first), cells, ground


def _fill_up(cells: np.ndarray, rows: int) -> np.ndarray:
    """`cells` with `rows` rows, the empty ones above soil given the soil below."""
    cells = np.pad(cells, ((0, 0), (0, rows - cells.shape[1])), constant_values=-1)
    row = np.where(cells >= 0, np.arange(rows), 0)
    return np.take_along_axis(cells, np.maximum.accumulate(row, axis=1), axis=1)


def _components(cells: np.ndarray) -> tuple[np.ndarray, int]:
    """Each voxel's region of connected equal soil, from 0 (-1 empty), and their number."""
    regions = np.full(cells.shape, -1)
    count = 0
    for soil in np.unique(cells[cells >= 0]):
        found, n = ndimage.label(cells == soil)
        regions[found > 0] = found[found > 0] - 1 + count
        count += n
    return regions, count


def _without_specks(cells: np.ndarray) -> np.ndarray:
    cells = cells.copy()
    for _ in range(3):
        regions, count = _components(cells)
        sizes = np.bincount(regions[regions >= 0], minlength=count)
        small = np.flatnonzero(sizes < MIN_REGION_VOXELS)
        if not len(small):
            break
        before = cells.copy()
        for region in small:
            inside = regions == region
            around = before[ndimage.binary_dilation(inside) & ~inside]
            around = around[around >= 0]
            if len(around):
                cells[inside] = np.bincount(around).argmax()
    return cells


def _regions_without_holes(cells: np.ndarray) -> tuple[list[int], list[Polygon]]:
    """The soil and outline (in voxels) of every region; a region around
    another is cut in two, straight up and down through the hole's middle."""
    regions, count = _components(cells)
    todo = list(range(count))
    soils: list[int] = []
    outlines: list[Polygon] = []
    while todo:
        region = todo.pop()
        columns, rows = np.nonzero(regions == region)
        outline = shapely.coverage_union_all(shapely.box(columns, rows, columns + 1, rows + 1))
        if not outline.interiors:
            soils.append(int(cells[columns[0], rows[0]]))
            outlines.append(outline)
            continue
        low, _, high, _ = outline.interiors[0].bounds
        # At least one column of the hole on either side, or a hole one column
        # wide cut along its side.
        middle = int((low + high + 1) // 2)
        regions[columns, rows] = -1
        for side in (columns < middle, columns >= middle):
            mask = np.zeros(cells.shape, dtype=bool)
            mask[columns[side], rows[side]] = True
            found, n = ndimage.label(mask)
            regions[mask] = found[mask] - 1 + count
            todo.extend(range(count, count + n))
            count += n
    return soils, outlines


def _join_slivers(pieces: list[tuple[int, Polygon]]) -> list[tuple[int, Polygon]]:
    """`pieces` with those under MIN_AREA joined to the neighbour they share most edge with."""
    pieces = sorted(pieces, key=lambda p: -p[1].area)
    while len(pieces) > 1 and pieces[-1][1].area < MIN_AREA:
        _, sliver = pieces.pop()
        shared = [shapely.intersection(piece, sliver).length for _, piece in pieces]
        for i in np.argsort(shared)[::-1]:
            if shared[i] <= 0:
                break
            joined = shapely.union(pieces[i][1], sliver)
            if joined.geom_type == "Polygon" and not joined.interiors:
                pieces[i] = (pieces[i][0], joined)
                break
    return pieces


def _rounded(polygon: Polygon) -> Polygon:
    points = np.round(shapely.get_coordinates(polygon), DECIMALS)
    moved = np.any(np.diff(points, axis=0) != 0, axis=1)
    points = points[np.concatenate([[True], moved])]
    return Polygon(points) if len(points) >= 4 else Polygon()


def _check(polygons: list[Polygon]) -> None:
    """Refuses what D-Stability can't take rather than writing a broken file."""
    if not all(p.is_valid and not p.interiors for p in polygons):
        raise ProjectError("A soil polygon crosses itself: try another smoothing")
    if not shapely.coverage_is_valid(polygons):
        raise ProjectError("The soil polygons don't fit together: try another smoothing")
    if shapely.coverage_union_all(polygons).geom_type != "Polygon":
        raise ProjectError("The cross-section is in separate parts")
