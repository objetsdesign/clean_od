/* Éditeur Word dans le navigateur (SuperDoc) pour Odoo Documents. */
(function () {
    "use strict";

    var app = document.getElementById("wd_app");
    var statusEl = document.getElementById("wd_status");
    var saveBtn = document.getElementById("wd_save");
    var cfg = app.dataset;
    var canWrite = cfg.canWrite === "1";
    var superdoc = null;
    var embedded = cfg.embedded === "1";
    var dirty = false;
    var saving = false;
    var pendingSave = false;
    var autosaveTimer = null;
    var AUTOSAVE_DELAY = 2000;

    function setStatus(text) { statusEl.textContent = text; }

    function markDirty() {
        if (!canWrite || !superdoc) { return; }
        if (!dirty) {
            dirty = true;
            setStatus("Modifications non enregistrées");
        }
        if (saveBtn) { saveBtn.disabled = false; }
        // Enregistrement automatique (comme Word 365)
        clearTimeout(autosaveTimer);
        autosaveTimer = setTimeout(function () { save(true); }, AUTOSAVE_DELAY);
    }

    function showError(message) {
        var box = document.createElement("div");
        box.className = "wd_error";
        box.textContent = message;
        document.getElementById("wd_editor_wrap").replaceChildren(box);
        setStatus("Erreur");
    }

    function save(isAutosave) {
        if (!superdoc || !canWrite) { return Promise.resolve(); }
        if (saving) { pendingSave = true; return Promise.resolve(); }
        if (isAutosave && !dirty) { return Promise.resolve(); }
        clearTimeout(autosaveTimer);
        dirty = false;
        saving = true;
        if (saveBtn) { saveBtn.disabled = true; }
        setStatus("Enregistrement…");
        return Promise.resolve(superdoc.export({ triggerDownload: false }))
            .then(function (blob) {
                return fetch(cfg.saveUrl + (isAutosave ? "&autosave=1" : ""), {
                    keepalive: blob.size < 60000,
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
                var now = new Date();
                if (saveBtn && !dirty) { saveBtn.disabled = true; }
                setStatus("Enregistré dans Odoo à " + now.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }));
            })
            .catch(function (err) {
                dirty = true;
                setStatus("Échec de l'enregistrement : " + err.message);
                if (saveBtn) { saveBtn.disabled = false; }
            })
            .finally(function () {
                saving = false;
                if (pendingSave || dirty) {
                    pendingSave = false;
                    if (dirty) { save(true); }
                }
            });
    }

    function closeEditor(ev) {
        if (ev) { ev.preventDefault(); }
        var leave = function () {
            if (embedded && window.parent !== window) {
                window.parent.postMessage({ type: "wd_close" }, window.location.origin);
            } else {
                window.location.href = cfg.backUrl;
            }
        };
        if (dirty || saving) {
            setStatus("Enregistrement avant fermeture…");
            var waitSaved = function () {
                if (saving) { setTimeout(waitSaved, 200); return; }
                if (dirty) { save(false).then(waitSaved); return; }
                leave();
            };
            if (!saving) { save(false).then(waitSaved); } else { waitSaved(); }
        } else {
            leave();
        }
    }

    window.wdEditor = { save: function () { return save(false); }, close: closeEditor, markDirty: markDirty, setStatus: setStatus };
    document.getElementById("wd_close").addEventListener("click", closeEditor);
    document.getElementById("wd_back").addEventListener("click", closeEditor);
    if (embedded) { document.getElementById("wd_back").style.display = "none"; }

    // Odoo demande un dernier enregistrement quand on quitte l'écran par le menu
    window.addEventListener("message", function (ev) {
        if (ev.origin === window.location.origin && ev.data && ev.data.type === "wd_save_now" && dirty) {
            save(false);
        }
    });

    // Ctrl+S / Cmd+S
    document.addEventListener("keydown", function (ev) {
        if ((ev.ctrlKey || ev.metaKey) && (ev.key === "s" || ev.key === "S")) {
            ev.preventDefault();
            save(false);
        }
    }, true);

    // Toute saisie dans l'éditeur ou clic dans la barre d'outils = modification possible
    ["input", "keyup", "paste", "cut", "drop"].forEach(function (name) {
        document.getElementById("wd_editor_wrap").addEventListener(name, function (ev) {
            if (name === "keyup" && (ev.ctrlKey || ev.metaKey || ev.key.length > 1 && ev.key !== "Backspace" && ev.key !== "Delete" && ev.key !== "Enter")) { return; }
            markDirty();
        }, true);
    });
    document.getElementById("wd_ribbon").addEventListener("click", function (ev) {
        if (ev.target.closest("[data-dirty]")) { markDirty(); }
    }, true);

    if (saveBtn) { saveBtn.addEventListener("click", function () { save(false); }); }

    window.addEventListener("beforeunload", function (ev) {
        if (dirty) { ev.preventDefault(); ev.returnValue = ""; }
    });

    var SuperDocClass = window.SuperDoc && (typeof window.SuperDoc === "function" ? window.SuperDoc : window.SuperDoc.SuperDoc);
    if (!SuperDocClass) {
        showError("L'éditeur Word n'a pas pu être chargé (fichier superdoc.min.js manquant).");
        return;
    }

    var repairTried = false;
    var opened = false;

    function resetEditor() {
        try { if (superdoc && superdoc.destroy) { superdoc.destroy(); } } catch (e) { /* ignore */ }
        superdoc = null;
        var wrap = document.getElementById("wd_editor_wrap");
        var fresh = document.createElement("div");
        fresh.id = "wd_editor";
        wrap.replaceChildren(fresh);

    }

    function onOpenFailure(reason) {
        if (opened) {
            console.error("Éditeur Word :", reason);
            return;
        }
        console.error("Éditeur Word – ouverture impossible :", reason);
        var text = String((reason && reason.message) || reason || "");
        if (/DOCX Engine|runtime is unavailable|dynamically imported module|Failed to fetch/i.test(text)) {
            // Le problème vient du moteur de l'éditeur, pas du fichier : inutile de le réparer.
            resetEditor();
            showError("Le moteur de l'éditeur Word n'a pas pu être chargé sur ce poste " +
                      "(accès à Internet, pare-feu, proxy ou antivirus). Solution : un administrateur " +
                      "clique sur « Installer le moteur sur le serveur » dans Documents > Word > Paramètres, " +
                      "puis rechargez cette page.");
            return;
        }
        if (!repairTried) {
            repairTried = true;
            setStatus("Le fichier ne s'ouvre pas tel quel, réparation sur le serveur…");
            resetEditor();
            openDocument(cfg.fileUrl + "?repair=1");
            return;
        }
        resetEditor();
        showError("Ce document ne peut pas être ouvert dans l'éditeur. " +
                  "Raison : " + (reason && reason.message ? reason.message : String(reason || "inconnue")) +
                  (reason && reason.cause ? " (" + (reason.cause.message || reason.cause) + ")" : "") +
                  ". Utilisez « Télécharger » pour l'ouvrir sur votre poste.");
    }

    function openDocument(url) {
        fetch(url, { credentials: "same-origin" })
            .then(function (response) {
                if (!response.ok) {
                    return response.text().then(function (text) {
                        var msg = "HTTP " + response.status;
                        try { msg = JSON.parse(text).error || msg; } catch (e) { /* texte brut */ }
                        throw new Error(msg);
                    });
                }
                return response.blob();
            })
            .then(function (blob) {
                if (!blob.size) { throw new Error("fichier vide"); }
                var file = new File([blob], cfg.docName || "document.docx", {
                    type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                });
                superdoc = new SuperDocClass({
                    selector: "#wd_editor",
                    document: file,
                    documentMode: canWrite ? "editing" : "viewing",
                    user: { name: cfg.userName || "Utilisateur", email: cfg.userEmail || "" },
                    telemetry: { enabled: false },
                    onReady: function () {
                        opened = true;
                        try { superdoc.ui.commands.executeAsync("measurement-unit", "cm"); } catch (e) { /* ignore */ }
                        document.dispatchEvent(new CustomEvent("wd:ready", { detail: { superdoc: superdoc, canWrite: canWrite } }));
                        setStatus(canWrite ? (repairTried ? "Fichier réparé – enregistrement automatique dans Odoo"
                                                          : "Enregistrement automatique dans Odoo")
                                           : "Lecture seule");
                        if (repairTried && canWrite) { markDirty(); }
                    },
                    onEditorUpdate: function () { if (opened) { markDirty(); } },
                    onException: function (payload) {
                        onOpenFailure(payload && (payload.error || payload));
                    },
                    onContentError: function (payload) {
                        onOpenFailure(payload && (payload.error || payload));
                    },
                });
                window.wdSuperDoc = superdoc;
            })
            .catch(function (err) {
                if (!repairTried) { onOpenFailure(err); return; }
                showError("Ce document ne peut pas être ouvert : le fichier est endommagé ou n'est pas un " +
                          "vrai document Word. Essayez « Télécharger » pour l'ouvrir sur votre poste. " +
                          "(Détail : " + err.message + ")");
            });
    }

    openDocument(cfg.fileUrl);
})();
