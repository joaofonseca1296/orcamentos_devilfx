"""Testes de fumo da interface (fora de ecrã) sobre a cópia dos dados reais."""

from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtWidgets import QApplication

from devilfx import bd, stock
from tests import exemplo_latas


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    return app


@pytest.fixture()
def janela(base, qapp):
    from app.db.database import get_engine, init_db
    from app.ui.theme import build_qss

    get_engine().dispose()  # a base foi substituída pela fixture
    init_db()
    qapp.setStyleSheet(build_qss())
    from devilfx.ui.janela import JanelaPrincipal

    j = JanelaPrincipal()
    j.resize(1440, 900)
    j.show()
    qapp.processEvents()
    yield j
    j.close()
    j.deleteLater()
    qapp.processEvents()


def test_navegacao_completa(janela, qapp):
    j = janela
    assert j.stack.currentWidget() is j.painel
    visiveis = [k for k, b in j._nav_buttons.items() if not b.isHidden()]
    assert set(visiveis) == {"inicio", "orcamentos", "clientes_crm", "distribuicao", "stock", "cronogramas",
                             "catalogo", "configuracoes"}
    for chave in visiveis:
        j._nav_select(chave)
        qapp.processEvents()
        assert [k for k, b in j._nav_buttons.items() if b.isChecked()] == [chave]
    # ecrãs originais continuam a funcionar
    j._abrir_editor(4)
    qapp.processEvents()
    assert j.editor_orcamento is not None
    j._voltar_da_edicao()
    j._abrir_cronograma(1)
    qapp.processEvents()
    assert j.editor_cronograma is not None
    j._voltar_do_cronograma()
    assert "DevilFx 1.3" in qapp.styleSheet()


def test_painel_mostra_alertas_e_navega(janela, qapp):
    j = janela
    bd.executar("UPDATE budgets SET data_inicial = date('now', '+3 day'), data_final = date('now', '+3 day') "
                "WHERE id IN (5, 6)")
    j.painel.atualizar()
    assert j.painel.tab_eventos.rowCount() >= 2
    assert int(j.painel.kpi_alertas.valor.text()) >= 1
    conflito = stock.conflitos()[0]
    j._ir_para("stock_disponibilidade", (conflito.inicio, conflito.fim))
    assert j.stack.currentWidget() is j.stock_view
    assert j.stock_view.aviso_conflitos.isVisible()
    j._ir_para("distribuicao", 4)
    assert j.distribuicao.budget_id == 4


def test_grelha_de_distribuicao_edita_e_valida(janela, qapp, monkeypatch):
    j = janela
    erros = []
    monkeypatch.setattr("devilfx.ui.distribuicao_view.erro", lambda _p, _t, msg: erros.append(msg))
    exemplo_latas.criar(4)
    j._nav_select("distribuicao")
    j.distribuicao.abrir(4)
    v = j.distribuicao
    g = v.grelha
    m = v.matriz
    assert [a.nome for a in m.artistas][:2] == ["KURA", "WET BED GANG"]
    from devilfx.ui.distribuicao_view import COL_PRIMEIRO_ARTISTA, COL_TOTAL

    assert g.item(v._linha_artistas, COL_PRIMEIRO_ARTISTA).text() == "KURA"

    def celula_de(texto):
        for r in range(g.rowCount()):
            it = g.item(r, 1)
            if it is not None and texto in it.text():
                return r
        raise AssertionError(texto)

    r = celula_de("FLAMEBLAZER")
    assert g.item(r, COL_TOTAL).text() == "máx. 6"
    g.item(r, COL_PRIMEIRO_ARTISTA).setText("9")  # KURA pede 9, só há 8
    for _ in range(5):
        qapp.processEvents()
    assert v.matriz.valor(next(l.id for l in v.matriz.linhas if "FLAMEBLAZER" in l.descricao), m.artistas[0].id) == "9"
    r = celula_de("FLAMEBLAZER")
    assert "livre" in v.grelha.item(r, COL_PRIMEIRO_ARTISTA).toolTip()
    assert v.aviso.property("tom") == "erro"
    v.grelha.item(r, COL_PRIMEIRO_ARTISTA).setText("-2")  # inválido: é reposto
    for _ in range(5):
        qapp.processEvents()
    assert erros == ["A quantidade não pode ser negativa."]
    assert v.grelha.item(celula_de("FLAMEBLAZER"), COL_PRIMEIRO_ARTISTA).text() == "9"
    # mudar o grupo de uma linha
    r = celula_de("Stadiumshot-25Caps")
    v.grelha.item(r, 0).setText("STADIUM SHOT")
    for _ in range(5):
        qapp.processEvents()
    assert any(l.grupo_efetivo == "STADIUM SHOT" and "25Caps" in l.descricao for l in v.matriz.linhas)


def test_stock_view_reflete_alteracoes(janela, qapp):
    j = janela
    j._nav_select("stock")
    s = j.stock_view
    assert s.tab_equip.rowCount() == 9 and s.tab_cons.rowCount() == 15
    stock.definir_stock_total(3, 6)
    stock.registar_indisponibilidade(3, 2, "avariado", "Teste", date.today())
    s.atualizar()
    linha = next(r for r in range(s.tab_equip.rowCount()) if "ECO2JET" in s.tab_equip.item(r, 0).text())
    assert s.tab_equip.item(linha, 3).text() == "6"
    assert s.tab_equip.item(linha, 4).text() == "2"
    assert s.tab_equip.item(linha, 5).text() == "4"
    assert s.tab_ind.rowCount() == 1


def test_clientes_crm_lista_ficha_e_guarda(janela, qapp):
    j = janela
    j._nav_select("clientes_crm")
    c = j.clientes_crm
    assert c.lista.rowCount() == 4
    c.pesquisa.setText("liveact")
    assert c.lista.rowCount() == 1
    assert c.historico.rowCount() == 4
    assert c._guardar({"nome": "Cliente Teste", "pessoa_contacto": "Ana", "nif": "", "telefone": "", "email": "",
                       "morada": "", "codigo_postal": "", "localidade": "Porto", "pais": "Portugal",
                       "observacoes": "", "ativo": True}, None)
    c.pesquisa.setText("")
    c.atualizar()
    assert c.lista.rowCount() == 5
    novo = bd.um("SELECT * FROM clients WHERE nome = 'Cliente Teste'")
    assert novo["localidade"] == "Porto" and novo["criado_em"]


def test_grelha_com_palcos_e_preenchimento_de_consumiveis(janela, qapp):
    from devilfx import distribuicao as dist
    from devilfx.ui.distribuicao_view import COL_PRIMEIRO_ARTISTA

    m = dist.carregar_matriz(3)
    flame = next(l for l in m.linhas if "FLAMEBLAZER" in l.descricao)
    fluido = next(l for l in m.linhas if "Flame Fluid" in l.descricao)
    stock.associar_consumivel(fluido.origem_id, flame.origem_id)
    a = dist.adicionar_artista(m.plano["id"], date(2026, 10, 29), "DILLAZ", palco="Palco Principal")
    b = dist.adicionar_artista(m.plano["id"], date(2026, 10, 29), "DJ RIDE", palco="Palco Secundário")
    v = janela.distribuicao
    janela._nav_select("distribuicao")
    v.abrir(3)
    g = v.grelha
    assert v._linha_artistas == 2  # há uma linha extra com os palcos
    assert g.item(1, COL_PRIMEIRO_ARTISTA).text() == "PALCO PRINCIPAL"
    assert g.item(1, COL_PRIMEIRO_ARTISTA + 1).text() == "PALCO SECUNDÁRIO"
    linha = next(r for r in range(g.rowCount()) if g.item(r, 1) is not None and "FLAMEBLAZER" in g.item(r, 1).text())
    g.item(linha, COL_PRIMEIRO_ARTISTA).setText("6")
    for _ in range(5):
        qapp.processEvents()
    assert v.matriz.valor(fluido.id, a) == "6"  # o fluido associado foi preenchido
    dist.definir_valor(fluido.id, b, "9")
    v._recarregar()
    v.grelha.item(linha, COL_PRIMEIRO_ARTISTA + 1).setText("2")
    for _ in range(5):
        qapp.processEvents()
    assert v.matriz.valor(fluido.id, b) == "9"  # não substitui o que já estava escrito
    v.auto_consumiveis.setChecked(False)
    v.grelha.item(linha, COL_PRIMEIRO_ARTISTA).setText("")
    for _ in range(5):
        qapp.processEvents()
    assert v.matriz.valor(fluido.id, a) == "6"
