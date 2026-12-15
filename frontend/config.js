// API base address for every page. Loaded BEFORE js/api.js.
// The production address is NOT written in the code. On Vercel the build
// (scripts/stamp-version.js) replaces the placeholder below with the value of the
// MEDSCRIBE_API_BASE environment variable and stops the deploy if it is missing.
// To move the API: change that variable, redeploy, add the new origin to
// CORS_EXTRA_ORIGINS on the server and to connect-src in vercel.json.
(function () {
  var host = window.location.hostname;
  var isLocal = host === "localhost" || host === "127.0.0.1";
  var baked = "__MEDSCRIBE_API_BASE__";
  if (!window.MEDSCRIBE_API_BASE) {
    if (isLocal) window.MEDSCRIBE_API_BASE = "http://localhost:8000";
    else if (baked.indexOf("__") !== 0) window.MEDSCRIBE_API_BASE = baked;
    else console.error("API address not configured: set MEDSCRIBE_API_BASE and rebuild.");
  }
})();