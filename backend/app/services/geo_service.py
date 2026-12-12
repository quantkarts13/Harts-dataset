"""Geospatial market targeting using PostGIS on PostgreSQL and Haversine fallback on SQLite."""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..models.entities import CampaignScope


MARKET_COORDS: dict[str, tuple[float, float]] = {
    "boston": (42.3601, -71.0589),
    "seattle": (47.6062, -122.3321),
    "chicago": (41.8781, -87.6298),
    "twin cities": (44.9778, -93.2650),
    "minneapolis": (44.9778, -93.2650),
    "new york": (40.7128, -74.0060),
    "nyc": (40.7128, -74.0060),
    "atlanta": (33.7490, -84.3880),
    "los angeles": (34.0522, -118.2437),
    "san francisco": (37.7749, -122.4194),
    "london": (51.5072, -0.1276),
    "seoul": (37.5665, 126.9780),
}


def resolve_coordinates(
    *,
    region: str | None,
    latitude: float | None,
    longitude: float | None,
) -> tuple[float | None, float | None, str | None]:
    if latitude is not None and longitude is not None:
        return latitude, longitude, f"POINT({longitude} {latitude})"
    if region:
        key = region.strip().lower()
        for market, (lat, lon) in MARKET_COORDS.items():
            if market in key:
                return lat, lon, f"POINT({lon} {lat})"
    return None, None, None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def is_postgis_available(db: Session) -> bool:
    dialect = db.bind.dialect.name if db.bind else "sqlite"
    if dialect != "postgresql":
        return False
    try:
        val = db.execute(text("SELECT PostGIS_Version()")).scalar()
        return bool(val)
    except Exception:
        return False


def find_nearby_scopes(
    db: Session,
    *,
    organization_id: str,
    latitude: float,
    longitude: float,
    max_distance_km: float = 100.0,
) -> dict[str, Any]:
    if is_postgis_available(db):
        rows = db.execute(
            text(
                """
                SELECT id, campaign_id, name, region, country, latitude, longitude, radius_km,
                       ST_Distance(
                         ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography,
                         ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography
                       ) / 1000.0 AS distance_km
                FROM campaign_scopes
                WHERE organization_id = :org_id
                  AND latitude IS NOT NULL
                  AND longitude IS NOT NULL
                  AND ST_DWithin(
                        ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography,
                        ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,
                        :dist_m
                      )
                ORDER BY distance_km ASC
                """
            ),
            {"org_id": organization_id, "lat": latitude, "lon": longitude, "dist_m": max_distance_km * 1000.0},
        ).mappings().all()
        return {
            "engine": "postgis",
            "query_point": {"latitude": latitude, "longitude": longitude, "max_distance_km": max_distance_km},
            "matches": [dict(r) for r in rows],
        }

    scopes = (
        db.query(CampaignScope)
        .filter(
            CampaignScope.organization_id == organization_id,
            CampaignScope.latitude.is_not(None),
            CampaignScope.longitude.is_not(None),
        )
        .all()
    )
    matches = []
    for sc in scopes:
        assert sc.latitude is not None and sc.longitude is not None
        dist = haversine_km(latitude, longitude, sc.latitude, sc.longitude)
        if dist <= max_distance_km:
            matches.append({
                "id": sc.id,
                "campaign_id": sc.campaign_id,
                "name": sc.name,
                "region": sc.region,
                "country": sc.country,
                "latitude": sc.latitude,
                "longitude": sc.longitude,
                "radius_km": sc.radius_km,
                "distance_km": round(dist, 2),
            })
    matches.sort(key=lambda x: x["distance_km"])
    return {
        "engine": "haversine_sqlite_fallback",
        "query_point": {"latitude": latitude, "longitude": longitude, "max_distance_km": max_distance_km},
        "matches": matches,
    }

