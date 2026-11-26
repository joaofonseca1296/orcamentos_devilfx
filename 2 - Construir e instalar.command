#!/bin/bash
# Constrói «DevilFx Orçamentos.app» 1.3, testa-a sobre uma cópia dos dados e,
# se confirmar, instala-a em /Applications (a versão anterior fica guardada).
source "$(dirname "$0")/empacotar/_comum.sh"
cd "$RAIZ"
NOME="DevilFx Orçamentos"
preparar_ambiente sim

echo "A construir a aplicação (alguns minutos) …"
rm -rf "$RAIZ/build" "$RAIZ/dist"
"$PY" -m PyInstaller --noconfirm --distpath "$RAIZ/dist" --workpath "$RAIZ/build" \
    "$RAIZ/empacotar/DevilFxOrcamentos.spec" > "$RAIZ/build.log" 2>&1 \
    || erro "A construção falhou. Veja o ficheiro build.log nesta pasta."
APP="$RAIZ/dist/$NOME.app"
[ -d "$APP" ] || erro "A construção terminou mas não encontrei «$APP». Veja build.log."

echo "A testar a aplicação construída sobre uma cópia dos dados …"
TESTE="$(mktemp -d)/dados"
copiar_dados_para "$TESTE"
SAIDA="$(DEVILFX_DATA_DIR="$TESTE" "$APP/Contents/MacOS/$NOME" --autoteste 2>&1 || true)"
echo "$SAIDA" | grep -q "AUTOTESTE OK" || { echo "$SAIDA" | tail -30; erro "O autoteste falhou — NÃO instalei nada."; }
echo "Autoteste OK."

echo
read -r -p "Instalar em /Applications e substituir a versão atual? (s/n) " RESPOSTA
case "$RESPOSTA" in
    s|S|sim|Sim|SIM) ;;
    *) echo "Não instalei. A aplicação nova está em: $APP"; open -R "$APP"; exit 0 ;;
esac

if pgrep -f "/Applications/$NOME.app/Contents/MacOS" > /dev/null; then
    erro "A DevilFx Orçamentos está aberta. Feche-a e volte a correr este ficheiro."
fi
if [ -d "$DADOS_REAIS/dados" ]; then
    mkdir -p "$DADOS_REAIS/backups"
    cp "$DADOS_REAIS/dados/devilfx_orcamentos.sqlite3" \
       "$DADOS_REAIS/backups/devilfx_backup_antes_de_instalar_v1.3_$(date +%Y%m%d_%H%M%S).sqlite3"
    echo "Cópia de segurança dos dados criada em «$DADOS_REAIS/backups»."
fi
if [ -d "/Applications/$NOME.app" ]; then
    ANTERIOR="/Applications/$NOME (anterior $(date +%Y%m%d_%H%M%S)).app"
    mv "/Applications/$NOME.app" "$ANTERIOR"
    echo "Versão anterior guardada como «$ANTERIOR»."
fi
ditto "$APP" "/Applications/$NOME.app"
echo
echo "Instalada. A abrir …"
open "/Applications/$NOME.app"
