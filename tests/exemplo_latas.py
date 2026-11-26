"""Reproduz a listagem real da Festa das Latas 2026 (usado nos testes e nas capturas)."""

from __future__ import annotations

from datetime import date

from devilfx import bd, distribuicao as dist

PROGRAMA = [
    (date(2026, 10, 1), "KURA", {"co2": 4, "flame": 6, "stadium": 4},
     ["4 disparos confetis brancos", "4 disparos serpentinas branco / multicolor"]),
    (date(2026, 10, 2), "WET BED GANG", {"flame": 5, "stadium": 2},
     ["2 disparos confetis branco / multicolor", "4 disparos serpentinas branco / multicolor"]),
    (date(2026, 10, 2), "DJ PABLU", {"co2": 4, "flame": 4, "stadium": 2},
     ["2 disparos confetis brancos", "2 disparos confetis branco / multicolor"]),
    (date(2026, 10, 3), "RICHIE CAMPBELL", {}, []),
    (date(2026, 10, 3), "CROMOS DA NOITE", {"co2": 4, "flame": 4, "stadium": 2},
     ["2 disparos confetis brancos", "2 disparos confetis branco / multicolor"]),
    (date(2026, 10, 4), "NÉMANUS", {"co2": 4, "flame": 4, "stadium": 2},
     ["1 disparo confetis + streamers multicolor", "1 disparo confetis brancos", "1 disparo streamers brancos"]),
]


def criar(budget_id: int = 4) -> None:
    m = dist.carregar_matriz(budget_id)
    plano = m.plano["id"]
    dist.atualizar_plano(plano, "2026-FL-02", "Special Effects · Confetti & CO2")

    def linha(texto):
        return next(l for l in m.linhas if texto in l.descricao)

    pares = {
        "co2": (linha("ECO2JET").id, linha("ECO2JET Fluid").id, "CO2 JET"),
        "flame": (linha("FLAMEBLAZER").id, linha("Flame Fluid").id, "FIRE MACHINE"),
        "stadium": (linha("STADIUMSHOT").id, None, "STADIUM SHOT"),
    }
    # o primeiro "ECO2JET" encontrado tem de ser a máquina, não o fluido
    pares["co2"] = (next(l.id for l in m.linhas if l.tipo == "equipment" and "ECO2JET" in l.descricao),
                    pares["co2"][1], "CO2 JET")
    from devilfx import stock

    origem = {l.id: l.origem_id for l in m.linhas}
    for maquina, fluido, grupo in pares.values():
        stock.definir_grupo_efeito(origem[maquina], grupo)  # nome do efeito no catálogo
        if fluido:
            stock.associar_consumivel(origem[fluido], origem[maquina])  # o fluido herda o cartão da máquina
    while dist.mover_linha(pares["co2"][0], -1):  # CO2 primeiro, como na listagem real
        pass
    livres: dict[str, int] = {}
    nota = dist.adicionar_linha(plano, dist.TIPO_LIVRE, "Biodegradável e ignífugo", "STADIUM SHOT")
    for dia, nome, maquinas, disparos in PROGRAMA:
        artista = dist.adicionar_artista(plano, dia, nome)
        for chave, qtd in maquinas.items():
            maquina, fluido, _ = pares[chave]
            dist.definir_valor(maquina, artista, str(qtd))
            if fluido:
                dist.definir_valor(fluido, artista, str(qtd))
        for texto in disparos:
            qtd, _, descricao = texto.partition(" ")
            if descricao not in livres:
                livres[descricao] = dist.adicionar_linha(plano, dist.TIPO_LIVRE, descricao, "STADIUM SHOT")
            dist.definir_valor(livres[descricao], artista, qtd)
        if disparos:
            dist.definir_valor(nota, artista, "x")
    # a nota geral fica no fim do grupo
    bd.executar("UPDATE dist_linhas SET ordem = 99999 WHERE id = ?", (nota,))
