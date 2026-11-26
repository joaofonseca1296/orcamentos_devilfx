"""Os testes correm sobre uma cópia da base de dados real (v1.2.1)."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_PASTA = Path(tempfile.mkdtemp(prefix="devilfx_testes_"))
os.environ["DEVILFX_DATA_DIR"] = str(_PASTA)

from devilfx import arranque  # noqa: E402

arranque.preparar()

ORIGINAL = Path(__file__).parent / "dados_exemplo.sqlite3"


@pytest.fixture()
def base(tmp_path):
    """Base de dados nova (cópia da real) já migrada para 1.3."""
    import app.config as cfg
    from devilfx import bd

    destino = Path(cfg.DB_PATH)
    for sufixo in ("", "-wal", "-shm"):
        Path(str(destino) + sufixo).unlink(missing_ok=True)
    shutil.copy(ORIGINAL, destino)
    bd.migrar()
    return destino
