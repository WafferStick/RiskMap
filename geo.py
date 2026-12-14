"""
Distances on the Earth's surface.

The map gives places as latitude and longitude. To say "this earthquake was
263 km from Doha" we need the distance between two such points along the
curved surface, which the haversine formula gives.
"""

import math

EARTH_RADIUS_KM = 6371.0   # the average radius; accurate to about 0.5%


def distance_km(lat1, lng1, lat2, lng2):
    """Great-circle distance between two points, in kilometres."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def earthquakes_near(location, earthquakes, radius_km):
    """Facts about the earthquakes around one place.

    Returns {"nearest": {...earthquake, "distance_km": ...} or None,
             "within_radius": number of earthquakes within radius_km,
             "radius_km": radius_km}
    """
    nearest, nearest_distance, within = None, None, 0
    for quake in earthquakes:
        distance = distance_km(location["lat"], location["lng"], quake["lat"], quake["lng"])
        if distance <= radius_km:
            within += 1
        if nearest_distance is None or distance < nearest_distance:
            nearest, nearest_distance = quake, distance
    return {
        "nearest": dict(nearest, distance_km=round(nearest_distance)) if nearest else None,
        "within_radius": within,
        "radius_km": radius_km,
    }
