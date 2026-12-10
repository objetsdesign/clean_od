/* Éditeur Word dans le navigateur (SuperDoc) pour Odoo Documents. */
(function () {
    "use strict";

    var app = document.getElementById("wd_app");
    var statusEl = document.getElementById("wd_status");
    var saveBtn = document.getElementById("wd_save");
    var cfg = app.dataset;
    var canWrite = cfg.canWrite === "1";
    var superdoc = null;
    var dirty = false;
    var saving = false;

    function setStatus(text) { statusEl.textContent = text; }

    function markDirty() {
        if (!canWrite || !superdoc) { return; }
        if (!dirty) {
            dirty = true;
            setStatus("Modifications non enregistrées");
        }
        if (saveBtn) { saveBtn.disabled = false; }
    }

    function showError(message) {
        var box = document.createElement("div");
        box.className = "wd_error";
        box.textContent = message;
        document.getElementById("wd_editor_wrap").replaceChildren(box);
        setStatus("Erreur");
    }

    function save() {
        if (!superdoc || saving || !canWrite) { return; }
        saving = true;
        if (saveBtn) { saveBtn.disabled = true; }
        setStatus("Enregistrement…");
        Promise.resolve(superdoc.export({ triggerDownload: false }))
            .then(function (blob) {
                return fetch(cfg.saveUrl, {
                    method: "POST",
                    credentials: "same-origin",
                    headers: { "Content-Type": "application/octet-stream" },
                    body: blob,
                });
            })
            .then(function (response) {
                return response.json().then(function (data) {
                    if (!response.ok || !data.ok) {
                        throw new Error((data && data.error) || ("HTTP " + response.status));
                    }
                });
            })
            .then(function () {
                dirty = false;
                var now = new Date();
                setStatus("Enregistré dans Odoo à " + now.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }));
            })
            .catch(function (err) {
                setStatus("Échec de l'enregistrement : " + err.message);
                if (saveBtn) { saveBtn.disabled = false; }
            })
            .finally(function () { saving = false; });
    }

    // Ctrl+S / Cmd+S
    document.addEventListener("keydown", function (ev) {
        if ((ev.ctrlKey || ev.metaKey) && (ev.key === "s" || ev.key === "S")) {
            ev.preventDefault();
            save();
        }
    }, true);

    // Toute saisie dans l'éditeur ou clic dans la barre d'outils = modification possible
    ["input", "keyup", "paste", "cut", "drop"].forEach(function (name) {
        document.getElementById("wd_editor_wrap").addEventListener(name, function (ev) {
            if (name === "keyup" && (ev.ctrlKey || ev.metaKey || ev.key.length > 1 && ev.key !== "Backspace" && ev.key !== "Delete" && ev.key !== "Enter")) { return; }
            markDirty();
        }, true);
    });
    document.getElementById("wd_toolbar").addEventListener("click", function () { markDirty(); }, true);

    if (saveBtn) { saveBtn.addEventListener("click", save); }

    window.addEventListener("beforeunload", function (ev) {
        if (dirty) { ev.preventDefault(); ev.returnValue = ""; }
    });

    var SuperDocClass = window.SuperDoc && (typeof window.SuperDoc === "function" ? window.SuperDoc : window.SuperDoc.SuperDoc);
    if (!SuperDocClass) {
        showError("L'éditeur Word n'a pas pu être chargé (fichier superdoc.min.js manquant).");
        return;
    }

    fetch(cfg.fileUrl, { credentials: "same-origin" })
        .then(function (response) {
            if (!response.ok) { throw new Error("HTTP " + response.status); }
            return response.blob();
        })
        .then(function (blob) {
            var file = new File([blob], cfg.docName || "document.docx", {
                type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            });
            superdoc = new SuperDocClass({
                selector: "#wd_editor",
                document: file,
                documentMode: canWrite ? "editing" : "viewing",
                user: { name: cfg.userName || "Utilisateur", email: cfg.userEmail || "" },
                ui: { toolbar: { container: "#wd_toolbar" } },
                telemetry: { enabled: false },
                onReady: function () {
                    setStatus(canWrite ? "Prêt – Ctrl+S pour enregistrer dans Odoo" : "Lecture seule");
                },
            });
            window.wdSuperDoc = superdoc;
        })
        .catch(function (err) {
            showError("Impossible d'ouvrir le document : " + err.message);
        });
})();
