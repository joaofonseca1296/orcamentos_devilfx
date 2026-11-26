"""Controlo de stock: disponibilidade de equipamento por datas, estado do
equipamento (manutenção/avaria) e existências de consumíveis."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable

from devilfx import bd

ESTADOS_ATIVOS = ("Rascunho", "Enviado", "Aprovado")
"""Orçamentos que ocupam equipamento. Recusados e cancelados não contam."""

ESTADO_CONFIRMADO = "Aprovado"

ESTADOS_INDISPONIVEL = {"manutencao": "Em manutenção", "avariado": "Avariado", "outro": "Indisponível"}

TIPOS_MOVIMENTO = {"entrada": "Entrada", "saida": "Saída", "acerto": "Acerto de inventário"}


def _d(valor) -> date | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor)[:10])


def _dias(inicio: date, fim: date) -> Iterable[date]:
    atual = inicio
    while atual <= fim:
        yield atual
        atual += timedelta(days=1)


# --------------------------------------------------------------------------
# Equipamento
# --------------------------------------------------------------------------


@dataclass
class Reserva:
    budget_id: int
    numero: str
    projeto: str
    estado: str
    inicio: date
    fim: date
    quantidade: int

    @property
    def confirmada(self) -> bool:
        return self.estado == ESTADO_CONFIRMADO


@dataclass
class Disponibilidade:
    equipment_id: int
    nome: str
    categoria: str
    stock_total: int
    indisponivel: int
    reservado_confirmado: int
    reservado_previsto: int
    reservas: list[Reserva] = field(default_factory=list)

    @property
    def reservado(self) -> int:
        return self.reservado_confirmado + self.reservado_previsto

    @property
    def utilizavel(self) -> int:
        return max(self.stock_total - self.indisponivel, 0)

    @property
    def livre(self) -> int:
        return self.utilizavel - self.reservado

    @property
    def sem_stock_definido(self) -> bool:
        return self.stock_total <= 0

    @property
    def em_conflito(self) -> bool:
        return not self.sem_stock_definido and self.livre < 0


@dataclass
class Conflito:
    equipment_id: int
    nome: str
    inicio: date
    fim: date
    necessario: int
    utilizavel: int
    reservas: list[Reserva]

    @property
    def em_falta(self) -> int:
        return self.necessario - self.utilizavel


def listar_equipamento(incluir_inativos: bool = False) -> list[dict]:
    filtro = "" if incluir_inativos else "WHERE ativo = 1"
    return bd.consultar(
        f"SELECT id, referencia, nome, categoria, stock_total, grupo_efeito, ativo FROM equipment {filtro} "
        "ORDER BY categoria COLLATE NOCASE, nome COLLATE NOCASE"
    )


def definir_stock_total(equipment_id: int, quantidade: int) -> None:
    if quantidade < 0:
        raise ValueError("O stock não pode ser negativo.")
    bd.executar("UPDATE equipment SET stock_total = ? WHERE id = ?", (int(quantidade), equipment_id))


def definir_grupo_efeito(equipment_id: int, nome: str) -> None:
    """Título do cartão deste equipamento na folha do artista (ex.: FIRE MACHINE)."""
    bd.executar("UPDATE equipment SET grupo_efeito = ? WHERE id = ?", (nome.strip(), equipment_id))


def associar_consumivel(consumable_id: int, equipment_id: int | None) -> None:
    """Liga o consumível a uma máquina: na distribuição aparece no cartão dessa máquina."""
    if equipment_id is not None and bd.um("SELECT id FROM equipment WHERE id = ?", (equipment_id,)) is None:
        raise ValueError("Equipamento não encontrado.")
    bd.executar("UPDATE consumables SET equipment_id = ? WHERE id = ?", (equipment_id, consumable_id))


def listar_indisponibilidades(apenas_abertas: bool = True) -> list[dict]:
    filtro = "WHERE i.resolvido = 0" if apenas_abertas else ""
    return bd.consultar(
        "SELECT i.*, e.nome AS equipamento FROM stock_indisponivel i "
        f"JOIN equipment e ON e.id = i.equipment_id {filtro} ORDER BY i.resolvido, i.data_inicio DESC, i.id DESC"
    )


def registar_indisponibilidade(
    equipment_id: int,
    quantidade: int,
    estado: str,
    motivo: str,
    data_inicio: date,
    data_fim: date | None = None,
) -> int:
    if quantidade <= 0:
        raise ValueError("Indique quantas unidades ficam indisponíveis.")
    if estado not in ESTADOS_INDISPONIVEL:
        raise ValueError(f"Estado desconhecido: {estado}")
    if data_fim is not None and data_fim < data_inicio:
        raise ValueError("A data de fim não pode ser anterior à data de início.")
    return bd.executar(
        "INSERT INTO stock_indisponivel (equipment_id, quantidade, estado, motivo, data_inicio, data_fim, resolvido, criado_em) "
        "VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
        (equipment_id, int(quantidade), estado, motivo.strip(), data_inicio.isoformat(),
         data_fim.isoformat() if data_fim else None, bd.agora()),
    )


def resolver_indisponibilidade(indisponibilidade_id: int, em: date | None = None) -> None:
    """Marca como resolvida: as unidades voltam a contar a partir de ``em``."""
    em = em or date.today()
    reg = bd.um("SELECT data_inicio FROM stock_indisponivel WHERE id = ?", (indisponibilidade_id,))
    if reg is None:
        return
    fim = max(em - timedelta(days=1), _d(reg["data_inicio"]))
    bd.executar(
        "UPDATE stock_indisponivel SET resolvido = 1, data_fim = ? WHERE id = ?",
        (fim.isoformat(), indisponibilidade_id),
    )


def eliminar_indisponibilidade(indisponibilidade_id: int) -> None:
    bd.executar("DELETE FROM stock_indisponivel WHERE id = ?", (indisponibilidade_id,))


def _indisponivel_por_dia(inicio: date, fim: date) -> dict[int, dict[date, int]]:
    """{equipment_id: {dia: unidades indisponíveis}} no intervalo."""
    registos = bd.consultar(
        "SELECT equipment_id, quantidade, data_inicio, data_fim, resolvido FROM stock_indisponivel "
        "WHERE data_inicio <= ? AND (data_fim IS NULL OR data_fim >= ?)",
        (fim.isoformat(), inicio.isoformat()),
    )
    resultado: dict[int, dict[date, int]] = {}
    for r in registos:
        d0 = max(_d(r["data_inicio"]), inicio)
        d1 = min(_d(r["data_fim"]) or fim, fim)
        if r["resolvido"] and r["data_fim"] is None:
            continue
        mapa = resultado.setdefault(r["equipment_id"], {})
        for dia in _dias(d0, d1):
            mapa[dia] = mapa.get(dia, 0) + int(r["quantidade"])
    return resultado


def _reservas(inicio: date, fim: date, excluir_budget_id: int | None = None) -> dict[int, list[Reserva]]:
    """Reservas de equipamento (linhas de orçamentos ativos) que tocam o intervalo."""
    marcas = ",".join("?" for _ in ESTADOS_ATIVOS)
    linhas = bd.consultar(
        "SELECT b.id AS budget_id, b.numero, b.projeto_nome, b.estado, b.data_inicial, b.data_final, "
        "       l.origem_id AS equipment_id, SUM(l.quantidade) AS quantidade "
        "FROM budgets b JOIN budget_lines l ON l.budget_id = b.id "
        f"WHERE l.origem_tipo = 'equipment' AND l.origem_id IS NOT NULL AND b.estado IN ({marcas}) "
        "  AND b.data_inicial IS NOT NULL "
        "  AND b.data_inicial <= ? AND COALESCE(b.data_final, b.data_inicial) >= ? "
        "GROUP BY b.id, l.origem_id",
        (*ESTADOS_ATIVOS, fim.isoformat(), inicio.isoformat()),
    )
    resultado: dict[int, list[Reserva]] = {}
    for r in linhas:
        if excluir_budget_id is not None and r["budget_id"] == excluir_budget_id:
            continue
        d0 = _d(r["data_inicial"])
        d1 = _d(r["data_final"]) or d0
        if d1 < d0:
            d1 = d0
        resultado.setdefault(r["equipment_id"], []).append(
            Reserva(r["budget_id"], r["numero"], r["projeto_nome"] or "", r["estado"], d0, d1,
                    int(Decimal(str(r["quantidade"] or 0))))
        )
    return resultado


def disponibilidade(inicio: date, fim: date, excluir_budget_id: int | None = None) -> list[Disponibilidade]:
    """Disponibilidade de cada equipamento no intervalo (pior dia do intervalo)."""
    if fim < inicio:
        inicio, fim = fim, inicio
    indisponivel = _indisponivel_por_dia(inicio, fim)
    reservas = _reservas(inicio, fim, excluir_budget_id)
    resultado = []
    for eq in listar_equipamento():
        lista = reservas.get(eq["id"], [])
        pior_conf = pior_prev = pior_indisp = 0
        pior_folga = None
        for dia in _dias(inicio, fim):
            conf = sum(r.quantidade for r in lista if r.inicio <= dia <= r.fim and r.confirmada)
            prev = sum(r.quantidade for r in lista if r.inicio <= dia <= r.fim and not r.confirmada)
            ind = indisponivel.get(eq["id"], {}).get(dia, 0)
            folga = int(eq["stock_total"] or 0) - ind - conf - prev
            if pior_folga is None or folga < pior_folga:
                pior_folga, pior_conf, pior_prev, pior_indisp = folga, conf, prev, ind
        resultado.append(
            Disponibilidade(eq["id"], eq["nome"], eq["categoria"] or "", int(eq["stock_total"] or 0),
                            pior_indisp, pior_conf, pior_prev, sorted(lista, key=lambda r: r.inicio))
        )
    return resultado


def livre_no_dia(dia: date, excluir_budget_id: int | None = None) -> dict[int, int | None]:
    """{equipment_id: unidades livres nesse dia} — ``None`` se o stock não está definido."""
    return {
        d.equipment_id: (None if d.sem_stock_definido else d.livre)
        for d in disponibilidade(dia, dia, excluir_budget_id)
    }


def conflitos(desde: date | None = None, ate: date | None = None) -> list[Conflito]:
    """Períodos em que os orçamentos ativos pedem mais equipamento do que existe."""
    desde = desde or date.today()
    limite = bd.um("SELECT MAX(COALESCE(data_final, data_inicial)) AS m FROM budgets")
    ultimo = _d(limite["m"]) if limite and limite["m"] else desde
    ate = ate or max(ultimo, desde)
    if ate < desde:
        return []
    indisponivel = _indisponivel_por_dia(desde, ate)
    reservas = _reservas(desde, ate)
    nomes = {e["id"]: e for e in listar_equipamento(incluir_inativos=True)}
    resultado: list[Conflito] = []
    for eq_id, lista in reservas.items():
        eq = nomes.get(eq_id)
        if eq is None or int(eq["stock_total"] or 0) <= 0:
            continue
        aberto: Conflito | None = None
        for dia in _dias(desde, ate):
            ativas = [r for r in lista if r.inicio <= dia <= r.fim]
            necessario = sum(r.quantidade for r in ativas)
            utilizavel = max(int(eq["stock_total"]) - indisponivel.get(eq_id, {}).get(dia, 0), 0)
            if necessario > utilizavel:
                chave = sorted(r.budget_id for r in ativas)
                if (aberto and aberto.fim == dia - timedelta(days=1) and aberto.necessario == necessario
                        and aberto.utilizavel == utilizavel
                        and sorted(r.budget_id for r in aberto.reservas) == chave):
                    aberto.fim = dia
                else:
                    aberto = Conflito(eq_id, eq["nome"], dia, dia, necessario, utilizavel, ativas)
                    resultado.append(aberto)
            else:
                aberto = None
    resultado.sort(key=lambda c: (c.inicio, c.nome))
    return resultado


# --------------------------------------------------------------------------
# Consumíveis
# --------------------------------------------------------------------------


@dataclass
class StockConsumivel:
    consumable_id: int
    nome: str
    referencia: str
    unidade: str
    stock_atual: Decimal
    stock_minimo: Decimal
    previsto: Decimal
    equipment_id: int | None = None
    maquina: str = ""

    @property
    def apos_previsto(self) -> Decimal:
        return self.stock_atual - self.previsto

    @property
    def abaixo_do_minimo(self) -> bool:
        return self.stock_minimo > 0 and self.stock_atual < self.stock_minimo

    @property
    def insuficiente(self) -> bool:
        return self.previsto > 0 and self.apos_previsto < 0

    @property
    def em_alerta(self) -> bool:
        return self.abaixo_do_minimo or self.insuficiente


def _dec(valor) -> Decimal:
    return Decimal(str(valor if valor is not None else 0))


def stock_consumiveis(hoje: date | None = None) -> list[StockConsumivel]:
    """Existências atuais e necessidades previstas (orçamentos ativos por realizar
    que ainda não tiveram saída de stock)."""
    hoje = hoje or date.today()
    marcas = ",".join("?" for _ in ESTADOS_ATIVOS)
    previsto = {
        r["consumable_id"]: _dec(r["q"])
        for r in bd.consultar(
            "SELECT l.origem_id AS consumable_id, SUM(l.quantidade) AS q "
            "FROM budgets b JOIN budget_lines l ON l.budget_id = b.id "
            f"WHERE l.origem_tipo = 'consumable' AND l.origem_id IS NOT NULL AND b.estado IN ({marcas}) "
            "  AND COALESCE(b.data_final, b.data_inicial) >= ? "
            "  AND NOT EXISTS (SELECT 1 FROM stock_movimentos m WHERE m.budget_id = b.id AND m.tipo = 'saida') "
            "GROUP BY l.origem_id",
            (*ESTADOS_ATIVOS, hoje.isoformat()),
        )
    }
    linhas = bd.consultar(
        "SELECT c.id, c.nome, c.referencia, c.unidade, c.stock_minimo, c.equipment_id, e.nome AS maquina, "
        "       COALESCE((SELECT SUM(m.quantidade) FROM stock_movimentos m WHERE m.consumable_id = c.id), 0) AS atual "
        "FROM consumables c LEFT JOIN equipment e ON e.id = c.equipment_id "
        "WHERE c.ativo = 1 ORDER BY c.nome COLLATE NOCASE"
    )
    return [
        StockConsumivel(r["id"], r["nome"], r["referencia"] or "", r["unidade"] or "", _dec(r["atual"]),
                        _dec(r["stock_minimo"]), previsto.get(r["id"], Decimal(0)), r["equipment_id"],
                        r["maquina"] or "")
        for r in linhas
    ]


def stock_atual(consumable_id: int) -> Decimal:
    r = bd.um("SELECT COALESCE(SUM(quantidade), 0) AS q FROM stock_movimentos WHERE consumable_id = ?",
              (consumable_id,))
    return _dec(r["q"]) if r else Decimal(0)


def definir_stock_minimo(consumable_id: int, minimo: Decimal) -> None:
    if minimo < 0:
        raise ValueError("O stock mínimo não pode ser negativo.")
    bd.executar("UPDATE consumables SET stock_minimo = ? WHERE id = ?", (float(minimo), consumable_id))


def registar_movimento(
    consumable_id: int,
    tipo: str,
    quantidade: Decimal,
    nota: str = "",
    em: date | None = None,
    budget_id: int | None = None,
) -> int:
    """Regista um movimento. Em ``entrada``/``saida`` a quantidade é positiva;
    em ``acerto`` é a contagem real e grava-se a diferença para o stock atual."""
    if tipo not in TIPOS_MOVIMENTO:
        raise ValueError(f"Tipo de movimento desconhecido: {tipo}")
    quantidade = _dec(quantidade)
    if tipo == "acerto":
        if quantidade < 0:
            raise ValueError("A contagem não pode ser negativa.")
        delta = quantidade - stock_atual(consumable_id)
    else:
        if quantidade <= 0:
            raise ValueError("A quantidade tem de ser maior que zero.")
        delta = quantidade if tipo == "entrada" else -quantidade
    return bd.executar(
        "INSERT INTO stock_movimentos (consumable_id, data, tipo, quantidade, budget_id, nota, criado_em) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (consumable_id, (em or date.today()).isoformat(), tipo, float(delta), budget_id, nota.strip(), bd.agora()),
    )


def listar_movimentos(consumable_id: int | None = None, limite: int = 200) -> list[dict]:
    filtro, params = "", []
    if consumable_id is not None:
        filtro, params = "WHERE m.consumable_id = ?", [consumable_id]
    return bd.consultar(
        "SELECT m.*, c.nome AS consumivel, b.numero AS orcamento, b.projeto_nome AS projeto "
        "FROM stock_movimentos m JOIN consumables c ON c.id = m.consumable_id "
        f"LEFT JOIN budgets b ON b.id = m.budget_id {filtro} ORDER BY m.data DESC, m.id DESC LIMIT ?",
        (*params, limite),
    )


def eliminar_movimento(movimento_id: int) -> None:
    bd.executar("DELETE FROM stock_movimentos WHERE id = ?", (movimento_id,))


def orcamento_tem_saida(budget_id: int) -> bool:
    return bd.um("SELECT 1 AS x FROM stock_movimentos WHERE budget_id = ? AND tipo = 'saida' LIMIT 1",
                 (budget_id,)) is not None


def dar_saida_orcamento(budget_id: int, em: date | None = None) -> int:
    """Dá saída de stock de todos os consumíveis do orçamento. Devolve nº de movimentos."""
    if orcamento_tem_saida(budget_id):
        raise ValueError("Este orçamento já teve saída de stock.")
    orc = bd.um("SELECT numero, projeto_nome FROM budgets WHERE id = ?", (budget_id,))
    if orc is None:
        raise ValueError("Orçamento não encontrado.")
    linhas = bd.consultar(
        "SELECT origem_id, SUM(quantidade) AS q FROM budget_lines "
        "WHERE budget_id = ? AND origem_tipo = 'consumable' AND origem_id IS NOT NULL GROUP BY origem_id",
        (budget_id,),
    )
    existentes = {r["id"] for r in bd.consultar("SELECT id FROM consumables")}
    nota = f"{orc['numero']} · {orc['projeto_nome'] or ''}".strip(" ·")
    total = 0
    with bd.ligacao() as con:
        for r in linhas:
            if r["origem_id"] not in existentes or _dec(r["q"]) <= 0:
                continue
            con.execute(
                "INSERT INTO stock_movimentos (consumable_id, data, tipo, quantidade, budget_id, nota, criado_em) "
                "VALUES (?, ?, 'saida', ?, ?, ?, ?)",
                (r["origem_id"], (em or date.today()).isoformat(), -float(_dec(r["q"])), budget_id, nota, bd.agora()),
            )
            total += 1
    return total


def anular_saida_orcamento(budget_id: int) -> int:
    with bd.ligacao() as con:
        cur = con.execute("DELETE FROM stock_movimentos WHERE budget_id = ? AND tipo = 'saida'", (budget_id,))
        return cur.rowcount


def orcamentos_para_saida(hoje: date | None = None) -> list[dict]:
    """Orçamentos ativos com consumíveis, com indicação de já terem saída registada."""
    marcas = ",".join("?" for _ in ESTADOS_ATIVOS)
    return bd.consultar(
        "SELECT b.id, b.numero, b.projeto_nome, b.estado, b.data_inicial, b.data_final, "
        "  EXISTS (SELECT 1 FROM stock_movimentos m WHERE m.budget_id = b.id AND m.tipo = 'saida') AS com_saida "
        f"FROM budgets b WHERE b.estado IN ({marcas}) "
        "  AND EXISTS (SELECT 1 FROM budget_lines l WHERE l.budget_id = b.id AND l.origem_tipo = 'consumable') "
        "ORDER BY COALESCE(b.data_inicial, b.data_criacao) DESC",
        ESTADOS_ATIVOS,
    )
