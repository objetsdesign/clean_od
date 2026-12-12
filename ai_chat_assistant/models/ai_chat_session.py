
# -*- coding: utf-8 -*-

import json
import logging
import requests

from odoo import fields, models
from odoo.exceptions import UserError

from .ai_chat_tools import AI_TOOL_SCHEMAS

_logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """
Tu es un assistant intégré à un ERP Odoo.

Tu aides l'utilisateur à retrouver des informations sur :
- Les clients et fournisseurs
- Les factures
- Les devis et commandes de vente
- Les commandes d'achat
- Le stock et les mouvements de marchandises

Règles impératives :
- Tu n'inventes jamais de chiffres ou de références.
- Pour toute question concernant les données de l'entreprise,
  tu dois appeler l'outil correspondant.
- Base tes réponses uniquement sur les résultats des outils.
- Si aucun résultat n'est retourné, dis-le clairement.
- Réponds en français, de façon concise.
- Si la demande est ambiguë, demande une précision.
"""

MAX_TOOL_ROUNDS = 5


class AiChatSession(models.Model):

    _name = 'ai.chat.session'
    _description = "Session de chat avec l'assistant IA"
    _order = 'write_date desc'

    name = fields.Char(default="Nouvelle conversation")
    user_id = fields.Many2one(
        'res.users',
        default=lambda self: self.env.user,
        required=True
    )
    message_ids = fields.One2many(
        'ai.chat.message',
        'session_id'
    )
    active = fields.Boolean(default=True)

    # ---------------------------------------------------------
    # Envoi d'un message
    # ---------------------------------------------------------

    def send_message(self, body):

        self.ensure_one()

        body = (body or "").strip()

        if not body:
            return {}

        self.env['ai.chat.message'].create({
            'session_id': self.id,
            'role': 'user',
            'body': body,
        })

        if self.name == "Nouvelle conversation":
            self.name = body[:60]

        params = self.env['ir.config_parameter'].sudo()

        provider = params.get_param(
            'ai_chat_assistant.provider',
            'openai'
        )

        api_key = params.get_param(
            'ai_chat_assistant.api_key',
            ''
        ) or ''

        model = params.get_param(
            'ai_chat_assistant.model',
            ''
        ) or ''

        base_url = params.get_param(
            'ai_chat_assistant.base_url',
            ''
        ) or ''

        # Ollama et les endpoints OpenAI compatibles
        # peuvent fonctionner sans véritable clé API.
        is_custom_endpoint = (
            provider == 'openai'
            and bool(base_url.strip())
        )

        if provider == 'anthropic' and not api_key:
            return self._save_assistant_message(
                "⚠️ La clé API Anthropic est manquante."
            )

        if provider == 'openai' and not api_key and not is_custom_endpoint:
            return self._save_assistant_message(
                "⚠️ Aucune clé API configurée. "
                "Configure une clé OpenAI ou une URL "
                "d'API compatible comme Ollama."
            )

        history = [
            {
                'role': message.role,
                'content': message.body
            }
            for message in self.message_ids
            if message.role in ('user', 'assistant')
        ]

        try:

            if provider == 'anthropic':

                answer = self._run_anthropic(
                    history,
                    api_key,
                    model,
                    base_url
                )

            else:

                answer = self._run_openai(
                    history,
                    api_key,
                    model,
                    base_url
                )

        except Exception as exc:

            _logger.exception("Erreur assistant IA")

            answer = (
                "⚠️ Erreur lors de l'appel au fournisseur IA : %s"
                % str(exc)
            )

        return self._save_assistant_message(answer)

    # ---------------------------------------------------------
    # Enregistrer une réponse
    # ---------------------------------------------------------

    def _save_assistant_message(self, answer):

        msg = self.env['ai.chat.message'].create({
            'session_id': self.id,
            'role': 'assistant',
            'body': answer,
        })

        return {
            'id': msg.id,
            'role': 'assistant',
            'body': answer
        }

    # ---------------------------------------------------------
    # OpenAI / Ollama / API compatible OpenAI
    # ---------------------------------------------------------

    def _run_openai(self, history, api_key, model, base_url):

        if base_url:

            url = base_url.strip().rstrip("/")

            if not url.endswith("/chat/completions"):
                url += "/chat/completions"

        else:

            url = "https://api.openai.com/v1/chat/completions"

        model = model or "gpt-4o-mini"

        # Ollama accepte une clé fictive dans son API
        # compatible OpenAI.
        authorization_key = api_key or "ollama"

        headers = {
            "Authorization": "Bearer %s" % authorization_key,
            "Content-Type": "application/json",
        }

        tools = [
            {
                "type": "function",
                "function": tool
            }
            for tool in AI_TOOL_SCHEMAS
        ]

        messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT
            }
        ] + history

        for round_number in range(MAX_TOOL_ROUNDS):

            _logger.info(
                "Assistant IA : appel modèle %s, étape %s",
                model,
                round_number + 1
            )

            response = requests.post(
                url,
                headers=headers,
                json={
                    "model": model,
                    "messages": messages,
                    "tools": tools,
                    "tool_choice": "auto",
                },
                timeout=120,
            )

            if response.status_code >= 400:

                raise UserError(
                    "API IA (%s) : %s"
                    % (
                        response.status_code,
                        response.text[:1000]
                    )
                )

            data = response.json()

            choices = data.get("choices", [])

            if not choices:
                raise UserError(
                    "Le fournisseur IA n'a retourné aucun résultat."
                )

            choice = choices[0].get("message", {})

            tool_calls = choice.get("tool_calls") or []

            if not tool_calls:

                return (
                    choice.get("content")
                    or "(réponse vide)"
                )

            messages.append(choice)

            for call in tool_calls:

                function = call.get("function", {})
                function_name = function.get("name")

                try:

                    arguments = json.loads(
                        function.get("arguments") or "{}"
                    )

                except (json.JSONDecodeError, TypeError):

                    arguments = {}

                _logger.info(
                    "Assistant IA : exécution outil %s",
                    function_name
                )

                try:

                    result = self.env[
                        'ai.chat.tools'
                    ].execute_tool(
                        function_name,
                        arguments
                    )

                except Exception as exc:

                    _logger.exception(
                        "Erreur exécution outil %s",
                        function_name
                    )

                    result = {
                        "error": str(exc)
                    }

                messages.append({
                    "role": "tool",
                    "tool_call_id": call.get("id"),
                    "content": json.dumps(
                        result,
                        ensure_ascii=False,
                        default=str
                    ),
                })

        return (
            "Je n'ai pas réussi à obtenir une réponse définitive "
            "(nombre maximum d'étapes atteint)."
        )

    # ---------------------------------------------------------
    # Anthropic / Claude
    # ---------------------------------------------------------

    def _run_anthropic(
        self,
        history,
        api_key,
        model,
        base_url
    ):

        url = (
            base_url.strip().rstrip("/")
            if base_url
            else "https://api.anthropic.com/v1"
        )

        if not url.endswith("/messages"):
            url += "/messages"

        model = model or "claude-sonnet-4-6"

        tools = [
            {
                "name": tool["name"],
                "description": tool["description"],
                "input_schema": tool["parameters"]
            }
            for tool in AI_TOOL_SCHEMAS
        ]

        messages = [
            {
                "role": item["role"],
                "content": item["content"]
            }
            for item in history
        ]

        for round_number in range(MAX_TOOL_ROUNDS):

            response = requests.post(
                url,
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": 1500,
                    "system": SYSTEM_PROMPT,
                    "messages": messages,
                    "tools": tools,
                },
                timeout=120,
            )

            if response.status_code >= 400:

                raise UserError(
                    "Anthropic API (%s): %s"
                    % (
                        response.status_code,
                        response.text[:1000]
                    )
                )

            data = response.json()

            content_blocks = data.get("content", [])

            tool_use_blocks = [
                block
                for block in content_blocks
                if block.get("type") == "tool_use"
            ]

            if not tool_use_blocks:

                text_blocks = [
                    block.get("text", "")
                    for block in content_blocks
                    if block.get("type") == "text"
                ]

                return (
                    "\n".join(text_blocks).strip()
                    or "(réponse vide)"
                )

            messages.append({
                "role": "assistant",
                "content": content_blocks
            })

            tool_results = []

            for block in tool_use_blocks:

                try:

                    result = self.env[
                        'ai.chat.tools'
                    ].execute_tool(
                        block["name"],
                        block.get("input") or {}
                    )

                except Exception as exc:

                    _logger.exception(
                        "Erreur exécution outil Anthropic"
                    )

                    result = {
                        "error": str(exc)
                    }

                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block["id"],
                    "content": json.dumps(
                        result,
                        ensure_ascii=False,
                        default=str
                    ),
                })

            messages.append({
                "role": "user",
                "content": tool_results
            })

        return (
            "Je n'ai pas réussi à obtenir une réponse définitive "
            "(nombre maximum d'étapes atteint)."
        )
