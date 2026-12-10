/* Doit être chargé AVANT superdoc.min.js : permet d'héberger soi-même le moteur DOCX. */
(function () {
    "use strict";
    var meta = document.querySelector('meta[name="superdoc-engine-url"]');
    if (meta && meta.content) {
        window.SUPERDOC_ENGINE_CDN_BASE_URL = meta.content;
    }
})();
