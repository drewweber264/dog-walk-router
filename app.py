"""Dog walk route optimizer - Flask backend.

Pipeline: geocode address -> pull walkable streets + green features from
OpenStreetMap (Overpass) -> build a cost-weighted graph (calmer streets and
tree/grass/park proximity lower the cost) -> Dijkstra out to the target
distance -> return the route as GeoJSON plus some walk stats.
"""
from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from routing.geocode import geocode_address, GeocodeError
from routing.overpass import fetch_osm_data, OverpassError
from routing.graph import build_graph
from routing.pathfind import find_routes, RoutingError

app = Flask(__name__, static_folder="static", static_url_path="")

MILES_TO_M = 1609.34
KM_TO_M = 1000.0
MAX_SEARCH_RADIUS_M = 4500.0


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.errorhandler(Exception)
def handle_unexpected_error(exc):
    if isinstance(exc, HTTPException):
        return exc
    app.logger.exception("Unhandled error in %s", request.path)
    return jsonify({"error": "Something went wrong on our end. Please try again."}), 500


@app.route("/api/route", methods=["POST"])
def api_route():
    body = request.get_json(silent=True) or {}
    address = (body.get("address") or "").strip()
    distance = body.get("distance")
    unit = body.get("unit", "mi")
    mode = body.get("mode", "roundtrip")

    if not address:
        return jsonify({"error": "Please enter an address."}), 400
    try:
        distance = float(distance)
        if distance <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "Please enter a positive walk distance."}), 400
    if mode not in ("roundtrip", "oneway"):
        return jsonify({"error": "Invalid mode."}), 400

    target_m = distance * (MILES_TO_M if unit == "mi" else KM_TO_M)
    if target_m > 15 * MILES_TO_M:
        return jsonify({"error": "That's a long walk - try something under 15 miles for now."}), 400

    try:
        lat, lon, display_name = geocode_address(address)
    except GeocodeError as exc:
        return jsonify({"error": str(exc)}), 400

    leg_m = target_m / 2 if mode == "roundtrip" else target_m
    search_radius = min(leg_m * 1.5 + 300, MAX_SEARCH_RADIUS_M)

    try:
        osm_data = fetch_osm_data(lat, lon, search_radius)
    except OverpassError as exc:
        return jsonify({"error": str(exc)}), 502

    graph = build_graph(osm_data)
    start_id, snap_dist_m = graph.find_nearest_node(lat, lon)
    if start_id is None:
        return jsonify({"error": "No walkable streets found near that address."}), 400

    try:
        candidates = find_routes(graph, start_id, target_m, mode, k=3)
    except RoutingError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "address": display_name,
        "start": [lon, lat],
        "mode": mode,
        "snap_distance_m": round(snap_dist_m, 1),
        "routes": candidates,
        "amenities": graph.amenity_points,
    })


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5055))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug)
