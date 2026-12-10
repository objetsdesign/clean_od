#!/usr/bin/env bash
# Installe OnlyOffice Docs (édition Word complète dans le navigateur) sur le
# serveur Odoo, prêt pour le module documents_word_editor.
#
# Utilisation (en root, sur le serveur Odoo) :
#     bash install_onlyoffice.sh            # port 8080 par défaut
#     bash install_onlyoffice.sh 9090       # autre port
set -euo pipefail

PORT="${1:-8080}"
NAME="onlyoffice"

if [ "$(id -u)" -ne 0 ]; then
    echo "Lancez ce script en root (sudo bash $0)." >&2
    exit 1
fi

MEM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ "$MEM_MB" -lt 3500 ]; then
    echo "Attention : ${MEM_MB} Mo de RAM. OnlyOffice + Odoo demandent au moins 4 Go."
fi

if ! command -v docker >/dev/null 2>&1; then
    echo "Installation de Docker…"
    curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker >/dev/null 2>&1 || true

if docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
    echo "Un conteneur '$NAME' existe déjà : il est remplacé."
    docker rm -f "$NAME" >/dev/null
fi

echo "Téléchargement et démarrage d'OnlyOffice Docs (quelques minutes la première fois)…"
docker run -d --name "$NAME" --restart=always \
    -p "${PORT}:80" \
    -e WOPI_ENABLED=true \
    -e ALLOW_PRIVATE_IP_ADDRESS=true \
    -e ALLOW_META_IP_ADDRESS=true \
    -e JWT_SECRET="$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9')" \
    -v onlyoffice_data:/var/www/onlyoffice/Data \
    -v onlyoffice_logs:/var/log/onlyoffice \
    onlyoffice/documentserver:latest >/dev/null

if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
    ufw allow "${PORT}/tcp" >/dev/null && echo "Port ${PORT} ouvert dans le pare-feu (ufw)."
fi

echo -n "Démarrage d'OnlyOffice"
for _ in $(seq 1 90); do
    if curl -fs "http://127.0.0.1:${PORT}/hosting/discovery" >/dev/null 2>&1; then
        IP=$(curl -fs https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')
        echo
        echo "OnlyOffice est prêt."
        echo
        if [ "$PORT" = "8080" ]; then
            echo "Rien d'autre à faire : dans Odoo, un clic sur un fichier Word l'ouvre"
            echo "maintenant avec OnlyOffice (détection automatique, jusqu'à 5 minutes)."
        else
            echo "Dans Odoo : Paramètres > Éditeur Word > URL du serveur : http://${IP}:${PORT}"
        fi
        exit 0
    fi
    echo -n "."
    sleep 5
done
echo
echo "OnlyOffice ne répond pas encore. Vérifiez avec : docker logs ${NAME}" >&2
exit 1
