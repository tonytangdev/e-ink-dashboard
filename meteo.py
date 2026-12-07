"""Météo : récupération Open-Meteo (gratuit, sans clé) + icônes SVG e-ink."""

import json
import os
import urllib.request

LAT = float(os.environ.get("METEO_LAT", "48.8566"))
LON = float(os.environ.get("METEO_LON", "2.3522"))
TZ = os.environ.get("METEO_TZ", "Europe/Paris")


def fetch_forecast():
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={LAT}&longitude={LON}&timezone={TZ}&forecast_days=7"
        "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,"
        "precipitation_probability_max,precipitation_sum,wind_speed_10m_max"
    )
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.load(r)


def mock_forecast(today):
    """Données factices pour tester le rendu sans réseau."""
    from datetime import timedelta
    return {
        "current": {"temperature_2m": 6.4, "apparent_temperature": 3.1,
                    "weather_code": 3, "wind_speed_10m": 14},
        "daily": {
            "time": [(today + timedelta(days=i)).isoformat() for i in range(7)],
            "weather_code": [3, 61, 80, 2, 0, 71, 95],
            "temperature_2m_max": [8.1, 9.4, 7.2, 6.0, 5.3, 1.8, 10.2],
            "temperature_2m_min": [3.2, 5.0, 4.1, 0.4, -1.6, -2.3, 6.1],
            "precipitation_probability_max": [10, 85, 70, 15, 0, 60, 90],
            "precipitation_sum": [0, 6.2, 3.1, 0, 0, 1.4, 12.0],
            "wind_speed_10m_max": [18, 32, 27, 12, 9, 15, 45],
        },
    }


CLOUD = ('<path d="M30 74h44a16 16 0 0 0 0-32 22 22 0 0 0-42-4 18 18 0 0 0-2 36z" '
         'fill="#fff" stroke="#000" stroke-width="6" stroke-linejoin="round"/>')
SUN_RAYS = "".join(
    f'<line x1="50" y1="8" x2="50" y2="20" transform="rotate({a} 50 50)" '
    f'stroke="#000" stroke-width="6" stroke-linecap="round"/>'
    for a in range(0, 360, 45)
)


def icon(code, size):
    if code == 0:
        body = SUN_RAYS + '<circle cx="50" cy="50" r="18" fill="#000"/>'
    elif code in (1, 2):
        body = (f'<g transform="translate(2 0) scale(.62)">{SUN_RAYS}'
                '<circle cx="50" cy="50" r="18" fill="#000"/></g>'
                f'<g transform="translate(14 22) scale(.86)">{CLOUD}</g>')
    elif code == 3:
        body = f'<g transform="translate(0 4)">{CLOUD}</g>'
    elif code in (45, 48):
        body = "".join(
            f'<line x1="{14 + o}" y1="{y}" x2="{86 - o}" y2="{y}" stroke="#000" '
            f'stroke-width="7" stroke-linecap="round"/>'
            for y, o in ((34, 6), (52, 0), (70, 10))
        )
    elif code in (71, 73, 75, 77, 85, 86):
        body = (f'<g transform="translate(0 -10)">{CLOUD}</g>'
                + "".join(f'<circle cx="{x}" cy="{y}" r="5" fill="#000"/>'
                          for x, y in ((34, 82), (52, 92), (70, 82))))
    elif code >= 95:
        body = (f'<g transform="translate(0 -12)">{CLOUD}</g>'
                '<path d="M54 60 40 82h12l-6 18 18-26H52l6-14z" fill="#000"/>')
    else:  # bruine / pluie / averses
        body = (f'<g transform="translate(0 -10)">{CLOUD}</g>'
                + "".join(f'<line x1="{x}" y1="74" x2="{x - 6}" y2="92" stroke="#000" '
                          f'stroke-width="6" stroke-linecap="round"/>'
                          for x in (36, 54, 72)))
    return f'<svg width="{size}" height="{size}" viewBox="0 0 100 100">{body}</svg>'


def label(code):
    if code == 0: return "Ensoleillé"
    if code in (1, 2): return "Éclaircies"
    if code == 3: return "Couvert"
    if code in (45, 48): return "Brouillard"
    if 51 <= code <= 57: return "Bruine"
    if 61 <= code <= 67: return "Pluie"
    if 71 <= code <= 77: return "Neige"
    if 80 <= code <= 82: return "Averses"
    if code in (85, 86): return "Averses de neige"
    if code >= 95: return "Orage"
    return "—"
