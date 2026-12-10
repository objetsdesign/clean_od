/* Doit être chargé AVANT superdoc.min.js : permet d'héberger soi-même le moteur DOCX. */
(function () {
    "use strict";
    var meta = document.querySelector('meta[name="superdoc-engine-url"]');
    if (meta && meta.content) {
        var url = meta.content;
        if (url.charAt(0) === "/") { url = window.location.origin + url; }
        window.SUPERDOC_ENGINE_CDN_BASE_URL = url;
    }
})();
