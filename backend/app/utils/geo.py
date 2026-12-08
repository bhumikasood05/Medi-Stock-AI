"""Geographic distance and last-mile transit time utilities."""

import math


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two coordinates."""
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(earth_radius_km * c, 2)


def estimate_transit_days(distance_km: float, avg_speed_kmh: float = 35.0) -> int:
    """Estimate conservative road transit days for last-mile rural redistribution."""
    if distance_km <= 0:
        return 1
    travel_hours = distance_km / max(avg_speed_kmh, 5.0) + 2.0
    return max(1, math.ceil(travel_hours / 24.0))
