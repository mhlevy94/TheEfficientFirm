"""Google Places API (New) text search: the Lead finder page and the prospect-list builder."""
from __future__ import annotations

import re

import requests

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ",".join([
    "places.id", "places.displayName", "places.formattedAddress", "places.location",
    "places.nationalPhoneNumber", "places.websiteUri", "places.primaryTypeDisplayName",
    "places.businessStatus", "places.userRatingCount", "places.primaryType", "nextPageToken",
])


class PlacesError(RuntimeError):
    pass


class QuotaExceeded(PlacesError):
    """Google's per-day (or per-minute) request limit for the project was hit."""


def search(api_key: str, query: str, lat: float, lon: float, radius_m: float = 16000,
           max_pages: int = 3) -> list[dict]:
    """Return up to 60 places near (lat, lon) matching the query."""
    out: list[dict] = []
    body = {
        "textQuery": query,
        "pageSize": 20,
        "locationBias": {"circle": {"center": {"latitude": lat, "longitude": lon}, "radius": radius_m}},
    }
    headers = {"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": FIELDS}
    for _ in range(max_pages):
        r = requests.post(SEARCH_URL, json=body, headers=headers, timeout=20)
        if r.status_code == 429:
            raise QuotaExceeded(r.text[:300])
        if r.status_code != 200:
            raise PlacesError(f"Google Places returned {r.status_code}: {r.text[:300]}")
        data = r.json()
        for p in data.get("places", []):
            if p.get("businessStatus") not in (None, "OPERATIONAL"):
                continue
            addr = p.get("formattedAddress", "").replace(", USA", "")
            m = re.search(r",\s*([^,]+),\s*FL", addr)
            out.append({
                "place_id": p.get("id"),
                "name": (p.get("displayName") or {}).get("text"),
                "address": addr,
                "town": m.group(1).strip() if m else None,
                "lat": (p.get("location") or {}).get("latitude"),
                "lon": (p.get("location") or {}).get("longitude"),
                "phone": p.get("nationalPhoneNumber"),
                "website": p.get("websiteUri"),
                "type": (p.get("primaryTypeDisplayName") or {}).get("text"),
                "primary_type": p.get("primaryType"),
                # Used only to estimate firm size (more clients served -> bigger office); never displayed.
                "review_count": p.get("userRatingCount") or 0,
            })
        token = data.get("nextPageToken")
        if not token:
            break
        body = {"textQuery": query, "pageSize": 20, "pageToken": token,
                "locationBias": body["locationBias"]}
    return out


def normalize_phone(p: str | None) -> str:
    return re.sub(r"\D", "", p or "")[-10:]


def normalize_site(u: str | None) -> str:
    u = (u or "").lower()
    u = re.sub(r"^https?://", "", u)
    u = re.sub(r"^www\.", "", u)
    return u.split("/")[0]
