from __future__ import annotations

from datetime import date
from decimal import Decimal

from devilfx import bd, distribuicao as dist, pdf_listagem, stock

D1, D2 = date(2026, 10, 29), date(2026, 10, 30)


def _linha(m, texto, tipo=None):
    return next(l for l in m.linhas if texto in l.descricao and (tipo is None or l.tipo == tipo))


def _preparar():
    """Arraial de Engenharia (orçamento 3) com dois palcos."""
    m = dist.carregar_matriz(3)
    flame = _linha(m, "FLAMEBLAZER")
    fluido = _linha(m, "Flame Fluid")
    stock.definir_grupo_efeito(flame.origem_id, "FIRE MACHINE")
    stock.associar_consumivel(fluido.origem_id, flame.origem_id)
    p = m.plano["id"]
    ids = {
        "dillaz": dist.adicionar_artista(p, D1, "DILLAZ", palco="Palco Principal"),
        "dj": dist.adicionar_artista(p, D1, "DJ RIDE", palco="Palco Secundário"),
        "plutonio": dist.adicionar_artista(p, D1, "PLUTONIO", palco="Palco Principal"),
        "outro": dist.adicionar_artista(p, D2, "PROFJAM", palco="Palco Principal"),
    }
    return flame, fluido, ids


def test_consumivel_herda_o_cartao_da_maquina(base):
    flame, fluido, ids = _preparar()
    dist.definir_valor(flame.id, ids["dillaz"], "6")
    dist.definir_valor(fluido.id, ids["dillaz"], "6")
    m = dist.carregar_matriz(3)
    assert _linha(m, "Flame Fluid").grupo_efetivo == "FIRE MACHINE"
    assert _linha(m, "Flame Fluid").grupo == ""  # nada gravado na grelha: segue o catálogo
    folha = next(f for f in dist.estrutura_por_artista(m) if f["artista"].nome == "DILLAZ")
    assert folha["grupos"] == [("FIRE MACHINE", ["6 x MAGICFX® FLAMEBLAZER", "6 x MAGICFX® Flame Fluid Isopar 10L"])]
    # mudar o nome do efeito no catálogo reflete-se sem tocar na grelha
    stock.definir_grupo_efeito(flame.origem_id, "FOGO")
    assert _linha(dist.carregar_matriz(3), "Flame Fluid").grupo_efetivo == "FOGO"
    # um grupo escrito à mão neste evento tem prioridade
    dist.atualizar_linha(fluido.id, grupo="FLUIDOS")
    assert _linha(dist.carregar_matriz(3), "Flame Fluid").grupo_efetivo == "FLUIDOS"
    # desassociar: deixa de herdar
    dist.atualizar_linha(fluido.id, grupo="")
    stock.associar_consumivel(fluido.origem_id, None)
    assert _linha(dist.carregar_matriz(3), "Flame Fluid").grupo_efetivo == ""


def test_consumivel_fica_logo_a_seguir_a_sua_maquina(base):
    flame, fluido, ids = _preparar()
    m = dist.carregar_matriz(3)
    eco = _linha(m, "ECO2JET", "equipment")
    eco_fluido = _linha(m, "ECO2JET Fluid")
    stock.definir_grupo_efeito(eco.origem_id, "FIRE MACHINE")  # duas máquinas no mesmo cartão
    stock.associar_consumivel(eco_fluido.origem_id, eco.origem_id)
    for linha in (flame, fluido, eco, eco_fluido):
        dist.definir_valor(linha.id, ids["dillaz"], "4")
    folha = next(f for f in dist.estrutura_por_artista(dist.carregar_matriz(3)) if f["artista"].nome == "DILLAZ")
    textos = dict(folha["grupos"])["FIRE MACHINE"]
    assert textos.index("4 x MAGICFX® FLAMEBLAZER") + 1 == textos.index("4 x MAGICFX® Flame Fluid Isopar 10L")
    assert textos.index("4 x MAGICFX® ECO2JET") + 1 == textos.index("4 x MAGICFX® ECO2JET Fluid 5L")


def test_palcos_agrupam_e_somam_maquinas_em_simultaneo(base):
    flame, _fluido, ids = _preparar()
    m = dist.carregar_matriz(3)
    assert [(a.data, a.palco, a.nome) for a in m.artistas] == [
        (D1, "Palco Principal", "DILLAZ"), (D1, "Palco Principal", "PLUTONIO"),
        (D1, "Palco Secundário", "DJ RIDE"), (D2, "Palco Principal", "PROFJAM")]
    assert m.palcos_do_dia(D1) == ["Palco Principal", "Palco Secundário"]
    dist.definir_valor(flame.id, ids["dillaz"], "4")
    dist.definir_valor(flame.id, ids["plutonio"], "3")
    dist.definir_valor(flame.id, ids["dj"], "2")
    m = dist.carregar_matriz(3)
    flame = _linha(m, "FLAMEBLAZER")
    assert m.maximo_no_palco(flame, D1, "Palco Principal") == Decimal(4)  # reutilizadas no mesmo palco
    assert m.maximo_no_dia(flame, D1) == Decimal(6)  # palcos em simultâneo: 4 + 2
    aviso = m.avisos_celula[(flame.id, ids["dillaz"])]  # 6 > 4 orçamentadas
    assert aviso.nivel == "aviso" and "São precisas 6" in aviso.mensagem
    dist.definir_valor(flame.id, ids["dj"], "5")  # 4 + 5 = 9 > 8 em stock
    m = dist.carregar_matriz(3)
    assert m.avisos_celula[(flame.id, ids["dj"])].nivel == "erro"
    assert (flame.id, ids["plutonio"]) not in m.avisos_celula  # não é o pico do seu palco
    # mover só troca dentro do mesmo dia e palco
    assert dist.mover_artista(ids["plutonio"], -1) is True
    assert [a.nome for a in dist.carregar_matriz(3).artistas][:2] == ["PLUTONIO", "DILLAZ"]
    assert dist.mover_artista(ids["dj"], -1) is False
    # mudar de palco reagrupa
    dist.atualizar_artista(ids["dillaz"], D1, "DILLAZ", palco="Palco Secundário")
    assert [(a.palco, a.nome) for a in dist.carregar_matriz(3).artistas if a.data == D1] == [
        ("Palco Principal", "PLUTONIO"), ("Palco Secundário", "DJ RIDE"), ("Palco Secundário", "DILLAZ")]
    assert dist.palcos_conhecidos()[:2] == ["Palco Principal", "Palco Secundário"]


def test_pdf_com_faixas_de_palco(base, tmp_path):
    from pypdf import PdfReader

    flame, fluido, ids = _preparar()
    for a in ("dillaz", "dj"):
        dist.definir_valor(flame.id, ids[a], "6")
        dist.definir_valor(fluido.id, ids[a], "6")
    corrido = [p.extract_text() for p in PdfReader(str(pdf_listagem.gerar_listagem(
        3, tmp_path / "c.pdf", incluir_capa=False, incluir_resumo=False, folha_por_artista=False))).pages]
    assert len(corrido) == 2  # um dia por página
    d1 = corrido[0]
    assert d1.index("PALCO PRINCIPAL") < d1.index("DILLAZ") < d1.index("PLUTONIO") < d1.index("PALCO SECUNDÁRIO") \
        < d1.index("DJ RIDE")
    assert d1.count("PALCO PRINCIPAL") == 1 and "Sem equipamento" in d1
    assert d1.index("FIRE MACHINE") < d1.index("6 x MAGICFX® FLAMEBLAZER") < d1.index("6 x MAGICFX® Flame Fluid")
    por_folha = [p.extract_text() for p in PdfReader(str(pdf_listagem.gerar_listagem(
        3, tmp_path / "f.pdf", incluir_capa=False, incluir_resumo=False, folha_por_artista=True))).pages]
    assert len(por_folha) == 4
    assert "PALCO SECUNDÁRIO" in por_folha[2] and "DJ RIDE" in por_folha[2] and "DILLAZ" not in por_folha[2]


def test_base_da_versao_1_3_0_e_atualizada_sem_perder_nada(base):
    """Quem já abriu a 1.3.0 tem o esquema v1 (sem palcos nem associação)."""
    m = dist.carregar_matriz(3)
    a = dist.adicionar_artista(m.plano["id"], D1, "DILLAZ")
    dist.definir_valor(m.linhas[0].id, a, "3")
    with bd.ligacao() as con:
        con.execute("DROP TRIGGER trg_dfx_equipamento_apagado")
        con.execute("ALTER TABLE dist_planos DROP COLUMN palcos_json")
        con.execute("ALTER TABLE dist_artistas DROP COLUMN palco")
        con.execute("ALTER TABLE consumables DROP COLUMN equipment_id")
        con.execute("UPDATE devilfx_migracoes SET versao = 1")
    assert bd.migrar() is not None
    assert bd.migrar() is None
    m = dist.carregar_matriz(3)
    assert [(x.nome, x.palco) for x in m.artistas] == [("DILLAZ", "")]
    assert m.valor(m.linhas[0].id, a) == "3"
    assert not m.tem_palcos()
    assert bd.um("SELECT stock_total FROM equipment WHERE id = 1")["stock_total"] == 8  # não volta a ser reposto
