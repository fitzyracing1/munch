#!/usr/bin/env python3
"""
Sun robot — cycles sun-data points and points the user toward shade
the moment they are taking too much sun.

Each echo cycle advances one hour of a clear-sky day. The predictive-echo
loop still owns motion; this layer owns the UV time series, the cumulative
dose, and the heading advice (walk 180° from the sun's azimuth).
"""

from __future__ import annotations

import json
import math
import urllib.request
from typing import Any, Dict, List, Optional

import numpy as np

from kit.chassis import EchoChassis, labeled_mission

# Cumulative UV-hours above this, or a single-hour UV index above HIGH_UV,
# means the user is getting too much sun.
DOSE_LIMIT = 3.0
HIGH_UV = 8.0
LAT_DEG = 34.05  # Los Angeles default — overridable
DECL_DEG = 15.0  # late-spring declination


def _cardinal(deg: float) -> str:
    names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
             "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return names[int((deg % 360) / 22.5 + 0.5) % 16]


def solar_point(hour: float, lat_deg: float = LAT_DEG, decl_deg: float = DECL_DEG) -> Dict[str, float]:
    """Clear-sky solar geometry + a UV-index approximation for one hour."""
    lat = math.radians(lat_deg)
    decl = math.radians(decl_deg)
    ha = math.radians(15.0 * (hour - 12.0))
    sin_el = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(ha)
    el = math.degrees(math.asin(max(-1.0, min(1.0, sin_el))))
    az = math.degrees(
        math.atan2(
            math.sin(ha),
            math.cos(ha) * math.sin(lat) - math.tan(decl) * math.cos(lat),
        )
    )
    azimuth = (az + 180.0) % 360.0  # 0 = north, clockwise
    if el <= 0:
        uv = 0.0
        irr = 0.0
    else:
        uv = max(0.0, 12.0 * (math.sin(math.radians(el)) ** 1.4))
        irr = max(0.0, 1000.0 * math.sin(math.radians(el)))
    shade = (azimuth + 180.0) % 360.0
    return {
        "hour": hour,
        "elevation_deg": round(el, 2),
        "azimuth_deg": round(azimuth, 1),
        "uv_index": round(uv, 2),
        "irradiance_wm2": round(irr, 1),
        "shade_heading_deg": round(shade, 1),
        "shade_cardinal": _cardinal(shade),
        "sun_cardinal": _cardinal(azimuth),
    }


def day_series(start: float = 6.0, stop: float = 19.0, step: float = 1.0) -> List[Dict[str, float]]:
    hours = np.arange(start, stop + 1e-9, step)
    return [solar_point(float(h)) for h in hours]


def fetch_open_meteo(lat: float = LAT_DEG, lon: float = -118.24, timeout: float = 4.0) -> Optional[List[Dict]]:
    """Optional live hourly UV. Returns None on any failure."""
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        "&hourly=uv_index,direct_radiation,shortwave_radiation"
        "&forecast_days=1&timezone=auto"
    )
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode())
        hourly = data.get("hourly") or {}
        times = hourly.get("time") or []
        uvs = hourly.get("uv_index") or []
        rad = hourly.get("direct_radiation") or []
        points = []
        for t, uv, r in zip(times, uvs, rad):
            hour = float(t[11:13])
            if hour < 6 or hour > 19:
                continue
            model = solar_point(hour)
            model["uv_index"] = round(float(uv if uv is not None else model["uv_index"]), 2)
            model["irradiance_wm2"] = round(float(r if r is not None else model["irradiance_wm2"]), 1)
            model["source"] = "open-meteo"
            points.append(model)
        return points or None
    except Exception:
        return None


def _compass(azimuth: float, shade: float) -> str:
    """Tiny compass: mark sun (*) and the walk-this-way heading (>)."""
    # 8-point ring: N NE E SE S SW W NW
    ring = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    sun_i = int((azimuth % 360) / 45 + 0.5) % 8
    sh_i = int((shade % 360) / 45 + 0.5) % 8
    cells = []
    for i, name in enumerate(ring):
        mark = "*" if i == sun_i else (">" if i == sh_i else " ")
        cells.append(f"{name}:{mark}")
    return "  ".join(cells)


class SunRobot(EchoChassis):
    kind = "sun"
    banner = "SUN ROBOT"

    def __init__(
        self,
        name: str = "Sun-01",
        live: bool = False,
        **kwargs,
    ):
        labels = [f"{h:02d}:00" for h in range(6, 20)]
        kwargs.setdefault("mission", labeled_mission("daylight_watch", labels, spacing=0.35))
        super().__init__(name, **kwargs)
        self.series = fetch_open_meteo() if live else None
        if not self.series:
            self.series = day_series()
        self.dose = 0.0
        self.too_much = False
        self.warned_at: Optional[int] = None

    def deliver(self, frame: Dict[str, Any], status: Any) -> Dict[str, Any]:
        point = self.series[min(self.cycle - 1, len(self.series) - 1)]
        self.dose += float(point["uv_index"]) * 0.25  # 15-min equivalent per cycle-hour
        too = point["uv_index"] >= HIGH_UV or self.dose >= DOSE_LIMIT
        if too and not self.too_much:
            self.warned_at = self.cycle
        self.too_much = self.too_much or too

        advice = (
            f"TOO MUCH SUN — walk {point['shade_heading_deg']:.0f}° "
            f"{point['shade_cardinal']} (away from sun at {point['sun_cardinal']})"
            if too
            else (
                f"exposure OK — sun {point['sun_cardinal']} "
                f"shade heading {point['shade_heading_deg']:.0f}° {point['shade_cardinal']} if it climbs"
            )
        )
        spoken = (
            f"too much sun seek shade heading {int(round(point['shade_heading_deg']))}"
            if too
            else f"sun safe heading {int(round(point['shade_heading_deg']))}"
        )
        voice_wav = self.speak(spoken, stem=f"sun_advice_{self.cycle:04d}")
        return {
            "sun": {
                **point,
                "dose_uvh": round(self.dose, 3),
                "too_much": too,
                "advice": advice,
                "compass": _compass(point["azimuth_deg"], point["shade_heading_deg"]),
                "announce": str(voice_wav),
            }
        }

    def render_delivery(self, frame: Dict[str, Any]) -> None:
        s = frame.get("sun") or {}
        flag = "⚠ TOO MUCH SUN" if s.get("too_much") else "ok"
        print(
            f"  sun           {s.get('hour', 0):04.1f}h  elev {s.get('elevation_deg')}°  "
            f"UV {s.get('uv_index')}  dose {s.get('dose_uvh')}  {flag}"
        )
        print(f"  compass       {s.get('compass')}")
        print(f"  point user    {s.get('advice')}")
