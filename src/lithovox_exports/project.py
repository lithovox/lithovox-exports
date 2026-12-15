"""Reads a LithoVox project (.gpkg) and cuts cross-sections from its 2.5D model.

The GeoPackage holds the whole project as a zip (`lithovox_files`,
project.zip). The finished 2.5D model is in there: a soil index per voxel by
(s, d, z) and the ground level by (s, d). A cross-section is one slice of it,
so nothing is interpolated here.
"""

import io
import json
import sqlite3
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

PACKAGE_FORMAT = "1"
PROJECT_VERSION = 2


class ProjectError(Exception):
    """The file can't be read or the cross-section can't be made."""


@dataclass(frozen=True)
class CrossSection:
    """A slice square to the main line, seen along the chainage.

    Column j runs from `x_min + j * dx`, row k from `z_min + k * dz`; x is in
    metres from the main line (negative left of it), z in m NAP.
    """

    label: str
    chainage: float
    soils: list[str]
    cells: np.ndarray  # (columns, rows): index in `soils`, -1 empty
    ground: np.ndarray  # by column: level at its centre, NaN unknown
    x_min: float
    dx: float
    z_min: float
    dz: float

    def mirrored(self) -> "CrossSection":
        """The same cross-section seen from the other side (x becomes -x)."""
        x_max = self.x_min + len(self.cells) * self.dx
        return CrossSection(
            **{
                **self.__dict__,
                "cells": self.cells[::-1],
                "ground": self.ground[::-1],
                "x_min": -x_max,
            }
        )


class Project:
    """A LithoVox project with a 2.5D model on its main line."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        with zipfile.ZipFile(io.BytesIO(_project_zip(self.path))) as files:
            project = json.loads(files.read("project.json"))
            if (project.get("format"), project.get("version")) != ("lithovox", PROJECT_VERSION):
                raise ProjectError(f"{self.path.name}: only project version {PROJECT_VERSION} is read")

            line = _main_line(project["line_layers"])
            stored = next(
                (m for m in project.get("corridor_models", []) if line and m["line_id"] == line["id"]),
                None,
            )
            if stored is None:
                raise ProjectError(
                    f"{self.path.name} has no 2.5D model on the main line: build and save one in LithoVox first"
                )
            cells = files.read(f"{stored['file']}.cells")
            ground = files.read(f"{stored['file']}.ground")

        self.line_name: str = line["name"]
        self.start_chainage: float = line.get("start_chainage", 0.0)
        self.colors: dict[str, list[int]] = project.get("materials", {}).get("added", {})

        model = stored["model"]
        shape = model["ns"], model["nd"], model["nz"]
        if len(cells) != np.prod(shape) or len(ground) != 4 * np.prod(shape[:2]):
            raise ProjectError("The 2.5D model's data doesn't fit its grid")
        self.soils: list[str] = model["soils"]
        self._cells = np.frombuffer(cells, dtype="i1").reshape(shape)
        self._ground = np.frombuffer(ground, dtype="<f4").reshape(shape[:2])
        if self._cells.size and (self._cells.min() < -1 or self._cells.max() >= len(self.soils)):
            raise ProjectError("The 2.5D model has a soil it doesn't list")
        self._settings = model["settings"]
        self._left: float = model["width"]["left"]
        self._z_min: float = model["z_min"]

    @property
    def chainages(self) -> tuple[float, float]:
        """The model's first and last chainage, as LithoVox shows them."""
        length = len(self._cells) * self._settings["ds"]
        return self.start_chainage, self.start_chainage + length

    def cross_section(self, chainage: float) -> CrossSection:
        """The cross-section at `chainage` (m, as LithoVox shows it)."""
        first, last = self.chainages
        if not first <= chainage <= last:
            raise ProjectError(f"Chainage {chainage:g} is outside the model ({first:g} to {last:g} m)")
        column = int((chainage - first) / self._settings["ds"])
        column = min(column, len(self._cells) - 1)
        return CrossSection(
            label=f"{self.line_name} km{chainage / 1000:.3f}",
            chainage=chainage,
            soils=self.soils,
            cells=self._cells[column],
            ground=self._ground[column].astype(float),
            x_min=-self._left,
            dx=self._settings["dd"],
            z_min=self._z_min,
            dz=self._settings["dz"],
        )


def _main_line(lines: list[dict]) -> dict | None:
    """The line marked main, else the first that isn't an offset of another."""
    marked = (line for line in lines if line.get("main"))
    imported = (line for line in lines if line.get("from_main") is None)
    return next(marked, None) or next(imported, None)


def _project_zip(path: Path) -> bytes:
    if not path.is_file():
        raise ProjectError(f"{path} doesn't exist")
    connection = None
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        version = connection.execute("SELECT value FROM lithovox_package WHERE key = 'format'").fetchone()
        row = connection.execute(
            "SELECT encoding, data FROM lithovox_files WHERE name = 'project.zip'"
        ).fetchone()
    except sqlite3.DatabaseError as error:
        raise ProjectError(f"{path.name} is not a LithoVox project ({error})") from error
    finally:
        if connection:
            connection.close()
    if version is None or version[0] != PACKAGE_FORMAT or row is None or row[0] != "raw":
        raise ProjectError(f"{path.name} is not a LithoVox project this version can read")
    return row[1]
