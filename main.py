"""Ponto de entrada da aplicação DevilFx Orçamentos 1.3."""

from __future__ import annotations

import sys


def main() -> int:
    from devilfx import arranque

    arranque.preparar()

    from app.utils.logging_setup import get_logger, setup_logging

    setup_logging()
    log = get_logger()
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        from app.config import APP_NAME, ORG_NAME
        from app.db.database import init_db
        from app.ui.theme import build_palette, build_qss

        aplicacao = QApplication(sys.argv)
        aplicacao.setApplicationName(APP_NAME)
        aplicacao.setOrganizationName(ORG_NAME)
        aplicacao.setStyle("Fusion")
        init_db()

        from devilfx import bd

        try:
            copia = bd.migrar()
        except Exception as exc:
            log.exception("Falha na migração 1.3")
            QMessageBox.critical(None, APP_NAME,
                                 "Não foi possível preparar a base de dados para a versão 1.3.\n"
                                 f"Os seus dados não foram alterados.\n\nDetalhe: {exc}")
            return 1
        if copia is not None:
            log.info("Migração 1.3 aplicada; cópia de segurança em %s", copia)

        aplicacao.setPalette(build_palette())
        aplicacao.setStyleSheet(build_qss())

        from devilfx.ui.janela import JanelaPrincipal

        janela = JanelaPrincipal()
        janela.show()
        if "--autoteste" in sys.argv:
            # Usado pelo script de construção: abre todos os ecrãs e sai.
            for chave in ("inicio", "orcamentos", "clientes_crm", "distribuicao", "stock", "cronogramas",
                          "catalogo", "configuracoes"):
                janela._nav_select(chave)
                aplicacao.processEvents()
            import reportlab.pdfgen.canvas  # noqa: F401 - confirma que o PDF está empacotado

            print("AUTOTESTE OK", flush=True)
            return 0
        return aplicacao.exec()
    except Exception:
        log.exception("Falha fatal ao iniciar a aplicação")
        raise


if __name__ == "__main__":
    sys.exit(main())
