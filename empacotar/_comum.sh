# Funções partilhadas pelos scripts .command (macOS).
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DADOS_REAIS="$HOME/Library/Application Support/DevilFx Orçamentos"

erro() { echo; echo "ERRO: $*"; echo; read -r -p "Prima Enter para fechar." _; exit 1; }

escolher_python() {
    local candidato
    for candidato in "$RAIZ/../.venv/bin/python3.12" /opt/homebrew/bin/python3.12 /usr/local/bin/python3.12 \
                     "$(command -v python3.12 2>/dev/null || true)"; do
        if [ -n "$candidato" ] && [ -x "$candidato" ] && \
           "$candidato" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' 2>/dev/null; then
            echo "$candidato"
            return 0
        fi
    done
    return 1
}

preparar_ambiente() {
    # $1 = "sim" para instalar também o PyInstaller
    local base
    if [ ! -x "$RAIZ/.venv/bin/python" ]; then
        base="$(escolher_python)" || erro "Não encontrei o Python 3.12. Instale-o com:  brew install python@3.12"
        echo "A criar o ambiente Python com $base …"
        "$base" -m venv "$RAIZ/.venv"
    fi
    PY="$RAIZ/.venv/bin/python"
    "$PY" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' \
        || erro "O ambiente em $RAIZ/.venv não é Python 3.12. Apague essa pasta e volte a correr."
    echo "A instalar dependências (só demora na primeira vez) …"
    "$PY" -m pip install --quiet --upgrade pip
    "$PY" -m pip install --quiet -r "$RAIZ/requirements.txt"
    if [ "${1:-nao}" = "sim" ]; then
        "$PY" -m pip install --quiet "pyinstaller>=6.22"
    fi
}

copiar_dados_para() {
    # Copia os dados reais para $1 (pasta nova), para testar sem tocar no original.
    rm -rf "$1"
    mkdir -p "$1"
    if [ -d "$DADOS_REAIS" ]; then
        cp -R "$DADOS_REAIS/." "$1/"
        rm -f "$1"/dados/*.sqlite3-wal "$1"/dados/*.sqlite3-shm 2>/dev/null || true
    else
        echo "Aviso: não encontrei dados em «$DADOS_REAIS» — a experiência começa vazia."
    fi
}
