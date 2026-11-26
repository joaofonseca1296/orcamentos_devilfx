"""Abre a aplicação fora de ecrã sobre os dados de exemplo e grava capturas."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PASTA = Path(os.environ.get("DEVILFX_DATA_DIR") or "/tmp/devilfx_capturas")
os.environ["DEVILFX_DATA_DIR"] = str(PASTA)
SAIDA = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/capturas")


def main() -> None:
    shutil.rmtree(PASTA, ignore_errors=True)
    (PASTA / "dados").mkdir(parents=True)
    shutil.copy(RAIZ / "tests" / "dados_exemplo.sqlite3", PASTA / "dados" / "devilfx_orcamentos.sqlite3")
    SAIDA.mkdir(parents=True, exist_ok=True)
    from devilfx import arranque

    arranque.preparar()
    from PySide6.QtWidgets import QApplication

    from app.db.database import init_db
    from app.ui.theme import build_palette, build_qss

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    init_db()
    from devilfx import bd, stock

    bd.migrar()
    from tests import exemplo_latas

    exemplo_latas.criar(4)
    from datetime import date
    from decimal import Decimal

    stock.definir_stock_total(3, 6)
    stock.registar_indisponibilidade(1, 2, "manutencao", "Válvula a perder pressão", date.today())
    stock.registar_movimento(1, "entrada", Decimal(10), "Compra")
    stock.registar_movimento(12, "entrada", Decimal(1), "Compra")
    stock.definir_stock_minimo(1, Decimal(12))
    app.setPalette(build_palette())
    app.setStyleSheet(build_qss())
    from devilfx.ui.janela import JanelaPrincipal

    j = JanelaPrincipal()
    j.resize(1440, 900)
    j.show()

    def captura(nome: str) -> None:
        for _ in range(5):
            app.processEvents()
        j.grab().save(str(SAIDA / f"{nome}.png"))

    captura("1_inicio")
    j._nav_select("distribuicao")
    j.distribuicao.abrir(4)
    captura("2_distribuicao")
    j._nav_select("stock")
    j.stock_view.mostrar_intervalo(date(2026, 11, 1), date(2026, 12, 31))
    captura("3_stock_disponibilidade")
    j.stock_view.separadores.setCurrentIndex(1)
    captura("4_stock_equipamento")
    j.stock_view.separadores.setCurrentIndex(2)
    captura("5_stock_consumiveis")
    j._nav_select("clientes_crm")
    captura("6_clientes")
    j._nav_select("orcamentos")
    captura("7_orcamentos")
    j._abrir_editor(4)
    captura("8_editor")
    j._voltar_da_edicao()
    j._nav_select("catalogo")
    captura("9_catalogo")
    print("capturas em", SAIDA)


if __name__ == "__main__":
    main()
