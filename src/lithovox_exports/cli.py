"""The `lithovox-exports` command."""

import argparse
import sys
import warnings
from pathlib import Path

from .polygons import SMOOTHING
from .project import ProjectError
from .stix import export_stix


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="lithovox-exports",
        description="Export a cross-section of a LithoVox 2.5D model to D-Stability (.stix).",
    )
    parser.add_argument("gpkg", type=Path, help="the LithoVox project (.gpkg)")
    parser.add_argument("chainage", type=float, help="chainage on the main line (m, as LithoVox shows it)")
    parser.add_argument("-o", "--output", type=Path, help="the .stix to write (default: <project>_<chainage>.stix)")
    parser.add_argument("--lstab", type=Path, help="LithoVox Stability file (.lstab) with the soil parameters")
    parser.add_argument(
        "--soils",
        type=Path,
        help="D-Stability file (.stix, 2026.01 or later) whose soils are used for the soils "
        "with exactly the same name; goes before --lstab",
    )
    parser.add_argument(
        "--smoothing",
        type=float,
        default=SMOOTHING,
        help="simplification of the soil boundaries in voxels, 0 for none (default: %(default)s)",
    )
    args = parser.parse_args()
    output = args.output or Path(f"{args.gpkg.stem}_{args.chainage:g}.stix")

    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", UserWarning)
            export_stix(args.gpkg, args.chainage, output, args.lstab, args.smoothing, args.soils)
    except (ProjectError, OSError) as error:
        sys.exit(f"Error: {error}")
    for warning in caught:
        if warning.category is UserWarning:
            print(f"Warning: {warning.message}", file=sys.stderr)
    print(output)
