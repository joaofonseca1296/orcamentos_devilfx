from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from devilfx import bd, distribuicao as dist, stock

TABELAS_ORIGINAIS = [
    "company_settings", "clients", "equipment", "consumables", "human_resources", "transports",
    "budgets", "budget_lines", "cronogramas", "cronograma_dias", "cronograma_palcos",
    "cronograma_artistas_seccoes", "cronograma_blocos_efeito", "cronograma_linhas_material",
]


def _conteudo(caminho: Path, tabela: str, colunas: list[str]):
    con = sqlite3.connect(str(caminho))
    try:
        return con.execute(f"SELECT {', '.join(colunas)} FROM {tabela} ORDER BY id").fetchall()
    finally:
        con.close()


def test_migracao_preserva_todos_os_dados(base):
    from tests.conftest import ORIGINAL

    con = sqlite3.connect(str(ORIGINAL))
    for tabela in TABELAS_ORIGINAIS:
        colunas = [r[1] for r in con.execute(f"PRAGMA table_info({tabela})")]
        assert _conteudo(base, tabela, colunas) == _conteudo(ORIGINAL, tabela, colunas), tabela
    con.close()
    assert bd.um("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert bd.consultar("PRAGMA foreign_key_check") == []


def test_migracao_faz_backup_e_e_idempotente(base):
    import app.config as cfg

    copias = list(Path(cfg.BACKUP_DIR).glob("devilfx_backup_antes_v1.3_*.sqlite3"))
    assert copias, "a migração tem de criar uma cópia de segurança"
    assert bd.migrar() is None  # segunda vez: nada a fazer, sem novo backup


def test_stock_inicial_vem_do_campo_unidade(base):
    eq = {e["nome"]: e["stock_total"] for e in stock.listar_equipamento()}
    assert eq["MAGICFX® FLAMEBLAZER"] == 8
    assert eq["MAGICFX® STADIUMSHOT III"] == 4
    assert eq["MAGICFX® ECO2JET"] == 0  # sem número no campo original


def test_disponibilidade_e_conflitos_no_mesmo_dia(base):
    # 7 Nov 2026: GNTK e Calema Tour no mesmo dia.
    dia = date(2026, 11, 7)
    disp = {d.nome: d for d in stock.disponibilidade(dia, dia)}
    reservado = sum(
        r["q"] for r in bd.consultar(
            "SELECT SUM(l.quantidade) AS q FROM budget_lines l JOIN budgets b ON b.id = l.budget_id "
            "WHERE l.origem_tipo='equipment' AND l.origem_id=1 AND b.data_inicial='2026-11-07'"))
    flame = disp["MAGICFX® FLAMEBLAZER"]
    assert flame.reservado == reservado
    assert flame.livre == 8 - reservado
    conf = stock.conflitos(desde=date(2026, 11, 1), ate=date(2026, 11, 30))
    assert all(c.necessario > c.utilizavel for c in conf)
    assert (flame.livre < 0) == any(c.equipment_id == 1 for c in conf)


def test_manutencao_reduz_disponibilidade_e_resolver_repoe(base):
    dia = date(2026, 12, 19)
    antes = {d.equipment_id: d.livre for d in stock.disponibilidade(dia, dia)}
    reg = stock.registar_indisponibilidade(1, 3, "manutencao", "Válvula", date(2026, 12, 1))
    depois = {d.equipment_id: d.livre for d in stock.disponibilidade(dia, dia)}
    assert depois[1] == antes[1] - 3
    stock.resolver_indisponibilidade(reg, em=date(2026, 12, 10))
    assert {d.equipment_id: d.livre for d in stock.disponibilidade(dia, dia)}[1] == antes[1]
    with pytest.raises(ValueError):
        stock.registar_indisponibilidade(1, 0, "manutencao", "", dia)


def test_orcamentos_recusados_nao_reservam(base):
    dia = date(2026, 12, 19)
    antes = {d.equipment_id: d.reservado for d in stock.disponibilidade(dia, dia)}
    assert antes[3] == 2  # ECO2JET no orçamento 8
    bd.executar("UPDATE budgets SET estado = 'Recusado' WHERE id = 8")
    assert {d.equipment_id: d.reservado for d in stock.disponibilidade(dia, dia)}[3] == 0


def test_movimentos_de_consumiveis(base):
    stock.registar_movimento(1, "entrada", Decimal("20"), "Compra")
    stock.registar_movimento(1, "saida", Decimal("6"))
    assert stock.stock_atual(1) == Decimal("14")
    stock.registar_movimento(1, "acerto", Decimal("10"), "Inventário")
    assert stock.stock_atual(1) == Decimal("10")
    with pytest.raises(ValueError):
        stock.registar_movimento(1, "saida", Decimal("0"))
    stock.definir_stock_minimo(1, Decimal("12"))
    item = next(s for s in stock.stock_consumiveis(hoje=date(2026, 11, 15)) if s.consumable_id == 1)
    assert item.abaixo_do_minimo and item.em_alerta


def test_saida_de_stock_por_orcamento(base):
    hoje = date(2026, 11, 15)
    previsto = {s.consumable_id: s.previsto for s in stock.stock_consumiveis(hoje)}
    assert previsto[12] >= 2  # Spark Powder no orçamento 8 (19 Dez)
    n = stock.dar_saida_orcamento(8, em=hoje)
    assert n == 3
    assert stock.stock_atual(11) == Decimal("-20")
    depois = {s.consumable_id: s.previsto for s in stock.stock_consumiveis(hoje)}
    assert depois[12] == previsto[12] - 2  # deixa de contar como necessidade futura
    with pytest.raises(ValueError):
        stock.dar_saida_orcamento(8)
    assert stock.anular_saida_orcamento(8) == 3
    assert stock.stock_atual(11) == Decimal("0")


def test_distribuicao_grelha_completa(base):
    m = dist.carregar_matriz(4)  # Festa das Latas
    tipos = [l.tipo for l in m.linhas]
    assert tipos == sorted(tipos, key=["equipment", "consumable", "livre"].index)
    stadium = next(l for l in m.linhas if "STADIUMSHOT" in l.descricao)
    assert stadium.orcamentado == Decimal("4")  # duas linhas do orçamento (2 + 2) agregadas
    plano = m.plano["id"]
    kura = dist.adicionar_artista(plano, date(2026, 10, 1), "KURA")
    wet = dist.adicionar_artista(plano, date(2026, 10, 2), "WET BED GANG")
    pablu = dist.adicionar_artista(plano, date(2026, 10, 2), "DJ PABLU")
    flame = next(l for l in m.linhas if "FLAMEBLAZER" in l.descricao)
    fluido = next(l for l in m.linhas if "Flame Fluid" in l.descricao)
    dist.definir_valor(flame.id, kura, "6")
    dist.definir_valor(flame.id, wet, "5")
    dist.definir_valor(flame.id, pablu, "4")
    dist.definir_valor(fluido.id, kura, "6")
    dist.definir_valor(fluido.id, wet, "5")
    dist.definir_valor(fluido.id, pablu, "4")
    nota = dist.adicionar_linha(plano, dist.TIPO_LIVRE, "Biodegradável e ignífugo", "STADIUM SHOT")
    disparos = dist.adicionar_linha(plano, dist.TIPO_LIVRE, "disparos confetis brancos", "STADIUM SHOT")
    dist.definir_valor(nota, kura, "x")
    dist.definir_valor(disparos, kura, "4")

    m = dist.carregar_matriz(4)
    flame = next(l for l in m.linhas if l.id == flame.id)
    assert m.maximo_no_dia(flame, date(2026, 10, 2)) == Decimal("5")  # máquinas reutilizadas no dia
    assert m.total_linha(flame) == Decimal("6")
    fluido = next(l for l in m.linhas if l.id == fluido.id)
    assert m.total_linha(fluido) == Decimal("15")  # consumíveis somam
    assert m.avisos_linha[fluido.id].nivel == "aviso"  # 15 > 14 orçamentado
    aviso = m.avisos_celula[(flame.id, kura)]
    assert aviso.nivel == "aviso" and "orçamento tem 4" in aviso.mensagem  # 6 > 4 orçamentado, 8 em stock

    folhas = dist.estrutura_por_artista(m)
    assert [f["artista"].nome for f in folhas] == ["KURA", "WET BED GANG", "DJ PABLU"]
    grupos = dict(folhas[0]["grupos"])
    assert "6 x MAGICFX® FLAMEBLAZER" in grupos["Flame"]
    assert grupos["STADIUM SHOT"] == ["Biodegradável e ignífugo", "4 disparos confetis brancos"]

    resumo = dist.resumo_por_dia(m)
    dia2 = next(r for r in resumo if r["dia"] == date(2026, 10, 2))
    assert dict((l.id, q) for l, q in dia2["itens"])[fluido.id] == Decimal("9")


def test_distribuicao_acusa_falta_de_stock(base):
    m = dist.carregar_matriz(4)
    plano = m.plano["id"]
    a = dist.adicionar_artista(plano, date(2026, 10, 1), "KURA")
    flame = next(l for l in m.linhas if "FLAMEBLAZER" in l.descricao)
    dist.definir_valor(flame.id, a, "9")  # só existem 8
    m = dist.carregar_matriz(4)
    assert m.avisos_celula[(flame.id, a)].nivel == "erro"


def test_artistas_duplicar_mover_remover(base):
    m = dist.carregar_matriz(4)
    plano = m.plano["id"]
    a = dist.adicionar_artista(plano, date(2026, 10, 2), "A")
    b = dist.adicionar_artista(plano, date(2026, 10, 2), "B")
    linha = m.linhas[0]
    dist.definir_valor(linha.id, a, "3")
    c = dist.duplicar_artista(a, "C", date(2026, 10, 3))
    m = dist.carregar_matriz(4)
    assert m.valor(linha.id, c) == "3"
    assert dist.mover_artista(b, -1) is True
    assert [x.nome for x in dist.carregar_matriz(4).artistas] == ["B", "A", "C"]
    assert dist.mover_artista(b, -1) is False
    dist.remover_artista(a)
    assert bd.consultar("SELECT * FROM dist_valores WHERE artista_id = ?", (a,)) == []
    dist.definir_valor(linha.id, c, "0")
    assert dist.carregar_matriz(4).valor(linha.id, c) == ""
    with pytest.raises(ValueError):
        dist.adicionar_artista(plano, date(2026, 10, 2), "  ")


def test_sincronizar_acrescenta_artigos_novos_sem_duplicar(base):
    m = dist.carregar_matriz(8)
    n = len(m.linhas)
    assert dist.sincronizar_linhas(m.plano["id"]) == 0
    bd.executar(
        "INSERT INTO budget_lines (budget_id, categoria, origem_tipo, origem_id, descricao, observacoes, quantidade, "
        "dias_horas, modo_calculo, preco_unitario, desconto_percentagem, desconto_valor, taxa_iva, incluido, oferecido, "
        "isento_iva, ordem) VALUES (8, 'Equipamentos', 'equipment', 1, 'MAGICFX® FLAMEBLAZER', '', 2, 1, 'dias', 65, 0, 0, 23, 0, 0, 0, 99)")
    assert len(dist.carregar_matriz(8).linhas) == n + 1


def test_mover_linha_muda_a_ordem_dos_grupos(base):
    m = dist.carregar_matriz(4)
    equip = [l for l in m.linhas if l.tipo == "equipment"]
    ultimo = equip[-1]
    assert dist.mover_linha(ultimo.id, -1) is True
    depois = [l.id for l in dist.carregar_matriz(4).linhas if l.tipo == "equipment"]
    assert depois.index(ultimo.id) == len(equip) - 2
    assert dist.mover_linha(depois[0], -1) is False
    tipos = [l.tipo for l in dist.carregar_matriz(4).linhas]
    assert tipos == sorted(tipos, key=["equipment", "consumable", "livre"].index)


def test_apagar_orcamento_nos_ecras_originais_limpa_a_distribuicao(base):
    m = dist.carregar_matriz(8)
    a = dist.adicionar_artista(m.plano["id"], date(2026, 12, 19), "DJ")
    dist.definir_valor(m.linhas[0].id, a, "2")
    stock.dar_saida_orcamento(8)
    con = sqlite3.connect(str(base))  # sem PRAGMA foreign_keys, como os ecrãs originais
    con.execute("DELETE FROM budget_lines WHERE budget_id = 8")
    con.execute("DELETE FROM budgets WHERE id = 8")
    con.commit()
    con.close()
    for tabela in ("dist_planos", "dist_artistas", "dist_linhas", "dist_valores"):
        assert bd.consultar(f"SELECT * FROM {tabela}") == [], tabela
    movs = bd.consultar("SELECT budget_id FROM stock_movimentos")
    assert len(movs) == 3 and all(m["budget_id"] is None for m in movs)  # o histórico de stock mantém-se


def test_catalogo_original_continua_a_gravar_depois_da_migracao(base):
    from app.db import repositories
    from app.db.database import get_engine, init_db
    from app.db.models import Consumable, Equipment

    get_engine().dispose()
    init_db()
    repositories.guardar(Equipment, {"referencia": "T1", "nome": "Máquina Teste", "descricao": "", "categoria": "X",
                                     "preco_dia": 10, "preco_semana": 0, "caucao": 0, "unidade": "", "ativo": True,
                                     "observacoes": ""})
    repositories.guardar(Consumable, {"referencia": "C1", "nome": "Consumível Teste", "descricao": "",
                                      "unidade": "un", "preco_unitario": 1, "custo_interno": None, "ativo": True})
    novo = bd.um("SELECT stock_total, grupo_efeito FROM equipment WHERE nome = 'Máquina Teste'")
    assert novo == {"stock_total": 0, "grupo_efeito": ""}
    assert bd.um("SELECT stock_minimo FROM consumables WHERE nome = 'Consumível Teste'")["stock_minimo"] == 0
    dup = repositories.duplicar(Equipment, 1)
    assert dup is not None or bd.um("SELECT COUNT(*) AS n FROM equipment")["n"] == 11
