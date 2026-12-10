/** @odoo-module **/
/*
 * Dans l'application Documents : un clic sur un fichier Word (.docx) l'ouvre
 * directement dans l'éditeur Word, au lieu de l'aperçu standard.
 *  - cartes kanban et lignes de liste de documents.document
 *  - fenêtre d'aperçu (FileViewer) ouverte sur un .docx
 * Ctrl/Cmd/Maj + clic et les cases à cocher gardent le comportement normal
 * (sélection multiple).
 */
import { useEffect } from "@odoo/owl";
import { FileViewer } from "@web/core/file_viewer/file_viewer";
import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { KanbanRecord } from "@web/views/kanban/kanban_record";
import { ListRenderer } from "@web/views/list/list_renderer";

const DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const IGNORE = [
    "input", "button", "select", "textarea", "a[download]",
    ".dropdown", ".dropdown-menu", ".o-dropdown", ".o_dropdown_kanban", "[role='menuitem']",
    ".form-check", ".o-checkbox", ".o_record_selector", ".o_list_record_selector",
    ".o_documents_selector", ".o_kanban_record_selector",
].join(", ");

function isWordRecord(record) {
    if (!record || record.resModel !== "documents.document" || !record.resId) {
        return false;
    }
    const data = record.data || {};
    if (data.type && data.type !== "binary") {
        return false;
    }
    const name = String(data.name || data.display_name || "").toLowerCase();
    return data.mimetype === DOCX || name.endsWith(".docx");
}

function shouldIgnore(ev) {
    return ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey ||
        Boolean(ev.target.closest(IGNORE));
}

async function openInWord(actionService, params) {
    const action = await rpc("/documents_word_editor/open_action", params);
    if (action) {
        await actionService.doAction(action);
        return true;
    }
    return false;
}

// ---------------------------------------------------------------- kanban
patch(KanbanRecord.prototype, {
    setup() {
        super.setup(...arguments);
        if (this.props.record?.resModel !== "documents.document") {
            return;
        }
        const actionService = useService("action");
        useEffect(
            (el) => {
                if (!el) {
                    return;
                }
                const onClick = (ev) => {
                    const record = this.props.record;
                    if (shouldIgnore(ev) || !isWordRecord(record)) {
                        return;
                    }
                    ev.preventDefault();
                    ev.stopPropagation();
                    openInWord(actionService, { document_id: record.resId });
                };
                el.addEventListener("click", onClick, true);
                return () => el.removeEventListener("click", onClick, true);
            },
            () => [this.rootRef.el]
        );
    },
});

// ---------------------------------------------------------------- liste
function findRecord(list, id) {
    for (const record of list.records || []) {
        if (record.id === id) {
            return record;
        }
    }
    for (const group of list.groups || []) {
        const found = group.list && findRecord(group.list, id);
        if (found) {
            return found;
        }
    }
    return null;
}

patch(ListRenderer.prototype, {
    setup() {
        super.setup(...arguments);
        if (this.props.list?.resModel !== "documents.document") {
            return;
        }
        const actionService = useService("action");
        useEffect(
            (el) => {
                if (!el) {
                    return;
                }
                const onClick = (ev) => {
                    if (shouldIgnore(ev)) {
                        return;
                    }
                    const row = ev.target.closest("tr.o_data_row");
                    const record = row && findRecord(this.props.list, row.dataset.id);
                    if (!isWordRecord(record)) {
                        return;
                    }
                    ev.preventDefault();
                    ev.stopPropagation();
                    openInWord(actionService, { document_id: record.resId });
                };
                el.addEventListener("click", onClick, true);
                return () => el.removeEventListener("click", onClick, true);
            },
            () => [this.rootRef.el]
        );
    },
});

// ---------------------------------------------------------------- aperçu
patch(FileViewer.prototype, {
    setup() {
        super.setup(...arguments);
        const actionService = useService("action");
        let handled = false;
        useEffect(
            (file) => {
                if (handled || !file) {
                    return;
                }
                const name = String(file.name || "").toLowerCase();
                if (file.mimetype !== DOCX && !name.endsWith(".docx")) {
                    return;
                }
                const params = file.documentId
                    ? { document_id: file.documentId }
                    : { attachment_id: file.id };
                if (!params.document_id && !params.attachment_id) {
                    return;
                }
                handled = true;
                openInWord(actionService, params).then((opened) => {
                    if (opened) {
                        this.close();
                    }
                });
            },
            () => [this.state.file]
        );
    },
});
