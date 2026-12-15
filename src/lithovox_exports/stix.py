"""Writes a cross-section as D-Stability input (.stix) with d-geolib."""

import warnings
from pathlib import Path

from geolib.models import DStabilityModel
from geolib.models.dstability.internal import (
    PersistableLayer,
    PersistablePoint,
    PersistableShadingTypeEnum,
    PersistableSoilVisualization,
    ShearStrengthModelTypePhreaticLevelInternal as ShearStrengthModel,
)
from geolib.soils import MohrCoulombParameters, Soil, SoilWeightParameters, UndrainedParameters

from .polygons import SMOOTHING, SoilPolygon, soil_polygons
from .project import CrossSection, Project
from .stability import StabilityInput

# As LithoVox draws the Robertson classes; other soils by the project's
# colours, else grey.
COLORS = {
    "Low friction (check fs)": (0xC0, 0x39, 0x2B),
    "Peat": (0x8B, 0x5A, 0x2B),
    "Organic clay": (0x7A, 0x8F, 0x3A),
    "Clay with organic matter": (0x5E, 0x9E, 0x6E),
    "Clay, silty clay to clay": (0x4E, 0x8F, 0x3A),
    "Silt mixtures, clayey silt to silty clay": (0x9B, 0xC2, 0x7A),
    "Sand mixtures, silty sand to sandy silt": (0xE6, 0xD6, 0x8A),
    "Sand, clean sand to silty sand": (0xF2, 0xC7, 0x44),
    "Gravelly sand to dense sand": (0xE3, 0x9B, 0x2D),
}
GREY = (0x9A, 0x9A, 0x9A)


def export_stix(
    gpkg: str | Path,
    chainage: float,
    output: str | Path,
    lstab: str | Path | None = None,
    smoothing: float = SMOOTHING,
) -> Path:
    """Writes the cross-section of project `gpkg` at `chainage` to `output`.

    `lstab` (a LithoVox Stability file) gives the soils their parameters;
    soils without any are written with zeros, with a warning.
    """
    project = Project(gpkg)
    section = project.cross_section(chainage)
    stability = StabilityInput()
    if lstab is not None:
        stability = StabilityInput.read(lstab)
        if not stability.made_for(gpkg):
            warnings.warn(f"{Path(gpkg).name} has changed since {Path(lstab).name} was saved", stacklevel=2)
    if stability.river_right:
        section = section.mirrored()

    polygons = soil_polygons(section, smoothing)
    missing = sorted({p.soil for p in polygons} - stability.soils.keys())
    if missing:
        warnings.warn(
            "No D-Stability parameters, written as 0 (fill them in before calculating): " + "; ".join(missing),
            stacklevel=2,
        )
    model = build_model(section, polygons, stability.soils, project.colors)
    output = Path(output)
    model.serialize(output)
    return output


def build_model(
    section: CrossSection,
    polygons: list[SoilPolygon],
    parameters: dict[str, dict] | None = None,
    colors: dict[str, list[int]] | None = None,
) -> DStabilityModel:
    """The D-Stability model of `polygons`: one scenario, one stage, no water."""
    parameters, colors = parameters or {}, colors or {}
    model = DStabilityModel()
    model.scenarios[0].Label = section.label
    model.soils.Soils = []  # d-geolib's example soils

    soil_ids = {}
    for name in dict.fromkeys(p.soil for p in polygons):
        soil_ids[name] = str(_add_soil(model, name, parameters.get(name)))
        red, green, blue = colors.get(name) or COLORS.get(name, GREY)
        model.datastructure.soilvisualizations.SoilVisualizations.append(
            PersistableSoilVisualization(
                SoilId=soil_ids[name],
                Color=f"#80{red:02X}{green:02X}{blue:02X}",
                PersistableShadingType=PersistableShadingTypeEnum.NONE,
            )
        )

    # Not with model.add_layer: that matches neighbouring edges again and (in
    # d-geolib 2.9.1) can give two neighbours each other's shape. Our polygons
    # share their points already.
    geometry = model._get_geometry(0, 0)
    soil_layers = model._get_soil_layers(0, 0)
    for polygon in polygons:
        points = polygon.polygon.normalize().exterior.coords[:-1]  # clockwise
        layer = PersistableLayer(
            Id=str(model._get_next_id()),
            Label=polygon.soil,
            Points=[PersistablePoint(X=x, Z=z) for x, z in points],
        )
        geometry.Layers.append(layer)
        soil_layers.add_soillayer(layer_id=layer.Id, soil_id=soil_ids[polygon.soil])
    # Every layer needs its consolidation under the others' load (d-geolib's
    # default degrees), once all layers are there.
    for layer in geometry.Layers:
        model.add_soil_layer_consolidations(int(layer.Id))
    return model


def _add_soil(model: DStabilityModel, name: str, values: dict | None) -> int:
    """Adds soil `name` with its .lstab parameters (None: zeros)."""
    if values is None:
        return model.add_soil(Soil(name=name, code=name))
    soil_id = model.add_soil(
        Soil(
            name=name,
            code=name,
            soil_weight_parameters=SoilWeightParameters(
                unsaturated_weight=values["weight_above"], saturated_weight=values["weight_below"]
            ),
            mohr_coulomb_parameters=MohrCoulombParameters(
                cohesion=values["cohesion"],
                friction_angle=values["friction_angle"],
                dilatancy_angle=values["dilatancy"],
            ),
            undrained_parameters=UndrainedParameters(
                shear_strength_ratio=values["ratio"], strength_increase_exponent=values["exponent"]
            ),
        )
    )
    # d-geolib's Soil has no classic Mohr-Coulomb model, the .stix does.
    soil = model.soils.Soils[-1]
    soil.MohrCoulombClassicShearStrengthModel.Cohesion = values["cohesion"]
    soil.MohrCoulombClassicShearStrengthModel.FrictionAngle = values["friction_angle"]
    soil.ShearStrengthModelTypeAbovePhreaticLevel = ShearStrengthModel(values["model_above"])
    soil.ShearStrengthModelTypeBelowPhreaticLevel = ShearStrengthModel(values["model_below"])
    return soil_id
