/** @odoo-module **/
import { Component, onMounted, onWillUnmount, useRef } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

/**
 * Affiche l'éditeur Word (SuperDoc) à l'intérieur d'Odoo :
 * le menu Odoo reste visible, le document s'ouvre directement en édition.
 */
export class WordEditorAction extends Component {
    static template = "documents_word_editor.WordEditorAction";
    static props = { ...standardActionServiceProps };

    setup() {
        this.actionService = useService("action");
        this.orm = useService("orm");
        this.frame = useRef("frame");
        const params = this.props.action.params || {};
        const context = this.props.action.context || {};
        this.documentId = params.document_id || context.active_id || false;
        this.url = params.url || false;
        this.onMessage = this.onMessage.bind(this);
        onMounted(() => window.addEventListener("message", this.onMessage));
        onWillUnmount(() => {
            window.removeEventListener("message", this.onMessage);
            // Dernier enregistrement si l'utilisateur quitte avec des modifications.
            try {
                this.frame.el?.contentWindow?.postMessage({ type: "wd_save_now" }, window.location.origin);
            } catch {
                // iframe déjà détruite
            }
        });
    }

    get src() {
        return this.url || `/documents_word_editor/word/${this.documentId}?embedded=1`;
    }

    async onMessage(ev) {
        if (ev.origin !== window.location.origin || !ev.data) {
            return;
        }
        if (ev.data.type === "wd_history" && this.documentId) {
            const action = await this.orm.call("documents.document", "action_word_history", [[this.documentId]]);
            await this.actionService.doAction(action);
            return;
        }
        if (ev.data.type === "wd_close") {
            try {
                await this.actionService.restore();
            } catch {
                await this.actionService.doAction("documents_word_editor.action_word_documents");
            }
        }
    }
}

registry.category("actions").add("documents_word_editor.word_editor", WordEditorAction);
