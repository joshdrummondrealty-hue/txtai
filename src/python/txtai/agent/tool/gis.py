"""
GIS tool module
"""

import math
import urllib.parse
import urllib.request
import json

from smolagents import Tool


class GISTool(Tool):
    """
    GIS tool providing geocoding, reverse geocoding, parcel lookup, elevation,
    distance calculation, and nearby-feature search.

    Replicates core data operations of LandGlide / Acre.com using free public APIs:
      - Nominatim  (geocoding / reverse geocode)
      - Overpass   (OSM parcel polygons / land use)
      - FCC Area   (US census block / county)
      - OpenElevation (terrain elevation)
      - Regrid     (real parcel data – requires API key)
    """

    name = "gis"
    description = (
        "GIS and property data tool. Supports the following operations: "
        "'geocode' (address → coordinates), "
        "'reverse' (coordinates → address + parcel info), "
        "'parcel' (detailed parcel / property data by address or lat/lon), "
        "'elevation' (terrain elevation at a point), "
        "'distance' (haversine distance between two points), "
        "'nearby' (OSM features within a radius). "
        "Returns structured dicts suitable for display or further analysis."
    )
    inputs = {
        "operation": {
            "type": "string",
            "description": "One of: geocode | reverse | parcel | elevation | distance | nearby",
        },
        "params": {
            "type": "any",
            "nullable": True,
            "description": (
                "Operation parameters as a dict. "
                "geocode: {address}. "
                "reverse/parcel/elevation/nearby: {lat, lon}. "
                "distance: {lat1, lon1, lat2, lon2}. "
                "nearby: {lat, lon, radius_m (default 400), tag (optional landuse/building)}. "
                "All operations accept optional {regrid_key} for premium parcel data."
            ),
        },
    }
    output_type = "any"

    # pylint: disable=W0231
    def __init__(self):
        # Attributes must be set before super().__init__()
        super().__init__()

    # pylint: disable=W0221
    def forward(self, operation: str, params: dict = None):
        """
        Dispatches to the requested GIS operation.

        Args:
            operation: geocode | reverse | parcel | elevation | distance | nearby
            params: operation-specific dict of parameters

        Returns:
            dict with result data
        """
        params = params or {}
        ops = {
            "geocode":   self._geocode,
            "reverse":   self._reverse,
            "parcel":    self._parcel,
            "elevation": self._elevation,
            "distance":  self._distance,
            "nearby":    self._nearby,
        }
        if operation not in ops:
            return {"error": f"Unknown operation '{operation}'. Choose from: {', '.join(ops)}"}
        return ops[operation](params)

    # ── Geocode: address → lat/lon ────────────────────────────

    def _geocode(self, params):
        address = params.get("address", "")
        if not address:
            return {"error": "address parameter is required"}

        data = self._get(
            "https://nominatim.openstreetmap.org/search",
            {"q": address, "format": "json", "limit": "5", "addressdetails": "1"},
        )
        if not data:
            return {"error": "No results found"}

        results = []
        for r in data:
            results.append({
                "display_name": r.get("display_name"),
                "lat": float(r["lat"]),
                "lon": float(r["lon"]),
                "type": r.get("type"),
                "class": r.get("class"),
                "importance": r.get("importance"),
                "address": r.get("address", {}),
                "boundingbox": r.get("boundingbox"),
            })
        return {"results": results, "count": len(results)}

    # ── Reverse: lat/lon → address + context ─────────────────

    def _reverse(self, params):
        lat, lon = self._coords(params)
        if lat is None:
            return {"error": "lat and lon are required"}

        nom = self._nominatim_reverse(lat, lon)
        fcc = self._fcc(lat, lon)

        result = {"lat": lat, "lon": lon}
        if nom:
            addr = nom.get("address", {})
            result.update({
                "display_name": nom.get("display_name"),
                "house_number": addr.get("house_number"),
                "road": addr.get("road"),
                "city": addr.get("city") or addr.get("town") or addr.get("village"),
                "county": addr.get("county"),
                "state": addr.get("state"),
                "postcode": addr.get("postcode"),
                "country": addr.get("country"),
                "country_code": addr.get("country_code", "").upper(),
                "osm_type": nom.get("type"),
            })
        if fcc:
            result.update({
                "fips_block": fcc.get("Block", {}).get("FIPS"),
                "census_county": fcc.get("County", {}).get("name"),
                "census_state": fcc.get("State", {}).get("name"),
                "congressional_district": fcc.get("Congressional", {}).get("districtId"),
            })
        return result

    # ── Parcel: full property data ────────────────────────────

    def _parcel(self, params):
        # Resolve coordinates (address or lat/lon)
        if "address" in params and "lat" not in params:
            geo = self._geocode({"address": params["address"]})
            if "error" in geo or not geo.get("results"):
                return {"error": "Could not geocode address"}
            top = geo["results"][0]
            lat, lon = top["lat"], top["lon"]
        else:
            lat, lon = self._coords(params)
            if lat is None:
                return {"error": "Provide address or lat+lon"}

        # Try Regrid first for premium parcel data
        regrid_key = params.get("regrid_key") or ""
        if regrid_key:
            regrid = self._regrid(lat, lon, regrid_key)
            if regrid and regrid.get("parcels", {}).get("features"):
                feat = regrid["parcels"]["features"][0]["properties"]
                return {
                    "source": "regrid",
                    "lat": lat, "lon": lon,
                    "apn": feat.get("parcelnumb") or feat.get("apn"),
                    "owner": feat.get("owner"),
                    "owner_mailing": feat.get("mailadd"),
                    "acreage": feat.get("ll_gisacre"),
                    "sqft": feat.get("ll_gissqft"),
                    "land_use": feat.get("usedesc") or feat.get("land_use"),
                    "zoning": feat.get("zoning"),
                    "assessed_value": feat.get("taxtotal"),
                    "year_built": feat.get("yrbuilt"),
                    "address": feat.get("siteadd"),
                    "city": feat.get("scity"),
                    "state": feat.get("state2"),
                    "zip": feat.get("szip"),
                }

        # Free fallback: Nominatim + FCC + Overpass
        base = self._reverse({"lat": lat, "lon": lon})
        osm  = self._nearby_raw(lat, lon, 200, tag=None)
        best = self._best_osm_feature(osm, lat, lon)

        return {
            "source": "nominatim+fcc+osm",
            "lat": lat, "lon": lon,
            **base,
            "land_use": best.get("landuse") or best.get("building") or best.get("natural"),
            "osm_tags": best,
            "note": "Add a Regrid API key (regrid_key param) for owner name, APN, and acreage.",
        }

    # ── Elevation ─────────────────────────────────────────────

    def _elevation(self, params):
        lat, lon = self._coords(params)
        if lat is None:
            return {"error": "lat and lon are required"}

        data = self._get(
            "https://api.open-elevation.com/api/v1/lookup",
            {"locations": f"{lat},{lon}"},
        )
        elev_m = data.get("results", [{}])[0].get("elevation")
        if elev_m is None:
            return {"error": "Elevation data unavailable"}
        return {
            "lat": lat, "lon": lon,
            "elevation_m": elev_m,
            "elevation_ft": round(elev_m * 3.28084, 1),
        }

    # ── Distance (Haversine) ──────────────────────────────────

    def _distance(self, params):
        lat1 = params.get("lat1"); lon1 = params.get("lon1")
        lat2 = params.get("lat2"); lon2 = params.get("lon2")
        if any(v is None for v in [lat1, lon1, lat2, lon2]):
            return {"error": "lat1, lon1, lat2, lon2 are all required"}

        km = self._haversine(float(lat1), float(lon1), float(lat2), float(lon2))
        return {
            "distance_km": round(km, 4),
            "distance_miles": round(km * 0.621371, 4),
            "distance_ft": round(km * 3280.84, 1),
            "from": {"lat": lat1, "lon": lon1},
            "to":   {"lat": lat2, "lon": lon2},
        }

    # ── Nearby OSM Features ───────────────────────────────────

    def _nearby(self, params):
        lat, lon = self._coords(params)
        if lat is None:
            return {"error": "lat and lon are required"}

        radius = int(params.get("radius_m", 400))
        tag    = params.get("tag")
        data   = self._nearby_raw(lat, lon, radius, tag)

        features = []
        for feat in (data.get("features") or []):
            props = feat.get("properties", {})
            geom  = feat.get("geometry", {})
            center = self._polygon_center(geom.get("coordinates", [[]])[0])
            dist_m = self._haversine(lat, lon, center[1], center[0]) * 1000 if center else None
            features.append({
                "tags": props,
                "land_use": props.get("landuse") or props.get("building") or props.get("natural"),
                "name": props.get("name"),
                "distance_m": round(dist_m, 1) if dist_m else None,
                "geometry_type": geom.get("type"),
            })

        features.sort(key=lambda x: x.get("distance_m") or 9999)
        return {"count": len(features), "features": features[:20]}

    # ── Internal API helpers ──────────────────────────────────

    def _nominatim_reverse(self, lat, lon):
        return self._get(
            "https://nominatim.openstreetmap.org/reverse",
            {"lat": str(lat), "lon": str(lon), "format": "json",
             "addressdetails": "1", "extratags": "1"},
        )

    def _fcc(self, lat, lon):
        return self._get(
            "https://geo.fcc.gov/api/census/block/find",
            {"latitude": str(lat), "longitude": str(lon), "format": "json"},
        )

    def _regrid(self, lat, lon, key):
        url = (
            f"https://app.regrid.com/api/v2/parcels/point"
            f"?lat={lat}&lon={lon}&token={key}&return_geometry=true&return_field_labels=true"
        )
        return self._get_raw(url)

    def _nearby_raw(self, lat, lon, radius, tag):
        if tag:
            tag_filter = f'["{tag}"]'
        else:
            tag_filter = '["landuse"],way(around:{r},{lat},{lon})["building"],way(around:{r},{lat},{lon})["natural"]'.format(
                r=radius, lat=lat, lon=lon
            )
            tag_filter = ""

        query = f"""
[out:json][timeout:20];
(
  way(around:{radius},{lat},{lon})["landuse"];
  way(around:{radius},{lat},{lon})["building"];
  way(around:{radius},{lat},{lon})["natural"~"^(wood|water|grassland|scrub)$"];
  way(around:{radius},{lat},{lon})["boundary"="cadastral"];
);
out body;
>;
out skel qt;
"""
        body = "data=" + urllib.parse.quote(query)
        return self._post("https://overpass-api.de/api/interpreter", body) or {}

    # ── Low-level HTTP ────────────────────────────────────────

    def _get(self, url, params=None):
        if params:
            url = url + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": "txtai-gis/1.0", "Accept-Language": "en"})
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return json.loads(resp.read().decode())
        except Exception:
            return None

    def _get_raw(self, url):
        return self._get(url)

    def _post(self, url, body):
        data = body.encode()
        req  = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        req.add_header("User-Agent", "txtai-gis/1.0")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = json.loads(resp.read().decode())
                return self._osm_to_geojson(raw)
        except Exception:
            return None

    # ── Geometry helpers ──────────────────────────────────────

    @staticmethod
    def _haversine(lat1, lon1, lat2, lon2):
        R = 6371.0
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
        return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    @staticmethod
    def _coords(params):
        lat = params.get("lat"); lon = params.get("lon")
        if lat is None or lon is None:
            return None, None
        return float(lat), float(lon)

    @staticmethod
    def _polygon_center(ring):
        if not ring:
            return None
        lons = [p[0] for p in ring if len(p) >= 2]
        lats = [p[1] for p in ring if len(p) >= 2]
        if not lons:
            return None
        return [sum(lons) / len(lons), sum(lats) / len(lats)]

    @staticmethod
    def _best_osm_feature(geojson, lat, lon):
        features = (geojson or {}).get("features", [])
        if not features:
            return {}
        return features[0].get("properties", {})

    @staticmethod
    def _osm_to_geojson(osm):
        nodes = {}
        features = []
        for el in osm.get("elements", []):
            if el.get("type") == "node":
                nodes[el["id"]] = [el.get("lon", 0), el.get("lat", 0)]
        for el in osm.get("elements", []):
            if el.get("type") == "way" and el.get("nodes"):
                coords = [nodes[n] for n in el["nodes"] if n in nodes]
                if len(coords) < 3:
                    continue
                if coords[0] != coords[-1]:
                    coords.append(coords[0])
                features.append({
                    "type": "Feature",
                    "properties": el.get("tags", {}),
                    "geometry": {"type": "Polygon", "coordinates": [coords]},
                })
        return {"type": "FeatureCollection", "features": features}
