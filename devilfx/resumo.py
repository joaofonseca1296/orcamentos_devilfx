"""Dados agregados para o painel inicial e para a ficha de cliente."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from devilfx import bd, stock

ESTADOS_EM_ABERTO = ("Rascunho", "Enviado")


@dataclass
class Alerta:
    tom: str  # "erro" | "aviso"
    texto: str
    destino: str  # "stock_disponibilidade" | "stock_equipamento" | "stock_consumiveis" | "orcamento" | "distribuicao"
    dado: object = None


def _d(valor) -> date | None:
    return date.fromisoformat(str(valor)[:10]) if valor else None


def orcamentos_com_totais() -> list[dict]:
    """Todos os orçamentos com o total final calculado pelo motor original."""
    from sqlalchemy.orm import selectinload  # noqa: PLC0415

    from app.db.database import session_scope  # noqa: PLC0415
    from app.db.models import Budget  # noqa: PLC0415
    from app.services.calculations import calcular_orcamento  # noqa: PLC0415

    artistas = {r["budget_id"]: r["n"] for r in bd.consultar(
        "SELECT p.budget_id, COUNT(a.id) AS n FROM dist_planos p "
        "LEFT JOIN dist_artistas a ON a.plano_id = p.id GROUP BY p.budget_id")}
    resultado = []
    with session_scope() as sessao:
        for b in sessao.query(Budget).options(selectinload(Budget.lines)).all():
            try:
                total = Decimal(str(calcular_orcamento(b).total_final))
            except Exception:  # noqa: BLE001 - um orçamento com dados estranhos não pode partir o painel
                total = Decimal(0)
            resultado.append({
                "id": b.id, "numero": b.numero, "estado": str(getattr(b.estado, "value", b.estado)),
                "projeto": b.projeto_nome or "", "cliente": b.cliente_nome_snapshot or "", "client_id": b.client_id,
                "local": b.local or "", "data_inicial": b.data_inicial, "data_final": b.data_final or b.data_inicial,
                "data_criacao": b.data_criacao, "data_validade": b.data_validade, "total": total,
                "n_artistas": artistas.get(b.id, 0),
            })
    return resultado


def proximos_eventos(orcamentos: list[dict], hoje: date, dias: int = 60) -> list[dict]:
    limite = hoje + timedelta(days=dias)
    lista = [o for o in orcamentos
             if o["data_inicial"] and o["estado"] in stock.ESTADOS_ATIVOS
             and (o["data_final"] or o["data_inicial"]) >= hoje and o["data_inicial"] <= limite]
    return sorted(lista, key=lambda o: (o["data_inicial"], o["id"]))


def alertas(orcamentos: list[dict], hoje: date) -> list[Alerta]:
    lista: list[Alerta] = []
    for c in stock.conflitos(desde=hoje):
        eventos = ", ".join(r.projeto or r.numero for r in c.reservas)
        periodo = f"{c.inicio:%d/%m/%Y}" if c.inicio == c.fim else f"{c.inicio:%d/%m} a {c.fim:%d/%m/%Y}"
        lista.append(Alerta("erro", f"Faltam {c.em_falta} × {c.nome} em {periodo} ({eventos})",
                            "stock_disponibilidade", (c.inicio, c.fim)))
    futuros = [o for o in orcamentos if o["estado"] in stock.ESTADOS_ATIVOS and o["data_inicial"]
               and (o["data_final"] or o["data_inicial"]) >= hoje]
    if futuros:
        usados = {r["origem_id"] for r in bd.consultar(
            "SELECT DISTINCT l.origem_id FROM budget_lines l WHERE l.origem_tipo = 'equipment' "
            f"AND l.origem_id IS NOT NULL AND l.budget_id IN ({','.join('?' for _ in futuros)})",
            tuple(o["id"] for o in futuros))}
        sem_stock = [e["nome"] for e in stock.listar_equipamento() if e["id"] in usados and not e["stock_total"]]
        if sem_stock:
            nomes = ", ".join(sem_stock[:3]) + (f" e mais {len(sem_stock) - 3}" if len(sem_stock) > 3 else "")
            lista.append(Alerta("aviso", f"Stock por definir em {len(sem_stock)} equipamento(s) com eventos "
                                         f"marcados: {nomes}", "stock_equipamento"))
    for s in stock.stock_consumiveis(hoje):
        if s.insuficiente:
            lista.append(Alerta("aviso", f"Comprar {_q(-s.apos_previsto)} × {s.nome} para os próximos eventos "
                                         f"(em stock: {_q(s.stock_atual)})", "stock_consumiveis"))
        elif s.abaixo_do_minimo:
            lista.append(Alerta("aviso", f"{s.nome} abaixo do mínimo ({_q(s.stock_atual)} de {_q(s.stock_minimo)})",
                                "stock_consumiveis"))
    for o in futuros:
        dias_ate = (o["data_inicial"] - hoje).days
        if dias_ate <= 14 and o["estado"] != "Aprovado":
            quando = "hoje" if dias_ate <= 0 else f"daqui a {dias_ate} dia(s)"
            lista.append(Alerta("aviso", f"{o['projeto'] or o['numero']} é {quando} e o orçamento ainda está "
                                         f"«{o['estado']}»", "orcamento", o["id"]))
        duracao = ((o["data_final"] or o["data_inicial"]) - o["data_inicial"]).days
        if dias_ate <= 21 and duracao >= 1 and not o["n_artistas"]:
            lista.append(Alerta("aviso", f"{o['projeto'] or o['numero']} tem vários dias e ainda não tem "
                                         "distribuição por artistas", "distribuicao", o["id"]))
    for o in orcamentos:
        if o["estado"] == "Enviado" and o["data_validade"] and o["data_validade"] < hoje:
            lista.append(Alerta("aviso", f"{o['numero']} ({o['projeto']}) foi enviado e a validade terminou em "
                                         f"{o['data_validade']:%d/%m/%Y} sem resposta", "orcamento", o["id"]))
    ordem = {"erro": 0, "aviso": 1}
    lista.sort(key=lambda a: ordem.get(a.tom, 2))
    return lista


def _q(valor: Decimal) -> str:
    from devilfx.distribuicao import formatar_qtd  # noqa: PLC0415

    return formatar_qtd(valor)


def resumo_cliente(client_id: int, orcamentos: list[dict]) -> dict:
    seus = sorted((o for o in orcamentos if o["client_id"] == client_id),
                  key=lambda o: (o["data_inicial"] or o["data_criacao"] or date.min), reverse=True)
    aprovado = sum((o["total"] for o in seus if o["estado"] == "Aprovado"), Decimal(0))
    aberto = sum((o["total"] for o in seus if o["estado"] in ESTADOS_EM_ABERTO), Decimal(0))
    return {"orcamentos": seus, "total_aprovado": aprovado, "total_em_aberto": aberto,
            "n_aprovados": sum(1 for o in seus if o["estado"] == "Aprovado")}
