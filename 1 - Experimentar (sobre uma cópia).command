#!/bin/bash
# Abre a versão 1.3 sobre uma CÓPIA dos dados. Nada do que fizer aqui altera
# a aplicação instalada nem os dados reais.
source "$(dirname "$0")/empacotar/_comum.sh"
cd "$RAIZ"
preparar_ambiente nao
echo "A copiar os dados atuais para uma pasta de experiência …"
copiar_dados_para "$RAIZ/.experiencia"
echo "A abrir a DevilFx Orçamentos 1.3 (cópia). Feche a janela para terminar."
DEVILFX_DATA_DIR="$RAIZ/.experiencia" "$PY" "$RAIZ/main.py" || erro "A aplicação terminou com erro. Veja $RAIZ/.experiencia/logs/aplicacao.log"
