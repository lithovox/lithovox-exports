"""Reads what the export uses of a LithoVox Stability file (.lstab): the soil
classes' D-Stability parameters and the river's side."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from .project import ProjectError


@dataclass(frozen=True)
class StabilityInput:
    soils: dict[str, dict] = field(default_factory=dict)
    """D-Stability parameters by soil class name, as in the .lstab."""
    river_right: bool = False
    """The river lies right of the main line: cross-sections are mirrored, so
    it is on the left as in LithoVox Stability."""
    gpkg_sha256: str | None = None

    @classmethod
    def read(cls, path: str | Path) -> "StabilityInput":
        path = Path(path)
        try:
            file = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ProjectError(f"{path} can't be read: {error}") from error
        if not isinstance(file, dict) or (file.get("format"), file.get("version")) != ("lithovox-stability", 1):
            raise ProjectError(f"{path.name} is not a LithoVox Stability file this version can read")
        stability = file["input"]
        return cls(
            # A class with only the aquifer mark has no parameters of its own.
            soils={
                name: soil
                for name, soil in stability.get("stability_soils", {}).items()
                if not soil.get("aquifer_only")
            },
            river_right=stability.get("river_right", False),
            gpkg_sha256=file["gpkg"]["sha256"],
        )

    def made_for(self, gpkg: str | Path) -> bool:
        """Whether `gpkg` is unchanged since the .lstab was saved."""
        with open(gpkg, "rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest() == self.gpkg_sha256
