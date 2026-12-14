"""
RiskMap Flask application.

app.py only deals with the web: which URL does what, and what is sent back.
The maths lives in risk_calculator.py, file reading in data_loader.py and
statistics/filtering in analysis.py.

Run it with:  python app.py   then open http://127.0.0.1:5000
"""

import os
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from analysis import assess_zones, dashboard_summary, filter_zones, find_zone
from data_loader import DatasetError, load_earthquakes, load_model_config, load_zones
from risk_calculator import INDICATORS, RiskInputError, assess

PROJECT_FOLDER = Path(__file__).resolve().parent

# Tiles for the map come from OpenStreetMap; everything else is served locally.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "img-src 'self' data: https://tile.openstreetmap.org; "
    "script-src 'self'; style-src 'self'; connect-src 'self'; "
    "font-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)


def create_app(test_config=None):
    """Build and configure the Flask app (tests pass their own settings)."""
    app = Flask(__name__)
    app.config.update(
        ZONES_PATH=os.environ.get("RISKMAP_ZONES_PATH", str(PROJECT_FOLDER / "data" / "zones.json")),
        MODEL_PATH=os.environ.get("RISKMAP_MODEL_PATH", str(PROJECT_FOLDER / "data" / "model_config.json")),
        EARTHQUAKES_PATH=os.environ.get("RISKMAP_EARTHQUAKES_PATH", str(PROJECT_FOLDER / "data" / "earthquakes.json")),
        JSON_SORT_KEYS=False,
        MAX_CONTENT_LENGTH=16 * 1024,  # the score form only ever sends a few numbers
    )
    if test_config:
        app.config.update(test_config)
    app.json.sort_keys = False

    def load_quakes_or_none():
        """The earthquake list is extra context: if its file is missing or
        broken, the scores still work and the page says the layer is missing."""
        try:
            return load_earthquakes(app.config["EARTHQUAKES_PATH"])
        except DatasetError as error:
            return None, {"error": str(error)}

    def load_everything():
        """Read the files and score every zone. Done fresh on each request, so
        edits to the JSON files show up after a page refresh."""
        model = load_model_config(app.config["MODEL_PATH"])
        zones, problems, dataset_info = load_zones(app.config["ZONES_PATH"])
        quakes, _ = load_quakes_or_none()
        results = assess_zones(zones, model["weights"], model["thresholds"], quakes)
        return model, results, problems, dataset_info

    def data_block(dataset_info):
        """Where the data came from, sent with every answer that has numbers in it."""
        return {
            "simulated": bool(dataset_info.get("simulated", False)),
            "retrieved": dataset_info.get("retrieved"),
            "notice": dataset_info.get("notice", ""),
            "sources": dataset_info.get("sources", []),
        }

    # ------------------------------------------------------------------ pages
    @app.get("/")
    def index():
        return render_template("index.html")

    # -------------------------------------------------------------- JSON API
    @app.get("/api/model")
    def api_model():
        model = load_model_config(app.config["MODEL_PATH"])
        return jsonify({
            "indicators": INDICATORS,
            "weights": model["weights"],
            "thresholds": model["thresholds"],
            "notice": ("The peril values are real. These weights and thresholds are an illustrative "
                       "way of combining them, not an actuarial or pricing model."),
        })

    @app.get("/api/zones")
    def api_zones():
        _, results, problems, dataset_info = load_everything()
        category = request.args.get("category", "all")
        query = request.args.get("q", "")
        sort = request.args.get("sort") or None
        try:
            zones = filter_zones(results, category, query, sort)
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        return jsonify({
            "data": data_block(dataset_info),
            "filters": {"category": category, "q": query, "sort": sort},
            "count": len(zones),
            "total": len(results),
            "zones": zones,
            "problems": problems,
        })

    @app.get("/api/zones/<zone_id>")
    def api_zone(zone_id):
        _, results, _, dataset_info = load_everything()
        zone = find_zone(results, zone_id)
        if zone is None:
            return jsonify({"error": f"No country has the identifier {zone_id!r}."}), 404
        return jsonify({"data": data_block(dataset_info), "zone": zone})

    @app.get("/api/summary")
    def api_summary():
        model, results, problems, dataset_info = load_everything()
        return jsonify({
            "data": data_block(dataset_info),
            "summary": dashboard_summary(results),
            "thresholds": model["thresholds"],
            "problems": problems,
        })

    @app.post("/api/score")
    def api_score():
        """Score values typed into the "Try the engine" form."""
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Send the indicator values as JSON."}), 400
        model = load_model_config(app.config["MODEL_PATH"])
        try:
            result = assess(data.get("indicators"), "Your test values", model["weights"], model["thresholds"])
        except RiskInputError as error:
            return jsonify({"error": "Some values need fixing.", "fields": error.errors}), 422
        return jsonify({"result": result})

    @app.get("/api/earthquakes")
    def api_earthquakes():
        quakes, info = load_quakes_or_none()
        if quakes is None:
            return jsonify({"error": info["error"]}), 503
        return jsonify({
            "source": "USGS Earthquake Catalog",
            "retrieved": info["retrieved"],
            "query": info["query"],
            "skipped": info["skipped"],
            "count": len(quakes),
            "earthquakes": quakes,
        })

    # ---------------------------------------------------------------- errors
    @app.errorhandler(DatasetError)
    def dataset_error(error):
        # The data cannot be trusted, so send an explanation instead of numbers.
        return jsonify({"error": str(error)}), 503

    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "That API address does not exist."}), 404
        return render_template("index.html", not_found=True), 404

    @app.errorhandler(405)
    def method_not_allowed(error):
        return jsonify({"error": "That method is not allowed here."}), 405

    @app.errorhandler(413)
    def too_large(error):
        return jsonify({"error": "The request was too large."}), 413

    @app.errorhandler(500)
    def server_error(error):
        # Details go to the terminal log, never to the user.
        return jsonify({"error": "Something went wrong on the server."}), 500

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app


app = create_app()

if __name__ == "__main__":
    # Debug mode is off unless you deliberately set RISKMAP_DEBUG=1.
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("RISKMAP_DEBUG") == "1")
