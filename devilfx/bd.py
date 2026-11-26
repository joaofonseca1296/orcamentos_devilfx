"""Acesso à base de dados para os módulos novos e migração aditiva 1.3.

Regras da migração: só acrescenta tabelas e colunas (nunca altera nem apaga
dados existentes) e faz uma cópia de segurança antes de mexer no esquema.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

VERSAO_ESQUEMA = 2

_COLUNAS_NOVAS = [
    ("equipment", "stock_total", "INTEGER NOT NULL DEFAULT 0"),
    ("equipment", "grupo_efeito", "VARCHAR(80) NOT NULL DEFAULT ''"),
    ("consumables", "stock_minimo", "NUMERIC NOT NULL DEFAULT 0"),
    ("consumables", "grupo_efeito", "VARCHAR(80) NOT NULL DEFAULT ''"),
    # v2: consumível associado a uma máquina; palco de cada artista
    ("consumables", "equipment_id", "INTEGER"),
    ("dist_artistas", "palco", "VARCHAR(120) NOT NULL DEFAULT ''"),
    ("dist_planos", "palcos_json", "TEXT NOT NULL DEFAULT '[]'"),  # ordem dos palcos do evento
]

_TABELAS_NOVAS = """
CREATE TABLE IF NOT EXISTS stock_indisponivel (
    id INTEGER PRIMARY KEY,
    equipment_id INTEGER NOT NULL REFERENCES equipment(id) ON DELETE CASCADE,
    quantidade INTEGER NOT NULL CHECK (quantidade > 0),
    estado VARCHAR(20) NOT NULL DEFAULT 'manutencao',
    motivo TEXT NOT NULL DEFAULT '',
    data_inicio DATE NOT NULL,
    data_fim DATE,
    resolvido BOOLEAN NOT NULL DEFAULT 0,
    criado_em DATETIME NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_stock_indisponivel_equipment ON stock_indisponivel(equipment_id);

CREATE TABLE IF NOT EXISTS stock_movimentos (
    id INTEGER PRIMARY KEY,
    consumable_id INTEGER NOT NULL REFERENCES consumables(id) ON DELETE CASCADE,
    data DATE NOT NULL,
    tipo VARCHAR(20) NOT NULL,
    quantidade NUMERIC NOT NULL,
    budget_id INTEGER REFERENCES budgets(id) ON DELETE SET NULL,
    nota TEXT NOT NULL DEFAULT '',
    criado_em DATETIME NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_stock_movimentos_consumable ON stock_movimentos(consumable_id);
CREATE INDEX IF NOT EXISTS ix_stock_movimentos_budget ON stock_movimentos(budget_id);

CREATE TABLE IF NOT EXISTS dist_planos (
    id INTEGER PRIMARY KEY,
    budget_id INTEGER NOT NULL UNIQUE REFERENCES budgets(id) ON DELETE CASCADE,
    referencia VARCHAR(60) NOT NULL DEFAULT '',
    subtitulo VARCHAR(200) NOT NULL DEFAULT '',
    notas TEXT NOT NULL DEFAULT '',
    criado_em DATETIME NOT NULL,
    atualizado_em DATETIME NOT NULL
);

CREATE TABLE IF NOT EXISTS dist_artistas (
    id INTEGER PRIMARY KEY,
    plano_id INTEGER NOT NULL REFERENCES dist_planos(id) ON DELETE CASCADE,
    data DATE NOT NULL,
    nome VARCHAR(200) NOT NULL,
    hora VARCHAR(20) NOT NULL DEFAULT '',
    notas TEXT NOT NULL DEFAULT '',
    ordem INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_dist_artistas_plano ON dist_artistas(plano_id);

CREATE TABLE IF NOT EXISTS dist_linhas (
    id INTEGER PRIMARY KEY,
    plano_id INTEGER NOT NULL REFERENCES dist_planos(id) ON DELETE CASCADE,
    tipo VARCHAR(20) NOT NULL,
    origem_id INTEGER,
    descricao VARCHAR(300) NOT NULL,
    grupo VARCHAR(80) NOT NULL DEFAULT '',
    ordem INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_dist_linhas_plano ON dist_linhas(plano_id);

CREATE TABLE IF NOT EXISTS dist_valores (
    linha_id INTEGER NOT NULL REFERENCES dist_linhas(id) ON DELETE CASCADE,
    artista_id INTEGER NOT NULL REFERENCES dist_artistas(id) ON DELETE CASCADE,
    valor VARCHAR(60) NOT NULL,
    PRIMARY KEY (linha_id, artista_id)
);

-- Limpeza automática quando os ecrãs originais apagam registos (estes não
-- ativam as chaves estrangeiras, por isso usa-se gatilhos).
CREATE TRIGGER IF NOT EXISTS trg_dfx_budget_apagado AFTER DELETE ON budgets BEGIN
    DELETE FROM dist_planos WHERE budget_id = OLD.id;
    UPDATE stock_movimentos SET budget_id = NULL WHERE budget_id = OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS trg_dfx_plano_apagado AFTER DELETE ON dist_planos BEGIN
    DELETE FROM dist_artistas WHERE plano_id = OLD.id;
    DELETE FROM dist_linhas WHERE plano_id = OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS trg_dfx_artista_apagado AFTER DELETE ON dist_artistas BEGIN
    DELETE FROM dist_valores WHERE artista_id = OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS trg_dfx_linha_apagada AFTER DELETE ON dist_linhas BEGIN
    DELETE FROM dist_valores WHERE linha_id = OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS trg_dfx_equipamento_apagado AFTER DELETE ON equipment BEGIN
    DELETE FROM stock_indisponivel WHERE equipment_id = OLD.id;
    UPDATE consumables SET equipment_id = NULL WHERE equipment_id = OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS trg_dfx_consumivel_apagado AFTER DELETE ON consumables BEGIN
    DELETE FROM stock_movimentos WHERE consumable_id = OLD.id;
END;

CREATE TABLE IF NOT EXISTS devilfx_migracoes (
    versao INTEGER PRIMARY KEY,
    descricao TEXT NOT NULL,
    aplicada_em DATETIME NOT NULL
);
"""


def caminho_bd() -> Path:
    import app.config as cfg  # noqa: PLC0415

    return Path(cfg.DB_PATH)


def agora() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


@contextmanager
def ligacao(caminho: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Ligação SQLite com chaves estrangeiras ativas; faz commit ou rollback."""
    con = sqlite3.connect(str(caminho or caminho_bd()), timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def consultar(sql: str, params: tuple | dict = (), caminho: Path | None = None) -> list[dict[str, Any]]:
    with ligacao(caminho) as con:
        return [dict(r) for r in con.execute(sql, params).fetchall()]


def um(sql: str, params: tuple | dict = (), caminho: Path | None = None) -> dict[str, Any] | None:
    linhas = consultar(sql, params, caminho)
    return linhas[0] if linhas else None


def executar(sql: str, params: tuple | dict = (), caminho: Path | None = None) -> int:
    with ligacao(caminho) as con:
        cur = con.execute(sql, params)
        return int(cur.lastrowid or 0)


def _colunas(con: sqlite3.Connection, tabela: str) -> set[str]:
    return {r["name"] for r in con.execute(f"PRAGMA table_info({tabela})")}


def _precisa_migrar(con: sqlite3.Connection) -> bool:
    tabelas = {r["name"] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "devilfx_migracoes" not in tabelas:
        return True
    feito = con.execute("SELECT MAX(versao) AS v FROM devilfx_migracoes").fetchone()["v"] or 0
    if feito < VERSAO_ESQUEMA:
        return True
    return any(tab not in tabelas or col not in _colunas(con, tab) for tab, col, _ in _COLUNAS_NOVAS)


def _copia_de_seguranca(origem: Path, pasta: Path) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"devilfx_backup_antes_v1.3_{datetime.now():%Y%m%d_%H%M%S}.sqlite3"
    fonte = sqlite3.connect(str(origem))
    alvo = sqlite3.connect(str(destino))
    try:
        fonte.backup(alvo)
    finally:
        alvo.close()
        fonte.close()
    return destino


def migrar(caminho: Path | None = None, pasta_backups: Path | None = None) -> Path | None:
    """Aplica a migração 1.3 se necessário. Devolve o caminho do backup criado.

    Corre depois de ``app.db.database.init_db()`` (que garante o esquema 1.2.1).
    """
    caminho = Path(caminho or caminho_bd())
    with ligacao(caminho) as con:
        if not _precisa_migrar(con):
            return None

    if pasta_backups is None:
        import app.config as cfg  # noqa: PLC0415

        pasta_backups = Path(cfg.BACKUP_DIR)
    backup = _copia_de_seguranca(caminho, pasta_backups)

    with ligacao(caminho) as con:
        primeira_vez = "stock_total" not in _colunas(con, "equipment")
        con.executescript("DROP TRIGGER IF EXISTS trg_dfx_equipamento_apagado;")
        tabelas = {r["name"] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        pendentes = []
        for tabela, coluna, tipo in _COLUNAS_NOVAS:
            if tabela not in tabelas:
                pendentes.append((tabela, coluna, tipo))
            elif coluna not in _colunas(con, tabela):
                con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
        con.executescript(_TABELAS_NOVAS)
        for tabela, coluna, tipo in pendentes:
            if coluna not in _colunas(con, tabela):
                con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
        if primeira_vez:
            # Na 1.2.1 a quantidade em armazém era anotada no campo "unidade"
            # (ex.: "8"). Aproveita-se esse número como stock inicial; o campo
            # original fica como estava.
            for r in con.execute("SELECT id, unidade FROM equipment").fetchall():
                texto = (r["unidade"] or "").strip()
                if texto.isdigit():
                    con.execute("UPDATE equipment SET stock_total = ? WHERE id = ?", (int(texto), r["id"]))
        con.execute(
            "INSERT OR REPLACE INTO devilfx_migracoes (versao, descricao, aplicada_em) VALUES (?, ?, ?)",
            (VERSAO_ESQUEMA, "Stock, distribuição por artista, palcos e consumíveis associados a máquinas", agora()),
        )
    return backup
