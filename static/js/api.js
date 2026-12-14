/* api.js: talking to the Flask server.
   Every request goes through getJSON/postJSON, so errors are handled the same way everywhere. */

const RiskApi = (() => {
  // An error with a message that is safe to show to people.
  class ApiError extends Error {
    constructor(message, status, body) {
      super(message);
      this.status = status;   // HTTP status code, or 0 if the server could not be reached
      this.body = body || {}; // the JSON the server sent back, if any
    }
  }

  async function request(url, options) {
    let response;
    try {
      response = await fetch(url, options);
    } catch (networkError) {
      throw new ApiError("Can't reach the RiskMap server. Check that python app.py is still running, then try again.", 0);
    }

    let body;
    try {
      body = await response.json();
    } catch (parseError) {
      throw new ApiError(`The server sent a reply that isn't valid JSON (status ${response.status}).`, response.status);
    }

    if (!response.ok) {
      throw new ApiError(body.error || `The server returned an error (status ${response.status}).`, response.status, body);
    }
    return body;
  }

  function getJSON(url) {
    return request(url, { headers: { Accept: "application/json" } });
  }

  function postJSON(url, data) {
    return request(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(data),
    });
  }

  return {
    ApiError,
    getModel: () => getJSON("/api/model"),
    getSummary: () => getJSON("/api/summary"),
    getZones: (filters) => getJSON("/api/zones?" + new URLSearchParams(filters).toString()),
    scoreValues: (indicators) => postJSON("/api/score", { indicators }),
    getEarthquakes: () => getJSON("/api/earthquakes"),
    getShapes: () => getJSON("/static/data/gulf_countries.geojson"),
  };
})();
