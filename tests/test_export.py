import io
import json
import sqlite3
import zipfile

import numpy as np
import pytest
import shapely
from geolib.models import DStabilityModel

from lithovox_exports import Project, ProjectError, export_stix
from lithovox_exports.polygons import soil_polygons
from lithovox_exports.soils import matching_soils

SOILS = ["Sand", "Clay", "Peat"]
NS, ND, NZ = 4, 40, 50
PEAT = {
    "weight_above": 11.0,
    "weight_below": 12.0,
    "model_above": "MohrCoulombClassic",
    "model_below": "Su",
    "cohesion": 2.0,
    "friction_angle": 25.0,
    "dilatancy": 0.0,
    "ratio": 0.31,
    "exponent": 0.85,
}


@pytest.fixture
def gpkg(tmp_path):
    """A 4 m long model, 5 m left and 15 m right of the line, -5 to 0 m NAP:
    clay on sand, a peat lens in the clay, the ground sloping down to the right."""
    cells = np.full((NS, ND, NZ), 1, dtype="i1")
    cells[:, :, :20] = 0
    cells[:, 5:12, 28:35] = 2
    cells[3] = 0  # the last metre is all sand
    ground = np.tile(np.linspace(0.12, -0.6, ND, dtype="<f4"), (NS, 1))
    project = {
        "format": "lithovox",
        "version": 2,
        "line_layers": [
            {"id": 1, "name": "other", "main": False, "from_main": None},
            {"id": 7, "name": "dike", "main": True, "from_main": None, "start_chainage": 100.0},
        ],
        "materials": {"added": {"Peat": [1, 2, 3]}},
        "corridor_models": [
            {
                "line_id": 7,
                "file": "corridor/7",
                "model": {
                    "settings": {"ds": 1.0, "dd": 0.5, "dz": 0.1},
                    "width": {"left": 5.0, "right": 15.0},
                    "ns": NS,
                    "nd": ND,
                    "nz": NZ,
                    "z_min": -5.0,
                    "soils": SOILS,
                },
            }
        ],
    }
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as files:
        files.writestr("project.json", json.dumps(project))
        files.writestr("corridor/7.cells", cells.tobytes())
        files.writestr("corridor/7.ground", ground.tobytes())
    path = tmp_path / "project.gpkg"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE lithovox_package (key TEXT, value TEXT)")
    connection.execute("INSERT INTO lithovox_package VALUES ('format', '1')")
    connection.execute("CREATE TABLE lithovox_files (name TEXT, encoding TEXT, data BLOB)")
    connection.execute("INSERT INTO lithovox_files VALUES ('project.zip', 'raw', ?)", [data.getvalue()])
    connection.commit()
    connection.close()
    return path


def layers(stix):
    """The soil code and shape of every layer of the file."""
    model = DStabilityModel()
    model.parse(stix)
    assert model.is_valid
    soils = {s.Id: s.Code for s in model.soils.Soils}
    soil_of = {s.LayerId: soils[s.SoilId] for s in model._get_soil_layers(0, 0).SoilLayers}
    return model, [
        (soil_of[layer.Id], shapely.Polygon([(p.X, p.Z) for p in layer.Points]))
        for layer in model._get_geometry(0, 0).Layers
    ]


def soil_at(shapes, x, z):
    return [soil for soil, shape in shapes if shape.contains(shapely.Point(x, z))]


def test_chainage_counts_from_the_lines_start_chainage(gpkg):
    project = Project(gpkg)
    assert project.chainages == (100.0, 104.0)
    assert (project.cross_section(103.5).cells == 0).all()
    assert (project.cross_section(102.9).cells != 0).any()
    with pytest.raises(ProjectError, match="outside the model"):
        project.cross_section(3)


def test_polygons_fit_together_without_holes(gpkg):
    section = Project(gpkg).cross_section(101)
    for smoothing in (0, 2):
        polygons = [p.polygon for p in soil_polygons(section, smoothing)]
        assert shapely.coverage_is_valid(polygons)
        assert not any(p.interiors for p in polygons)
        outline = shapely.union_all(polygons)
        assert outline.bounds == pytest.approx((-5, -5, 15, 0.12))
        # The top is the ground, below and above the top voxel alike.
        assert outline.distance(shapely.Point(-4.75, 0.12)) < 0.001
        assert not outline.contains(shapely.Point(14.75, -0.55))


def test_stix_without_parameters(gpkg, tmp_path):
    with pytest.warns(UserWarning, match="Clay; Peat; Sand"):
        export_stix(gpkg, 101, tmp_path / "out.stix")
    model, shapes = layers(tmp_path / "out.stix")
    assert model.scenarios[0].Label == "dike km0.101"
    assert soil_at(shapes, -0.9, -1.9) == ["Peat"]
    assert soil_at(shapes, 10, -1.9) == ["Clay"]
    assert soil_at(shapes, 10, -4) == ["Sand"]


def test_lstab_gives_parameters_and_the_rivers_side(gpkg, tmp_path):
    lstab = tmp_path / "input.lstab"
    lstab.write_text(
        json.dumps(
            {
                "format": "lithovox-stability",
                "version": 1,
                "gpkg": {"name": "project.gpkg", "sha256": "0"},
                "input": {
                    "stability_soils": {"Peat": PEAT, "Sand": PEAT | {"aquifer_only": True}},
                    "river_right": True,
                },
            }
        )
    )
    with pytest.warns(UserWarning) as caught:
        export_stix(gpkg, 101, tmp_path / "out.stix", lstab)
    messages = [str(w.message) for w in caught]
    assert any("has changed" in m for m in messages)
    assert any(m.endswith("Clay; Sand") for m in messages)

    model, shapes = layers(tmp_path / "out.stix")
    assert soil_at(shapes, 0.9, -1.9) == ["Peat"]
    assert shapely.union_all([s for _, s in shapes]).bounds[::2] == pytest.approx((-15, 5))
    peat = next(s for s in model.soils.Soils if s.Code == "Peat")
    assert (peat.VolumetricWeightAbovePhreaticLevel, peat.VolumetricWeightBelowPhreaticLevel) == (11, 12)
    assert peat.ShearStrengthModelTypeAbovePhreaticLevel.value == "MohrCoulombClassic"
    assert peat.ShearStrengthModelTypeBelowPhreaticLevel.value == "Su"
    assert peat.MohrCoulombClassicShearStrengthModel.FrictionAngle == 25
    assert peat.MohrCoulombAdvancedShearStrengthModel.Cohesion == 2
    assert peat.SuShearStrengthModel.ShearStrengthRatio == 0.31


def test_refuses_other_files(tmp_path):
    other = tmp_path / "other.gpkg"
    other.write_text("not a database")
    with pytest.raises(ProjectError, match="not a LithoVox project"):
        Project(other)


def write_soils(path, soils, application="D-Stability 2026.01"):
    """A .stix with only what the export reads; `soils` are (id, name, code)."""
    table = {"StrengthIncreaseExponent": 0.8, "SuTablePoints": [{"EffectiveStress": 29, "Su": 31}]}
    with zipfile.ZipFile(path, "w") as files:
        files.writestr("projectinfo.json", json.dumps({"ApplicationModified": application}))
        files.writestr(
            "soils.json",
            json.dumps(
                {
                    "Soils": [
                        {
                            "Id": id,
                            "Name": name,
                            "Code": code,
                            "VolumetricWeightAbovePhreaticLevel": 18,
                            "ShearStrengthModelTypeBelowPhreaticLevel": "SuTable",
                            "SuShearStrengthModel": {"ShearStrengthRatio": "NaN"},
                            "SuTable": table,
                        }
                        for id, name, code in soils
                    ]
                }
            ),
        )
        files.writestr(
            "soilvisualizations.json",
            json.dumps(
                {
                    "SoilVisualizations": [
                        {"SoilId": id, "Color": "#80010203", "PersistableShadingType": "DotA"}
                        for id, _, _ in soils
                    ]
                }
            ),
        )
    return path


def test_soils_from_a_stix_by_exact_name(gpkg, tmp_path):
    # "clay" is not "Clay"; the peat's code is the name of another soil.
    soils = write_soils(tmp_path / "soils.stix", [("1", "Peat", "Sand"), ("2", "clay", "c"), ("3", "Loam", "l")])
    with pytest.warns(UserWarning) as caught:
        export_stix(gpkg, 101, tmp_path / "out.stix", soils=soils)
    messages = [str(w.message) for w in caught if w.category is UserWarning]
    assert len(messages) == 2 and all(m.endswith(": Clay; Sand") for m in messages)
    assert "exactly this name in soils.stix" in messages[0]
    model, shapes = layers(tmp_path / "out.stix")
    assert soil_at(shapes, -0.9, -1.9) == ["Sand"]  # by code
    assert soil_at(shapes, 10, -4) == ["Sand (LithoVox)"]
    assert sorted(s.Name for s in model.soils.Soils) == ["Clay", "Peat", "Sand"]
    peat = next(s for s in model.soils.Soils if s.Name == "Peat")
    assert peat.VolumetricWeightAbovePhreaticLevel == 18
    assert peat.ShearStrengthModelTypeBelowPhreaticLevel.value == "SuTable"
    assert [(p.EffectiveStress, p.Su) for p in peat.SuTable.SuTablePoints] == [(29, 31)]
    assert np.isnan(peat.SuShearStrengthModel.ShearStrengthRatio)
    colors = {v.SoilId: v for v in model.datastructure.soilvisualizations.SoilVisualizations}
    assert len(colors) == 3
    assert (colors[peat.Id].Color, colors[peat.Id].PersistableShadingType.value) == ("#80010203", "DotA")


@pytest.mark.parametrize("application", ["D-Stability 2025.02", "D-Stability 2025.12", "", None])
def test_refuses_soils_of_older_versions(tmp_path, application):
    soils = write_soils(tmp_path / "soils.stix", [("1", "Peat", "p")], application)
    with pytest.raises(ProjectError, match="2026.01 or later"):
        matching_soils(soils, {"Peat"})


@pytest.mark.parametrize("application", ["D-Stability 2026.01", "D-Stability 2026.02.1", "D-Stability 2027.01"])
def test_reads_soils_of_newer_versions(tmp_path, application):
    soils = write_soils(tmp_path / "soils.stix", [("1", "Peat", "p")], application)
    assert matching_soils(soils, {"Peat"}).keys() == {"Peat"}


def test_refuses_ambiguous_soils_and_overwriting_them(gpkg, tmp_path):
    soils = write_soils(tmp_path / "soils.stix", [("1", "Peat", "a"), ("2", "Peat", "b"), ("3", "Clay", "c")])
    assert matching_soils(soils, {"Clay"}).keys() == {"Clay"}
    with pytest.raises(ProjectError, match="more than one soil named: Peat"):
        matching_soils(soils, {"Peat"})
    before = soils.read_bytes()
    with pytest.raises(ProjectError, match="choose another output"):
        export_stix(gpkg, 101, soils, soils=soils)
    assert soils.read_bytes() == before
