"""Reads the soils of an existing D-Stability file (.stix), to give them to
the soils of the same name in an exported cross-section."""

import json
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from geolib.models.dstability.internal import PersistableSoil, PersistableSoilVisualization

from .project import ProjectError

MIN_VERSION = (2026, 1)
"""The oldest D-Stability whose files are read."""


@dataclass(frozen=True)
class StixSoil:
    soil: PersistableSoil
    visualization: PersistableSoilVisualization | None = None


def read_stix_soils(path: str | Path) -> dict[str, list[StixSoil]]:
    """The soils of `path` by name; D-Stability allows several of one name."""
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as files:
            _check_version(path, _read(files, "projectinfo.json").get("ApplicationModified"))
            soils = [PersistableSoil.model_validate(s) for s in _read(files, "soils.json")["Soils"]]
            visualizations = {}
            if "soilvisualizations.json" in files.namelist():
                for item in _read(files, "soilvisualizations.json")["SoilVisualizations"]:
                    visualization = PersistableSoilVisualization.model_validate(item)
                    visualizations[visualization.SoilId] = visualization
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as error:
        raise ProjectError(f"{path} can't be read as a D-Stability file: {error}") from error
    result: dict[str, list[StixSoil]] = {}
    for soil in soils:
        result.setdefault(soil.Name or "", []).append(StixSoil(soil, visualizations.get(soil.Id)))
    return result


def matching_soils(path: str | Path, names: set[str]) -> dict[str, StixSoil]:
    """The soils of `path` named exactly as one of `names`."""
    found = {name: soils for name, soils in read_stix_soils(path).items() if name in names}
    double = sorted(name for name, soils in found.items() if len(soils) > 1)
    if double:
        raise ProjectError(f"{Path(path).name} has more than one soil named: " + "; ".join(double))
    codes = Counter(soils[0].soil.Code for soils in found.values())
    double = sorted(code for code, count in codes.items() if count > 1)
    if double:
        raise ProjectError(f"{Path(path).name} has more than one soil with code: " + "; ".join(double))
    return {name: soils[0] for name, soils in found.items()}


def _read(files: zipfile.ZipFile, name: str) -> dict:
    return json.loads(files.read(name).decode("utf-8-sig"))


def _check_version(path: Path, application: str | None) -> None:
    """Refuses files last saved by a D-Stability before MIN_VERSION, or by an unknown one."""
    found = re.search(r"(\d{4})\.(\d+)", application or "")
    if not found or tuple(map(int, found.groups())) < MIN_VERSION:
        raise ProjectError(
            f"{path.name} was last saved by {application or 'an unknown version of D-Stability'}: "
            "open and save it in D-Stability 2026.01 or later first"
        )
