"""Preparação do ambiente antes de carregar os módulos originais (pacote ``app``)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from devilfx import VERSAO


def raiz_recursos() -> Path:
    """Pasta onde está ``legacy/`` (módulos originais e ``legacy/resources``) (em desenvolvimento ou empacotado)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base)
    return Path(__file__).resolve().parent.parent


def preparar() -> None:
    """Põe o pacote original no ``sys.path`` e ajusta a configuração.

    ``DEVILFX_DATA_DIR`` (opcional) aponta a aplicação para outra pasta de
    dados — usado para experimentar a nova versão sobre uma cópia.
    """
    legacy = raiz_recursos() / "legacy"
    if str(legacy) not in sys.path:
        sys.path.insert(0, str(legacy))

    import app.config as cfg  # noqa: PLC0415 - tem de ser depois do sys.path

    cfg.APP_VERSION = VERSAO
    alternativa = os.environ.get("DEVILFX_DATA_DIR", "").strip()
    if alternativa:
        base = Path(alternativa).expanduser().resolve()
        cfg.APP_DATA_DIR = base
        cfg.DB_DIR = base / "dados"
        cfg.LOG_DIR = base / "logs"
        cfg.BACKUP_DIR = base / "backups"
        cfg.LOGO_DIR = base / "logotipo"
        cfg.DB_PATH = cfg.DB_DIR / "devilfx_orcamentos.sqlite3"
        cfg.LOG_PATH = cfg.LOG_DIR / "aplicacao.log"
        for pasta in (cfg.DB_DIR, cfg.LOG_DIR, cfg.BACKUP_DIR, cfg.LOGO_DIR):
            pasta.mkdir(parents=True, exist_ok=True)
