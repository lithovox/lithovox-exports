# lithovox-exports

Exports a cross-section of a LithoVox 2.5D model, at any chainage on the main
line, to a D-Stability input file (`.stix`) with
[d-geolib](https://github.com/Deltares/GEOLib).

## Install

With Python 3.12, 3.13 or 3.14:

```sh
pip install lithovox-exports
```

## Use

```sh
lithovox-exports project.gpkg 250                        # project_250.stix
lithovox-exports project.gpkg 250 -o dike.stix --lstab project.lstab
lithovox-exports project.gpkg 250 --soils soils.stix
```

In a copy of the [GitHub repository](https://github.com/lithovox/lithovox-exports),
put `uv run` in front.

```python
from lithovox_exports import export_stix

export_stix("project.gpkg", chainage=250, output="dike.stix", lstab="project.lstab")
export_stix("project.gpkg", chainage=250, output="dike.stix", soils="soils.stix")
```

More samples are in [examples/examples.ipynb](https://github.com/lithovox/lithovox-exports/blob/master/examples/examples.ipynb).

- The chainage is the one LithoVox shows (from the line's start chainage).
- `--lstab` takes the soils' weights and strengths from a LithoVox Stability
  file. Soils without parameters are written with zeros, with a warning: fill
  them in before calculating.
- `--soils` takes the soils from a D-Stability file, last saved by D-Stability
  2026.01 or later. A soil is used when its name (not its code) is exactly the
  same as in the LithoVox model, capitals and spaces included; it is copied
  whole, with its colour. The others get their parameters from `--lstab`, if
  given, else zeros with a warning. Correlations between soils and nail
  properties are not copied.
- `--smoothing` sets how far the voxels' stepped soil boundaries are
  simplified (in voxels, 0 for none).

In the `.stix`, x is in metres from the main line (negative left of it, looking
along the chainage) and z in m NAP. When the `.lstab` says the river is on the
right, the section is mirrored, as in LithoVox Stability.

Not exported: water (phreatic and head lines), loads, state points and slip
plane searches. 3D projects (an area, no main line) are not supported.

## Develop

```sh
uv sync
uv run pytest
```

The package only reads the finished model in the project file; it contains no
LithoVox algorithms.
