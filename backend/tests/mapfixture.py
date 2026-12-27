"""Reusable tiny map-package fixture for build and routing tests."""

from __future__ import annotations

from pathlib import Path

import osmium

from dryline.mappackage.build import build_package

# Tiny road loop near Zürich HB (~1.5 km per side), routable by motorcycle.
FIXTURE_LOOP_POINTS: list[tuple[float, float]] = [
    (8.5300, 47.3750),  # SW corner
    (8.5450, 47.3750),  # SE corner
    (8.5450, 47.3850),  # NE corner
    (8.5300, 47.3850),  # NW corner
]

# Road endpoints outside the fixture border (lon=8.6000, ~3.4 km east of border).
FIXTURE_ABROAD_POINTS: list[tuple[float, float]] = [
    (8.6000, 47.3750),
    (8.6000, 47.3850),
]


def write_fixture_osm(path: Path, *, include_border: bool = True) -> Path:
    """Write a tiny made-up OSM PBF near Zürich with a routable loop and POIs."""
    if path.exists():
        path.unlink()

    writer = osmium.SimpleWriter(str(path))
    try:
        # Road network nodes: 4 corners + 4 midpoints + 1 spur node (9 nodes)
        road_nodes = [
            (1, 8.5300, 47.3750),
            (2, 8.5375, 47.3750),
            (3, 8.5450, 47.3750),
            (4, 8.5450, 47.3800),
            (5, 8.5450, 47.3850),
            (6, 8.5375, 47.3850),
            (7, 8.5300, 47.3850),
            (8, 8.5300, 47.3800),
            (9, 8.5375, 47.3800),  # central crossroad
        ]
        for nid, lon, lat in road_nodes:
            writer.add_node(osmium.osm.mutable.Node(id=nid, location=(lon, lat)))

        # POI nodes
        writer.add_node(
            osmium.osm.mutable.Node(
                id=101,
                location=(8.5375, 47.3752),
                tags={
                    "amenity": "fuel",
                    "name": "Garage Nord",
                    "brand": "Shell",
                    "opening_hours": "24/7",
                },
            )
        )
        writer.add_node(
            osmium.osm.mutable.Node(
                id=102,
                location=(8.5310, 47.3760),
                tags={"amenity": "fuel", "access": "private", "name": "Private Depot"},
            )
        )
        writer.add_node(
            osmium.osm.mutable.Node(
                id=103,
                location=(8.5440, 47.3840),
                tags={"tourism": "picnic_site", "name": "Waldrast"},
            )
        )
        writer.add_node(
            osmium.osm.mutable.Node(
                id=104,
                location=(8.5320, 47.3840),
                tags={"highway": "rest_area", "access": "no", "name": "Closed Rest"},
            )
        )
        writer.add_node(
            osmium.osm.mutable.Node(
                id=105,
                location=(8.5400, 47.3800),
                tags={"highway": "rest_area", "name": "Aussicht"},
            )
        )
        writer.add_node(
            osmium.osm.mutable.Node(
                id=106, location=(8.5400, 47.3790), tags={"place": "village", "name": "Musterdorf"}
            )
        )

        # Closed-way fuel station nodes (small 20m x 20m rectangle)
        area_nodes = [
            (201, 8.5445, 47.3755),
            (202, 8.5449, 47.3755),
            (203, 8.5449, 47.3759),
            (204, 8.5445, 47.3759),
        ]
        for nid, lon, lat in area_nodes:
            writer.add_node(osmium.osm.mutable.Node(id=nid, location=(lon, lat)))

        if include_border:
            # Made-up border box surrounding the road loop
            border_nodes = [
                (301, 8.5200, 47.3700),
                (302, 8.5550, 47.3700),
                (303, 8.5550, 47.3900),
                (304, 8.5200, 47.3900),
            ]
            for nid, lon, lat in border_nodes:
                writer.add_node(osmium.osm.mutable.Node(id=nid, location=(lon, lat)))

        # Nodes for a road well abroad (> 1 km east of border), a road grazing the border
        # (~45 m outside lon=8.5550), and a ferry leaving the border.
        extra_nodes = [
            (401, 8.6000, 47.3750),
            (402, 8.6000, 47.3850),
            (403, 8.5540, 47.3800),
            (404, 8.5556, 47.3810),  # ~45 m outside east border
            (405, 8.5540, 47.3820),
        ]
        for nid, lon, lat in extra_nodes:
            writer.add_node(osmium.osm.mutable.Node(id=nid, location=(lon, lat)))

        # Connected roads forming a loop plus a cross-road
        road_tags = {"highway": "secondary", "surface": "asphalt", "maxspeed": "80"}
        roads = [
            (10, [1, 2, 3], {**road_tags, "name": "Südstrasse"}),
            (11, [3, 4, 5], {**road_tags, "name": "Oststrasse"}),
            (12, [5, 6, 7], {**road_tags, "name": "Nordstrasse"}),
            (13, [7, 8, 1], {**road_tags, "name": "Weststrasse"}),
            (14, [2, 9, 6], {"highway": "tertiary", "surface": "asphalt", "name": "Mittelweg"}),
            (15, [8, 9, 4], {"highway": "tertiary", "surface": "asphalt", "name": "Querweg"}),
        ]
        for wid, nodes, tags in roads:
            writer.add_way(osmium.osm.mutable.Way(id=wid, nodes=nodes, tags=tags))

        # Closed way for fuel station (no brand / opening_hours -> must be omitted)
        writer.add_way(
            osmium.osm.mutable.Way(
                id=20,
                nodes=[201, 202, 203, 204, 201],
                tags={"amenity": "fuel", "name": "Tankstelle Süd"},
            )
        )

        if include_border:
            writer.add_way(
                osmium.osm.mutable.Way(
                    id=30,
                    nodes=[301, 302, 303, 304, 301],
                )
            )

        extra_ways = [
            (40, [401, 402], {**road_tags, "name": "Auslandstrasse"}),
            (41, [403, 404, 405], {**road_tags, "name": "Grenzstrasse"}),
            (42, [403, 401], {"route": "ferry", "name": "Auslandfähre"}),
        ]
        for wid, nodes, tags in extra_ways:
            writer.add_way(osmium.osm.mutable.Way(id=wid, nodes=nodes, tags=tags))

        if include_border:
            writer.add_relation(
                osmium.osm.mutable.Relation(
                    id=51701,
                    members=[("w", 30, "outer")],
                    tags={
                        "type": "boundary",
                        "boundary": "administrative",
                        "admin_level": "2",
                        "ISO3166-1": "CH",
                    },
                )
            )
    finally:
        writer.close()

    return path


def write_fixture_heights(path: Path) -> Path:
    """Write a tiny ESRI ASCII grid covering Zürich HB (LV03 ~683000, ~248000)."""
    content = "\n".join(
        [
            "NCOLS 5",
            "NROWS 5",
            "XLLCORNER 682000.",
            "YLLCORNER 247000.",
            "CELLSIZE 500.",
            "NODATA_VALUE -9999.",
            "-9999. 450. 460. 470. 480.",
            "430. 440. 450. 460. 470.",
            "410. 420. 430. 440. 450.",
            "400. 410. 420. 430. 440.",
            "390. 400. 410. 420. -9999.",
        ]
    )
    path.write_text(content + "\n", encoding="ascii")
    return path


def build_test_map_package(base_dir: Path) -> Path:
    """Build a complete tiny map package using the real builder. Session-fixture friendly."""
    osm_path = write_fixture_osm(base_dir / "tiny.osm.pbf")
    heights_path = write_fixture_heights(base_dir / "tiny.asc")
    out_dir = base_dir / "map"
    work_dir = base_dir / "work"
    return build_package(
        out_dir=out_dir,
        work_dir=work_dir,
        osm_path=osm_path,
        heights_path=heights_path,
        threads=1,
    )
