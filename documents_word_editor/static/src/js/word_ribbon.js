/*
 * Ruban type Microsoft Word (en français) pour l'éditeur Word d'Odoo.
 * S'appuie sur l'API de SuperDoc : superdoc.ui (commandes, styles, recherche,
 * commentaires, révisions, zoom) et superdoc.activeEditor.doc (mise en page,
 * notes de bas de page, table des matières, mise en forme).
 */
(function () {
    "use strict";

    const ribbonEl = document.getElementById("wd_ribbon");
    const tabsEl = document.getElementById("wd_tabs");
    const app = document.getElementById("wd_app");
    const canWriteAttr = app.dataset.canWrite === "1";
    const embedded = app.dataset.embedded === "1";
    const IN = 2.54; // cm par pouce

    let sd = null;      // instance SuperDoc
    let ui = null;      // superdoc.ui
    let C = null;       // superdoc.ui.commands
    const observers = [];
    let painterArmed = false;

    // ------------------------------------------------------------------ utilitaires
    function h(tag, attrs, ...children) {
        const el = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs || {})) {
            if (v === undefined || v === null || v === false) { continue; }
            if (k === "class") { el.className = v; }
            else if (k === "style") { el.style.cssText = v; }
            else if (k.startsWith("on")) { el.addEventListener(k.slice(2), v); }
            else if (k === "html") { el.innerHTML = v; }
            else { el.setAttribute(k, v === true ? "" : v); }
        }
        for (const c of children.flat()) {
            if (c === null || c === undefined || c === false) { continue; }
            el.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
        }
        return el;
    }
    const icon = (name, extra) => h("i", { class: "fa fa-" + name + (extra ? " " + extra : "") });
    const doc = () => sd && sd.activeEditor && sd.activeEditor.doc;
    const dirty = () => { if (window.wdEditor) { window.wdEditor.markDirty(); } };
    const status = (t) => { if (window.wdEditor) { window.wdEditor.setStatus(t); } };

    async function run(id, arg) {
        if (!C) { return false; }
        try {
            const res = await C.executeAsync(id, arg);
            if (res && res.success === false) { console.warn("Commande", id, res); }
            return res;
        } catch (err) {
            console.error("Commande", id, err);
            status("Action impossible : " + (err.message || err));
            return false;
        }
    }
    async function runDoc(fn, label) {
        try {
            const res = await fn(doc());
            if (res && res.success === false) {
                status((label || "Action") + " impossible");
                console.warn(label, res);
            } else {
                dirty();
            }
            return res;
        } catch (err) {
            console.error(label, err);
            status((label || "Action") + " impossible : " + (err.message || err));
            return false;
        }
    }
    async function sectionAddress() {
        const list = await doc().sections.list();
        return list.items[0].address;
    }
    function bindState(el, id, fn) {
        if (!C || !C.has || !C.has(id)) { el.classList.add("wd_unsupported"); return; }
        const cmd = C.get(id);
        const apply = (s) => {
            if (!s) { return; }
            el.classList.toggle("wd_active", !!s.active);
            if (fn) { fn(s); }
        };
        apply(cmd.getState());
        const un = cmd.observe(apply);
        if (typeof un === "function") { observers.push(un); }
    }

    // ------------------------------------------------------------------ menus déroulants
    let openMenu = null;
    function closeMenus() {
        if (openMenu) { openMenu.remove(); openMenu = null; }
    }
    document.addEventListener("mousedown", (ev) => {
        if (openMenu && !openMenu.contains(ev.target) && !ev.target.closest(".wd_dd")) { closeMenus(); }
    });
    document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { closeMenus(); closeDialog(); } });

    function showMenu(anchor, content, cls) {
        closeMenus();
        const r = anchor.getBoundingClientRect();
        const menu = h("div", { class: "wd_menu " + (cls || "") }, content);
        menu.style.left = Math.max(4, Math.min(r.left, window.innerWidth - 260)) + "px";
        menu.style.top = (r.bottom + 2) + "px";
        document.body.appendChild(menu);
        openMenu = menu;
        return menu;
    }
    function menuItem(label, onClick, opts) {
        opts = opts || {};
        return h("button", {
            class: "wd_mitem" + (opts.active ? " wd_active" : ""),
            style: opts.style,
            "data-dirty": opts.dirty ? "1" : null,
            onmousedown: (ev) => ev.preventDefault(),
            onclick: async () => { closeMenus(); await onClick(); if (opts.dirty) { dirty(); } },
        }, opts.icon ? icon(opts.icon) : null, h("span", {}, label), opts.hint ? h("small", {}, opts.hint) : null);
    }

    // ------------------------------------------------------------------ boutons
    function btn(o) {
        const el = h("button", {
            class: "wd_btn " + (o.large ? "wd_large" : "wd_small") + (o.cls ? " " + o.cls : "") + (o.menu ? " wd_dd" : ""),
            title: o.title || o.label,
            "data-dirty": o.dirty ? "1" : null,
            disabled: o.write && !canWriteAttr ? true : null,
            onmousedown: (ev) => ev.preventDefault(), // garder la sélection dans le document
            onclick: async (ev) => {
                if (o.menu) {
                    if (openMenu && openMenu._anchor === el) { closeMenus(); return; }
                    const m = showMenu(el, o.menu(), o.menuClass);
                    m._anchor = el;
                    return;
                }
                if (o.action) { await o.action(ev, el); }
                else if (o.cmd) { await run(o.cmd, typeof o.arg === "function" ? o.arg() : o.arg); }
            },
        },
        o.icon ? (typeof o.icon === "string" ? icon(o.icon) : o.icon) : null,
        o.large || o.showLabel ? h("span", { class: "wd_lbl" }, o.label) : null,
        o.menu ? icon("caret-down", "wd_caret") : null);
        if (o.state) { bindState(el, o.state === true ? o.cmd : o.state, o.onState); }
        return el;
    }
    const group = (label, ...rows) => h("div", { class: "wd_group" },
        h("div", { class: "wd_gbody" }, rows), h("div", { class: "wd_glabel" }, label));
    const row = (...items) => h("div", { class: "wd_row" }, items);
    const col = (...items) => h("div", { class: "wd_col" }, items);
    const sep = () => h("span", { class: "wd_sep" });

    // ------------------------------------------------------------------ boîtes de dialogue
    let dialogEl = null;
    function closeDialog() { if (dialogEl) { dialogEl.remove(); dialogEl = null; } }
    function dialog(title, fields, onOk, okLabel) {
        closeDialog();
        const inputs = {};
        const body = fields.map((f) => {
            const input = h("input", { type: f.type || "text", value: f.value !== undefined ? f.value : "", step: f.step, min: f.min, placeholder: f.placeholder || "" });
            inputs[f.name] = input;
            return h("label", { class: "wd_field" }, h("span", {}, f.label), input);
        });
        const ok = async () => {
            const values = {};
            for (const k in inputs) { values[k] = inputs[k].value; }
            closeDialog();
            await onOk(values);
        };
        dialogEl = h("div", { class: "wd_overlay", onmousedown: (ev) => { if (ev.target === dialogEl) { closeDialog(); } } },
            h("div", { class: "wd_dialog" },
                h("div", { class: "wd_dtitle" }, title, h("button", { class: "wd_x", onclick: closeDialog }, icon("times"))),
                h("div", { class: "wd_dbody", onkeydown: (ev) => { if (ev.key === "Enter") { ok(); } } }, body),
                h("div", { class: "wd_dfoot" },
                    h("button", { class: "wd_dbtn wd_primary", onclick: ok }, okLabel || "OK"),
                    h("button", { class: "wd_dbtn", onclick: closeDialog }, "Annuler"))));
        document.body.appendChild(dialogEl);
        const first = dialogEl.querySelector("input");
        if (first) { first.focus(); first.select(); }
    }

    // ------------------------------------------------------------------ couleurs
    const THEME = [
        ["#FFFFFF", "#000000", "#E7E6E6", "#44546A", "#4472C4", "#ED7D31", "#A5A5A5", "#FFC000", "#5B9BD5", "#70AD47"],
        ["#F2F2F2", "#7F7F7F", "#D0CECE", "#D6DCE4", "#D9E2F3", "#FBE5D5", "#EDEDED", "#FFF2CC", "#DEEBF6", "#E2EFD9"],
        ["#D8D8D8", "#595959", "#AEABAB", "#ADB9CA", "#B4C6E7", "#F7CBAC", "#DBDBDB", "#FEE599", "#BDD7EE", "#C5E0B3"],
        ["#BFBFBF", "#3F3F3F", "#757070", "#8496B0", "#8EAADB", "#F4B183", "#C9C9C9", "#FFD965", "#9CC3E5", "#A8D08D"],
        ["#A5A5A5", "#262626", "#3A3838", "#323F4F", "#2F5496", "#C55A11", "#7B7B7B", "#BF9000", "#2E75B5", "#538135"],
    ];
    const STANDARD = ["#C00000", "#FF0000", "#FFC000", "#FFFF00", "#92D050", "#00B050", "#00B0F0", "#0070C0", "#002060", "#7030A0"];
    const HIGHLIGHTS = [
        ["yellow", "#FFFF00", "Jaune"], ["green", "#00FF00", "Vert vif"], ["cyan", "#00FFFF", "Turquoise"],
        ["magenta", "#FF00FF", "Rose"], ["blue", "#0000FF", "Bleu"], ["red", "#FF0000", "Rouge"],
        ["darkBlue", "#000080", "Bleu foncé"], ["darkCyan", "#008080", "Sarcelle"], ["darkGreen", "#008000", "Vert"],
        ["darkMagenta", "#800080", "Violet"], ["darkRed", "#800000", "Rouge foncé"], ["darkYellow", "#808000", "Jaune foncé"],
        ["darkGray", "#808080", "Gris 50 %"], ["lightGray", "#C0C0C0", "Gris 25 %"], ["black", "#000000", "Noir"],
    ];
    let lastTextColor = "#C00000";
    let lastHighlight = "yellow";

    function swatch(color, title, onPick) {
        return h("button", {
            class: "wd_swatch", title, style: "background:" + color,
            onmousedown: (ev) => ev.preventDefault(),
            onclick: async () => { closeMenus(); await onPick(); dirty(); },
        });
    }
    function textColorMenu() {
        return h("div", { class: "wd_colors" },
            menuItem("Automatique", () => run("text-color", "#000000"), { icon: "font", dirty: true }),
            h("div", { class: "wd_ctitle" }, "Couleurs du thème"),
            THEME.map((r) => h("div", { class: "wd_crow" }, r.map((c) => swatch(c, c, () => { lastTextColor = c; updateColorBars(); return run("text-color", c); })))),
            h("div", { class: "wd_ctitle" }, "Couleurs standard"),
            h("div", { class: "wd_crow" }, STANDARD.map((c) => swatch(c, c, () => { lastTextColor = c; updateColorBars(); return run("text-color", c); }))));
    }
    function highlightMenu() {
        return h("div", { class: "wd_colors" },
            h("div", { class: "wd_crow wd_hl" }, HIGHLIGHTS.map(([name, hex, label]) => swatch(hex, label, () => { lastHighlight = name; updateColorBars(); return run("highlight-color", name); }))),
            menuItem("Aucune couleur", () => run("highlight-color", { value: "none" }), { icon: "ban", dirty: true }));
    }
    function updateColorBars() {
        const t = document.getElementById("wd_textcolor_bar");
        const hl = document.getElementById("wd_hl_bar");
        if (t) { t.style.background = lastTextColor; }
        if (hl) { hl.style.background = (HIGHLIGHTS.find((x) => x[0] === lastHighlight) || [0, "#FFFF00"])[1]; }
    }
    function splitColorButton(id, title, glyph, barId, applyLast, menu) {
        return h("span", { class: "wd_split" },
            h("button", {
                class: "wd_btn wd_small", title, "data-dirty": "1",
                onmousedown: (ev) => ev.preventDefault(), onclick: applyLast,
            }, h("span", { class: "wd_colorglyph" }, glyph, h("span", { id: barId, class: "wd_colorbar" }))),
            btn({ label: title, icon: "caret-down", menu, cls: "wd_splitcaret" }));
    }

    // ------------------------------------------------------------------ police
    function fontFamilyBox() {
        const label = h("span", { class: "wd_comboval" }, "Calibri");
        const el = h("button", {
            class: "wd_combo wd_dd", style: "width:150px", title: "Police",
            onmousedown: (ev) => ev.preventDefault(),
            onclick: () => {
                if (openMenu && openMenu._anchor === el) { closeMenus(); return; }
                const opts = (ui.fonts.getFamilyOptions && ui.fonts.getFamilyOptions()) || [];
                const m = showMenu(el, h("div", { class: "wd_list" }, opts.map((o) =>
                    menuItem(o.label || o.value, () => run("font-family", o.value), {
                        dirty: true, style: "font-family:'" + (o.previewFamily || o.value) + "'", active: o.value === label.textContent,
                    }))), "wd_scroll");
                m._anchor = el;
            },
        }, label, icon("caret-down", "wd_caret"));
        bindState(el, "font-family", (s) => { if (s.value) { label.textContent = s.value; } });
        el.classList.remove("wd_active");
        return el;
    }
    function fontSizeBox() {
        const label = h("span", { class: "wd_comboval" }, "11");
        const el = h("button", {
            class: "wd_combo wd_dd", style: "width:52px", title: "Taille de police",
            onmousedown: (ev) => ev.preventDefault(),
            onclick: () => {
                if (openMenu && openMenu._anchor === el) { closeMenus(); return; }
                let opts = (ui.fonts.getSizeOptions && ui.fonts.getSizeOptions()) || [];
                if (!opts.length) { opts = [8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72].map((v) => ({ value: String(v), label: String(v) })); }
                const m = showMenu(el, h("div", { class: "wd_list" }, opts.map((o) =>
                    menuItem(o.label || o.value, () => run("font-size", String(o.value)), { dirty: true, active: String(o.value) === label.textContent }))), "wd_scroll");
                m._anchor = el;
            },
        }, label, icon("caret-down", "wd_caret"));
        bindState(el, "font-size", (s) => { if (s.value) { label.textContent = String(s.value); } });
        el.classList.remove("wd_active");
        return el;
    }

    // ------------------------------------------------------------------ styles
    const STYLE_FR = {
        Normal: "Normal", NoSpacing: "Sans interligne", Heading1: "Titre 1", Heading2: "Titre 2", Heading3: "Titre 3",
        Heading4: "Titre 4", Title: "Titre", Subtitle: "Sous-titre", Quote: "Citation", IntenseQuote: "Citation intense",
        ListParagraph: "Paragraphe de liste", SubtleEmphasis: "Accentuation légère", Emphasis: "Accentuation",
        IntenseEmphasis: "Accentuation intense", Strong: "Élevé", BookTitle: "Titre du livre",
    };
    function styleName(s) { return STYLE_FR[s.id] || s.name || s.id; }
    function styleCard(s, activeId) {
        const css = (s.preview && s.preview.css) || {};
        const sample = h("span", {
            class: "wd_ssample",
            style: [css.fontFamily ? "font-family:'" + css.fontFamily + "'" : "", css.color ? "color:" + css.color : "",
                css.fontWeight ? "font-weight:" + css.fontWeight : "", css.fontStyle ? "font-style:" + css.fontStyle : "",
                "font-size:" + (/Title|Heading1/.test(s.id) ? "17px" : /Heading/.test(s.id) ? "14px" : "12px")].join(";"),
        }, "AaBbCc");
        return h("button", {
            class: "wd_style" + (s.id === activeId ? " wd_active" : ""), title: styleName(s), "data-style": s.id, "data-dirty": "1",
            onmousedown: (ev) => ev.preventDefault(),
            onclick: async () => { closeMenus(); await run("linked-style", s.id); },
        }, sample, h("span", { class: "wd_sname" }, "¶ " + styleName(s)));
    }
    function stylesGallery() {
        const wrap = h("div", { class: "wd_gallery" });
        const more = btn({
            label: "Plus de styles", icon: "caret-down", cls: "wd_gmore",
            menu: () => {
                let all = [];
                try { all = (ui.styles.getCatalog && ui.styles.getCatalog()) || []; } catch (e) { all = []; }
                if (all && all.items) { all = all.items; }
                const list = (Array.isArray(all) ? all : []).filter((s) => s.type === "paragraph" && !(s.visibility && s.visibility.effectivelyHidden));
                return h("div", { class: "wd_list wd_stylelist" }, (list.length ? list : ui.styles.getQuickGallery()).map((s) => styleCard(s)));
            }, menuClass: "wd_scroll",
        });
        const render = () => {
            let gallery = [];
            try { gallery = ui.styles.getQuickGallery() || []; } catch (e) { gallery = []; }
            let active = null;
            try { const st = C.get("linked-style").getState(); active = st && st.value && st.value.styleId; } catch (e) { /* */ }
            wrap.replaceChildren(...gallery.slice(0, 7).map((s) => styleCard(s, active)));
        };
        render();
        if (C.has("linked-style")) {
            const un = C.get("linked-style").observe(() => render());
            if (typeof un === "function") { observers.push(un); }
        }
        if (ui.styles.observe) {
            const un = ui.styles.observe(() => render());
            if (typeof un === "function") { observers.push(un); }
        }
        return h("div", { class: "wd_gallerywrap" }, wrap, more);
    }

    // ------------------------------------------------------------------ recherche / remplacement
    let findPanel = null;
    function openFind(withReplace) {
        if (findPanel) { findPanel.remove(); }
        const q = h("input", { type: "text", placeholder: "Rechercher dans le document" });
        const r = h("input", { type: "text", placeholder: "Remplacer par" });
        const info = h("span", { class: "wd_finfo" });
        const refresh = () => {
            const s = ui.search.getSnapshot ? ui.search.getSnapshot() : null;
            info.textContent = s && s.query ? (s.total ? (s.activeIndex + 1) + " sur " + s.total : "Aucun résultat") : "";
        };
        const doFind = async () => { await ui.search.find(q.value); setTimeout(refresh, 300); };
        let timer = null;
        q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(doFind, 250); });
        q.addEventListener("keydown", async (ev) => { if (ev.key === "Enter") { ev.preventDefault(); await (ev.shiftKey ? ui.search.previous() : ui.search.next()); setTimeout(refresh, 150); } });
        const replaceRow = h("div", { class: "wd_frow" + (withReplace ? "" : " d-none") }, r,
            h("button", { class: "wd_dbtn", onclick: async () => { await ui.search.replace(r.value); dirty(); setTimeout(refresh, 300); } }, "Remplacer"),
            h("button", { class: "wd_dbtn", onclick: async () => { const res = await ui.search.replaceAll(r.value); dirty(); setTimeout(refresh, 300); if (res && res.ok === false) { status("Remplacement impossible"); } } }, "Remplacer tout"));
        findPanel = h("div", { class: "wd_find" },
            h("div", { class: "wd_frow" }, q,
                h("button", { class: "wd_dbtn", title: "Précédent", onclick: async () => { await ui.search.previous(); setTimeout(refresh, 150); } }, icon("chevron-up")),
                h("button", { class: "wd_dbtn", title: "Suivant", onclick: async () => { await ui.search.next(); setTimeout(refresh, 150); } }, icon("chevron-down")),
                info,
                h("button", { class: "wd_dbtn", title: "Remplacer", onclick: () => replaceRow.classList.toggle("d-none") }, icon("exchange")),
                h("button", { class: "wd_x", title: "Fermer", onclick: () => { try { ui.search.clear(); ui.search.close(); } catch (e) { /* */ } findPanel.remove(); findPanel = null; } }, icon("times"))),
            replaceRow);
        app.appendChild(findPanel);
        try { ui.search.open(); } catch (e) { /* */ }
        q.focus();
    }

    // ------------------------------------------------------------------ actions diverses
    function clipboard(action) {
        try {
            if (action === "paste") {
                status("Pour coller, utilisez Ctrl+V (le navigateur bloque le collage par bouton).");
                return;
            }
            document.execCommand(action);
            if (action === "cut") { dirty(); }
        } catch (e) {
            status("Utilisez Ctrl+" + (action === "cut" ? "X" : "C"));
        }
    }
    function formatPainter(el) {
        run("copy-format");
        painterArmed = true;
        el.classList.add("wd_active");
        status("Reproduire la mise en forme : sélectionnez le texte cible");
        const wrap = document.getElementById("wd_editor_wrap");
        const apply = async () => {
            wrap.removeEventListener("mouseup", apply, true);
            setTimeout(async () => {
                await run("apply-format");
                painterArmed = false;
                el.classList.remove("wd_active");
                dirty();
                status("Mise en forme appliquée");
            }, 50);
        };
        wrap.addEventListener("mouseup", apply, true);
    }
    function insertImage() {
        const input = document.getElementById("wd_image_input");
        input.value = "";
        input.onchange = async () => {
            const file = input.files && input.files[0];
            if (!file) { return; }
            const ok = await run("image", { src: file, alt: file.name });
            if (ok) { dirty(); } else { status("Image non insérée (PNG ou JPEG uniquement)"); }
        };
        input.click();
    }
    function tableGrid() {
        const ROWS = 8, COLS = 10;
        const label = h("div", { class: "wd_gridlabel" }, "Insérer un tableau");
        const cells = [];
        const grid = h("div", { class: "wd_grid" });
        for (let r = 1; r <= ROWS; r++) {
            for (let c = 1; c <= COLS; c++) {
                const cell = h("span", {
                    class: "wd_gcell",
                    onmouseenter: () => {
                        label.textContent = "Tableau " + c + " × " + r;
                        cells.forEach((x) => x.el.classList.toggle("on", x.r <= r && x.c <= c));
                    },
                    onmousedown: (ev) => ev.preventDefault(),
                    onclick: async () => { closeMenus(); await run("table-insert", { rows: r, cols: c }); dirty(); },
                });
                cells.push({ el: cell, r, c });
                grid.appendChild(cell);
            }
        }
        return h("div", {}, label, grid,
            menuItem("Insérer un tableau…", () => dialog("Insérer un tableau", [
                { name: "cols", label: "Nombre de colonnes", type: "number", value: 3, min: 1 },
                { name: "rows", label: "Nombre de lignes", type: "number", value: 3, min: 1 },
            ], async (v) => { await run("table-insert", { rows: parseInt(v.rows, 10) || 1, cols: parseInt(v.cols, 10) || 1 }); dirty(); }), { icon: "table" }));
    }
    function linkDialog() {
        let current = "";
        try { current = (C.get("link").getState() || {}).value || ""; } catch (e) { /* */ }
        const selection = ui.selection && ui.selection.capture ? ui.selection.capture() : null;
        dialog("Insérer un lien hypertexte", [{ name: "url", label: "Adresse", value: current || "https://", placeholder: "https://…" }], async (v) => {
            if (selection && ui.selection.restore) { try { ui.selection.restore(selection); } catch (e) { /* */ } }
            if (!v.url || v.url === "https://") { return; }
            await run("link", v.url);
            dirty();
        }, "Insérer");
    }
    function commentNew() {
        try {
            if (ui.comments.openComposer) { ui.comments.openComposer(); }
            else { ui.comments.createFromSelection(); }
        } catch (e) { status("Sélectionnez du texte pour ajouter un commentaire"); }
    }

    // Mise en page (unités SuperDoc : pouces)
    const MARGINS = [
        ["Normales", "Haut : 2,5 cm  Bas : 2,5 cm  Gauche : 2,5 cm  Droite : 2,5 cm", [2.5, 2.5, 2.5, 2.5]],
        ["Étroites", "Haut : 1,27 cm  Bas : 1,27 cm  Gauche : 1,27 cm  Droite : 1,27 cm", [1.27, 1.27, 1.27, 1.27]],
        ["Modérées", "Haut : 2,54 cm  Bas : 2,54 cm  Gauche : 1,91 cm  Droite : 1,91 cm", [2.54, 2.54, 1.91, 1.91]],
        ["Larges", "Haut : 2,54 cm  Bas : 2,54 cm  Gauche : 5,08 cm  Droite : 5,08 cm", [2.54, 2.54, 5.08, 5.08]],
    ];
    const SIZES = [["A4", "21 cm × 29,7 cm", 21, 29.7], ["A5", "14,8 cm × 21 cm", 14.8, 21], ["A3", "29,7 cm × 42 cm", 29.7, 42],
        ["Lettre US", "21,59 cm × 27,94 cm", 21.59, 27.94], ["Légal US", "21,59 cm × 35,56 cm", 21.59, 35.56]];
    const cm2in = (v) => Math.round((parseFloat(String(v).replace(",", ".")) / IN) * 10000) / 10000;
    async function setMargins(t, b, l, r) {
        const target = await sectionAddress();
        await runDoc((d) => d.sections.setPageMargins({ target, top: cm2in(t), bottom: cm2in(b), left: cm2in(l), right: cm2in(r) }), "Marges");
    }
    function marginsMenu() {
        return h("div", { class: "wd_list" },
            MARGINS.map(([name, hint, m]) => menuItem(name, () => setMargins(...m), { icon: "file-o", hint })),
            menuItem("Marges personnalisées…", async () => {
                const list = await doc().sections.list();
                const cur = list.items[0].margins || {};
                const f = (v) => (Math.round((v || 0) * IN * 100) / 100);
                dialog("Marges (en cm)", [
                    { name: "t", label: "Haut", type: "number", step: "0.01", value: f(cur.top) },
                    { name: "b", label: "Bas", type: "number", step: "0.01", value: f(cur.bottom) },
                    { name: "l", label: "Gauche", type: "number", step: "0.01", value: f(cur.left) },
                    { name: "r", label: "Droite", type: "number", step: "0.01", value: f(cur.right) },
                ], (v) => setMargins(v.t, v.b, v.l, v.r));
            }, { icon: "sliders" }));
    }
    function orientationMenu() {
        const set = async (orientation) => {
            const target = await sectionAddress();
            await runDoc((d) => d.sections.setPageSetup({ target, orientation }), "Orientation");
        };
        return h("div", { class: "wd_list" },
            menuItem("Portrait", () => set("portrait"), { icon: "file-o" }),
            menuItem("Paysage", () => set("landscape"), { icon: "file-o fa-rotate-90" }));
    }
    function sizeMenu() {
        return h("div", { class: "wd_list" }, SIZES.map(([name, hint, w, ht]) => menuItem(name, async () => {
            const target = await sectionAddress();
            const list = await doc().sections.list();
            const landscape = (list.items[0].pageSetup || {}).orientation === "landscape";
            await runDoc((d) => d.sections.setPageSetup({
                target, width: cm2in(landscape ? ht : w), height: cm2in(landscape ? w : ht),
            }), "Taille");
        }, { icon: "file-text-o", hint })));
    }
    function columnsMenu() {
        const set = async (count) => {
            const target = await sectionAddress();
            await runDoc((d) => d.sections.setColumns({ target, count, gap: cm2in(1.25) }), "Colonnes");
        };
        return h("div", { class: "wd_list" },
            menuItem("Une", () => set(1), { icon: "square-o" }),
            menuItem("Deux", () => set(2), { icon: "columns" }),
            menuItem("Trois", () => set(3), { icon: "th-large" }));
    }
    function pageNumberMenu() {
        const apply = (position, alignment) => run("page-numbers-apply", { position, alignment });
        return h("div", { class: "wd_list" },
            h("div", { class: "wd_ctitle" }, "Haut de page"),
            menuItem("Numéro simple – gauche", () => apply("top", "left"), { dirty: true }),
            menuItem("Numéro simple – centré", () => apply("top", "center"), { dirty: true }),
            menuItem("Numéro simple – droite", () => apply("top", "right"), { dirty: true }),
            h("div", { class: "wd_ctitle" }, "Bas de page"),
            menuItem("Numéro simple – gauche", () => apply("bottom", "left"), { dirty: true }),
            menuItem("Numéro simple – centré", () => apply("bottom", "center"), { dirty: true }),
            menuItem("Numéro simple – droite", () => apply("bottom", "right"), { dirty: true }),
            menuItem("Supprimer les numéros de page", () => run("page-numbers-remove"), { icon: "trash-o", dirty: true }));
    }
    function lineSpacingMenu() {
        return h("div", { class: "wd_list" }, [1, 1.15, 1.5, 2, 2.5, 3].map((v) =>
            menuItem(String(v).replace(".", ","), () => run("line-height", v), { dirty: true })));
    }
    async function insertFootnote() {
        await runDoc(async (d) => {
            const sel = ui.selection.getSnapshot ? ui.selection.getSnapshot() : null;
            const target = sel && sel.target;
            try { return await d.footnotes.insert({ at: target, content: "" }); }
            catch (e) { return d.footnotes.insert({ target }); }
        }, "Note de bas de page");
    }
    async function updateToc() {
        await runDoc(async (d) => {
            const list = await d.toc.list();
            const items = (list && list.items) || [];
            if (!items.length) { status("Aucune table des matières dans le document"); return { success: false }; }
            for (const it of items) { await d.toc.update({ target: it.address || it.target || it }); }
            return { success: true };
        }, "Mise à jour de la table des matières");
    }
    async function toggleSub(kind) {
        await runDoc((d) => d.format[kind](), kind === "superscript" ? "Exposant" : "Indice");
    }
    function zoomBy(delta) {
        const cur = (C.get("zoom").getState() || {}).value || 100;
        const next = Math.max(25, Math.min(400, Math.round(cur + delta)));
        run("zoom", next);
    }
    function setMode(mode) { run("document-mode", mode); }
    function openHistory() {
        if (embedded && window.parent !== window) {
            window.parent.postMessage({ type: "wd_history" }, window.location.origin);
        } else {
            status("Historique disponible depuis Documents (menu Actions > Versions du document Word)");
        }
    }

    // ------------------------------------------------------------------ onglets
    function fileMenu(anchor) {
        const m = showMenu(anchor, h("div", { class: "wd_list wd_filemenu" },
            canWriteAttr ? menuItem("Enregistrer", () => window.wdEditor.save(), { icon: "floppy-o", hint: "Ctrl+S" }) : null,
            menuItem("Télécharger une copie (.docx)", () => { window.location.href = app.dataset.downloadUrl; }, { icon: "download" }),
            menuItem("Imprimer", () => window.print(), { icon: "print", hint: "Ctrl+P" }),
            menuItem("Versions précédentes", openHistory, { icon: "history" }),
            menuItem("Fermer", () => window.wdEditor.close(), { icon: "times" })), "wd_filemenuwrap");
        m._anchor = anchor;
    }

    function tabAccueil() {
        return [
            group("Presse-papiers",
                row(btn({ label: "Coller", icon: "clipboard", large: true, action: () => clipboard("paste"), write: true }),
                    col(btn({ label: "Couper", icon: "scissors", showLabel: true, action: () => clipboard("cut"), write: true }),
                        btn({ label: "Copier", icon: "files-o", showLabel: true, action: () => clipboard("copy") }),
                        btn({ label: "Reproduire la mise en forme", icon: "paint-brush", showLabel: true, action: (ev, el) => formatPainter(el), write: true })))),
            group("Police",
                row(fontFamilyBox(), fontSizeBox(),
                    btn({ label: "Augmenter la taille de police", icon: h("span", { class: "wd_txt" }, "A", h("sup", {}, "+")), cmd: "grow-font", dirty: true }),
                    btn({ label: "Réduire la taille de police", icon: h("span", { class: "wd_txt wd_sm" }, "A", h("sup", {}, "−")), cmd: "shrink-font", dirty: true }),
                    btn({ label: "Effacer toute la mise en forme", icon: "eraser", cmd: "clear-formatting", dirty: true })),
                row(btn({ label: "Gras (Ctrl+G)", icon: "bold", cmd: "bold", state: true, dirty: true }),
                    btn({ label: "Italique (Ctrl+I)", icon: "italic", cmd: "italic", state: true, dirty: true }),
                    btn({ label: "Souligné (Ctrl+U)", icon: "underline", cmd: "underline", state: true, dirty: true }),
                    btn({ label: "Barré", icon: "strikethrough", cmd: "strikethrough", state: true, dirty: true }),
                    btn({ label: "Indice", icon: "subscript", action: () => toggleSub("subscript"), dirty: true }),
                    btn({ label: "Exposant", icon: "superscript", action: () => toggleSub("superscript"), dirty: true }),
                    sep(),
                    splitColorButton("highlight-color", "Couleur de surbrillance du texte", icon("pencil"), "wd_hl_bar",
                        () => run("highlight-color", lastHighlight), highlightMenu),
                    splitColorButton("text-color", "Couleur de police", h("span", { class: "wd_txt wd_u" }, "A"), "wd_textcolor_bar",
                        () => run("text-color", lastTextColor), textColorMenu))),
            group("Paragraphe",
                row(btn({ label: "Puces", icon: "list-ul", cmd: "bullet-list", state: true, dirty: true }),
                    btn({ label: "Numérotation", icon: "list-ol", cmd: "numbered-list", state: true, dirty: true }),
                    btn({ label: "Diminuer le retrait", icon: "outdent", cmd: "indent-decrease", dirty: true }),
                    btn({ label: "Augmenter le retrait", icon: "indent", cmd: "indent-increase", dirty: true }),
                    sep(),
                    btn({ label: "Afficher tout (marques de mise en forme)", icon: "paragraph", cmd: "formatting-marks", state: true })),
                row(...[["left", "align-left", "Aligner à gauche (Ctrl+L)"], ["center", "align-center", "Centrer (Ctrl+E)"],
                    ["right", "align-right", "Aligner à droite (Ctrl+R)"], ["justify", "align-justify", "Justifier (Ctrl+J)"]].map(([v, ic, t]) =>
                    btn({ label: t, icon: ic, cmd: "text-align", arg: v, dirty: true })),
                    btn({ label: "Interligne et espacement de paragraphe", icon: "text-height", menu: lineSpacingMenu }),
                    sep(),
                    btn({ label: "De gauche à droite", icon: "long-arrow-right", cmd: "direction-ltr", dirty: true }),
                    btn({ label: "De droite à gauche", icon: "long-arrow-left", cmd: "direction-rtl", dirty: true }))),
            group("Style", stylesGallery()),
            group("Modification",
                col(btn({ label: "Rechercher", icon: "search", showLabel: true, action: () => openFind(false) }),
                    btn({ label: "Remplacer", icon: "exchange", showLabel: true, action: () => openFind(true), write: true }),
                    btn({ label: "Sélectionner tout", icon: "i-cursor", showLabel: true, action: () => document.execCommand("selectAll") }))),
        ];
    }
    function tabInsertion() {
        return [
            group("Tableaux", btn({ label: "Tableau", icon: "table", large: true, menu: tableGrid, write: true })),
            group("Illustrations", btn({ label: "Images", icon: "picture-o", large: true, action: insertImage, write: true })),
            group("Liens", btn({ label: "Lien", icon: "link", large: true, action: linkDialog, write: true })),
            group("Commentaires", btn({ label: "Commentaire", icon: "comment-o", large: true, action: commentNew })),
            group("En-tête et pied de page",
                btn({ label: "Numéro de page", icon: "hashtag", large: true, menu: pageNumberMenu, write: true })),
            group("Références",
                row(btn({ label: "Table des matières", icon: "list-alt", large: true, cmd: "table-of-contents-insert", dirty: true, write: true }),
                    btn({ label: "Note de bas de page", icon: "level-down", large: true, action: insertFootnote, write: true }))),
        ];
    }
    function tabMiseEnPage() {
        return [
            group("Mise en page",
                row(btn({ label: "Marges", icon: "square-o", large: true, menu: marginsMenu, write: true }),
                    btn({ label: "Orientation", icon: "file-o", large: true, menu: orientationMenu, write: true }),
                    btn({ label: "Taille", icon: "file-text-o", large: true, menu: sizeMenu, write: true }),
                    btn({ label: "Colonnes", icon: "columns", large: true, menu: columnsMenu, write: true }))),
            group("Arrière-plan de page",
                btn({ label: "Filigrane", icon: "tint", large: true, action: () => { try { ui.watermark.open(); } catch (e) { status("Filigrane indisponible"); } }, write: true })),
            group("Paragraphe",
                col(btn({ label: "Diminuer le retrait", icon: "outdent", showLabel: true, cmd: "indent-decrease", dirty: true }),
                    btn({ label: "Augmenter le retrait", icon: "indent", showLabel: true, cmd: "indent-increase", dirty: true }),
                    btn({ label: "Interligne", icon: "text-height", showLabel: true, menu: lineSpacingMenu }))),
            group("Numérotation", btn({ label: "Numéros de page", icon: "hashtag", large: true, menu: pageNumberMenu, write: true })),
        ];
    }
    function tabReferences() {
        return [
            group("Table des matières",
                row(btn({ label: "Table des matières", icon: "list-alt", large: true, cmd: "table-of-contents-insert", dirty: true, write: true }),
                    btn({ label: "Mettre à jour la table", icon: "refresh", large: true, action: updateToc, write: true }))),
            group("Notes de bas de page",
                btn({ label: "Insérer une note de bas de page", icon: "level-down", large: true, action: insertFootnote, write: true })),
        ];
    }
    function tabRevision() {
        return [
            group("Vérification",
                btn({ label: "Rechercher", icon: "search", large: true, action: () => openFind(false) })),
            group("Commentaires",
                btn({ label: "Nouveau commentaire", icon: "comment-o", large: true, action: commentNew })),
            group("Suivi",
                btn({ label: "Suivi des modifications", icon: "pencil-square-o", large: true, cls: "wd_track", write: true,
                    action: () => { const cur = (C.get("document-mode").getState() || {}).value; setMode(cur === "suggesting" ? "editing" : "suggesting"); } })),
            group("Modifications",
                row(btn({ label: "Accepter", icon: "check", large: true, cmd: "track-changes-accept-selection", dirty: true, write: true }),
                    btn({ label: "Refuser", icon: "times", large: true, cmd: "track-changes-reject-selection", dirty: true, write: true }),
                    col(btn({ label: "Précédente", icon: "arrow-up", showLabel: true, action: () => ui.trackChanges.navigatePrevious ? ui.trackChanges.navigatePrevious() : ui.trackChanges.previous() }),
                        btn({ label: "Suivante", icon: "arrow-down", showLabel: true, action: () => ui.trackChanges.navigateNext ? ui.trackChanges.navigateNext() : ui.trackChanges.next() }),
                        btn({ label: "Tout accepter", icon: "check-circle", showLabel: true, cmd: "acceptAllChanges", dirty: true, write: true }),
                        btn({ label: "Tout refuser", icon: "times-circle", showLabel: true, cmd: "rejectAllChanges", dirty: true, write: true })))),
        ];
    }
    function tabAffichage() {
        return [
            group("Affichages",
                row(btn({ label: "Mode lecture", icon: "book", large: true, action: () => setMode("viewing") }),
                    btn({ label: "Modification", icon: "pencil", large: true, action: () => setMode("editing"), write: true }))),
            group("Afficher",
                col(btn({ label: "Règle", icon: "arrows-h", showLabel: true, cmd: "ruler", state: true }),
                    btn({ label: "Marques de mise en forme", icon: "paragraph", showLabel: true, cmd: "formatting-marks", state: true }))),
            group("Zoom",
                row(btn({ label: "Zoom arrière", icon: "search-minus", large: true, action: () => zoomBy(-10) }),
                    btn({ label: "100 %", icon: "search", large: true, action: () => run("zoom", 100) }),
                    btn({ label: "Zoom avant", icon: "search-plus", large: true, action: () => zoomBy(10) }),
                    btn({ label: "Largeur de la page", icon: "arrows-h", large: true, cmd: "zoom-fit-width" }))),
        ];
    }
    function tabTableau() {
        return [
            group("Lignes et colonnes",
                row(col(btn({ label: "Insérer au-dessus", icon: "arrow-up", showLabel: true, cmd: "table-add-row-before", dirty: true }),
                        btn({ label: "Insérer en dessous", icon: "arrow-down", showLabel: true, cmd: "table-add-row-after", dirty: true })),
                    col(btn({ label: "Insérer à gauche", icon: "arrow-left", showLabel: true, cmd: "table-add-column-before", dirty: true }),
                        btn({ label: "Insérer à droite", icon: "arrow-right", showLabel: true, cmd: "table-add-column-after", dirty: true })))),
            group("Supprimer",
                col(btn({ label: "Supprimer la ligne", icon: "minus-square-o", showLabel: true, cmd: "table-delete-row", dirty: true }),
                    btn({ label: "Supprimer la colonne", icon: "minus-square", showLabel: true, cmd: "table-delete-column", dirty: true }),
                    btn({ label: "Supprimer le tableau", icon: "trash-o", showLabel: true, cmd: "table-delete", dirty: true }))),
            group("Fusionner",
                row(btn({ label: "Fusionner les cellules", icon: "compress", large: true, cmd: "table-merge-cells", dirty: true }),
                    btn({ label: "Fractionner la cellule", icon: "expand", large: true, cmd: "table-split-cell", dirty: true }))),
            group("Bordures",
                btn({ label: "Supprimer les bordures", icon: "square-o", large: true, cmd: "table-remove-borders", dirty: true })),
        ];
    }

    const TABS = [
        ["accueil", "Accueil", tabAccueil],
        ["insertion", "Insertion", tabInsertion],
        ["miseenpage", "Mise en page", tabMiseEnPage],
        ["references", "Références", tabReferences],
        ["revision", "Révision", tabRevision],
        ["affichage", "Affichage", tabAffichage],
        ["tableau", "Tableau", tabTableau],
    ];
    const panels = {};
    const tabButtons = {};
    let currentTab = "accueil";

    function selectTab(key) {
        currentTab = key;
        for (const k in panels) {
            panels[k].style.display = k === key ? "" : "none";
            tabButtons[k].classList.toggle("wd_tabon", k === key);
        }
    }

    function build() {
        const fileBtn = h("button", { class: "wd_tab wd_filetab", onmousedown: (ev) => ev.preventDefault(), onclick: (ev) => fileMenu(ev.currentTarget) }, "Fichier");
        tabsEl.appendChild(fileBtn);
        for (const [key, label, fn] of TABS) {
            const b = h("button", {
                class: "wd_tab" + (key === "tableau" ? " wd_ctx" : ""),
                onmousedown: (ev) => ev.preventDefault(), onclick: () => selectTab(key),
            }, label);
            tabButtons[key] = b;
            tabsEl.appendChild(b);
            const panel = h("div", { class: "wd_panel", style: "display:none" }, fn());
            panels[key] = panel;
            ribbonEl.appendChild(panel);
        }
        tabButtons.tableau.style.display = "none";
        tabsEl.appendChild(h("div", { class: "wd_tabspacer" }));
        const collapse = h("button", { class: "wd_tab wd_collapse", title: "Réduire le ruban", onclick: () => {
            ribbonEl.classList.toggle("wd_hidden");
            collapse.firstChild.className = "fa fa-chevron-" + (ribbonEl.classList.contains("wd_hidden") ? "down" : "up");
        } }, icon("chevron-up"));
        tabsEl.appendChild(collapse);
        selectTab("accueil");
        updateColorBars();

        // Barre d'accès rapide
        for (const b of document.querySelectorAll("#wd_qat [data-cmd]")) {
            const id = b.dataset.cmd;
            b.addEventListener("mousedown", (ev) => ev.preventDefault());
            b.addEventListener("click", async () => { await run(id); dirty(); });
            bindState(b, id, (s) => { b.disabled = s.enabled === false; });
            b.classList.remove("wd_active");
        }

        // Onglet contextuel Tableau
        const refreshTable = () => {
            let inTable = false;
            try { inTable = ui.tables.isInTable(); } catch (e) { inTable = false; }
            tabButtons.tableau.style.display = inTable ? "" : "none";
            if (!inTable && currentTab === "tableau") { selectTab("accueil"); }
        };
        if (ui.selection && ui.selection.observe) {
            const un = ui.selection.observe(() => setTimeout(refreshTable, 0));
            if (typeof un === "function") { observers.push(un); }
        }
        document.getElementById("wd_editor_wrap").addEventListener("mouseup", () => setTimeout(refreshTable, 80));
        document.getElementById("wd_editor_wrap").addEventListener("keyup", () => setTimeout(refreshTable, 80));

        // Bouton « Suivi des modifications » actif en mode suggestion
        const track = ribbonEl.querySelector(".wd_track");
        if (track && C.has("document-mode")) {
            const upd = (s) => track.classList.toggle("wd_active", s && s.value === "suggesting");
            upd(C.get("document-mode").getState());
            const un = C.get("document-mode").observe(upd);
            if (typeof un === "function") { observers.push(un); }
        }
        // Alignement : un seul bouton actif
        const aligns = [...ribbonEl.querySelectorAll(".wd_panel button")].filter((b) => /^(Aligner|Centrer|Justifier)/.test(b.title));
        if (C.has("text-align")) {
            const upd = (s) => {
                const v = (s && s.value) || "left";
                const map = { left: "Aligner à gauche", center: "Centrer", right: "Aligner à droite", justify: "Justifier" };
                aligns.forEach((b) => b.classList.toggle("wd_active", b.title.startsWith(map[v] || "~")));
            };
            upd(C.get("text-align").getState());
            const un = C.get("text-align").observe(upd);
            if (typeof un === "function") { observers.push(un); }
        }
        // Raccourcis clavier façon Word (français)
        document.addEventListener("keydown", (ev) => {
            if (!(ev.ctrlKey || ev.metaKey) || ev.altKey) { return; }
            const k = ev.key.toLowerCase();
            const map = { g: "bold", e: "text-align:center", l: "text-align:left", r: "text-align:right", j: "text-align:justify" };
            if (k === "f" || k === "h") { ev.preventDefault(); openFind(k === "h"); return; }
            if (k === "p") { ev.preventDefault(); window.print(); return; }
            if (map[k] && !ev.shiftKey) {
                ev.preventDefault();
                const [id, arg] = map[k].split(":");
                run(id, arg); dirty();
            }
        }, true);
    }

    document.addEventListener("wd:ready", (ev) => {
        sd = ev.detail.superdoc;
        ui = sd.ui;
        C = ui && ui.commands;
        if (!C) { return; }
        ribbonEl.replaceChildren();
        tabsEl.replaceChildren();
        observers.splice(0).forEach((u) => { try { u(); } catch (e) { /* */ } });
        build();
    });
})();
