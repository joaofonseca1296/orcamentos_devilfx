"""Distribuição do material de um orçamento por dias e por artistas.

Modelo simples, em grelha: cada linha é um equipamento, consumível ou linha
livre; cada coluna é um artista (num dia); cada célula é a quantidade que esse
artista usa. As máquinas podem ser reutilizadas por vários artistas no mesmo
dia, por isso o que conta para o stock é o máximo por dia, não a soma.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from devilfx import bd, stock

TIPO_EQUIPAMENTO = "equipment"
TIPO_CONSUMIVEL = "consumable"
TIPO_LIVRE = "livre"

ROTULOS_TIPO = {
    TIPO_EQUIPAMENTO: "Equipamentos",
    TIPO_CONSUMIVEL: "Consumíveis",
    TIPO_LIVRE: "Notas e linhas livres",
}

SEM_GRUPO = "Geral"


@dataclass
class Artista:
    id: int
    data: date
    nome: str
    hora: str
    notas: str
    ordem: int
    palco: str = ""


@dataclass
class Linha:
    id: int
    tipo: str
    origem_id: int | None
    descricao: str
    grupo: str  # grupo escrito à mão nesta grelha ("" = usar o do catálogo)
    ordem: int
    orcamentado: Decimal | None = None
    grupo_efetivo: str = ""  # o que aparece no cartão: grupo próprio, da máquina associada ou do catálogo
    maquina_id: int | None = None  # consumível: equipamento a que está associado no catálogo


@dataclass
class Aviso:
    nivel: str  # "erro" | "aviso"
    mensagem: str


@dataclass
class Matriz:
    plano: dict
    orcamento: dict
    artistas: list[Artista]
    linhas: list[Linha]
    valores: dict[tuple[int, int], str]
    avisos_celula: dict[tuple[int, int], Aviso] = field(default_factory=dict)
    avisos_linha: dict[int, Aviso] = field(default_factory=dict)

    def dias(self) -> list[date]:
        vistos: list[date] = []
        for a in self.artistas:
            if a.data not in vistos:
                vistos.append(a.data)
        return vistos

    def artistas_do_dia(self, dia: date) -> list[Artista]:
        return [a for a in self.artistas if a.data == dia]

    def palcos_do_dia(self, dia: date) -> list[str]:
        vistos: list[str] = []
        for a in self.artistas_do_dia(dia):
            if a.palco not in vistos:
                vistos.append(a.palco)
        return vistos

    def artistas_do_palco(self, dia: date, palco: str) -> list[Artista]:
        return [a for a in self.artistas if a.data == dia and a.palco == palco]

    def tem_palcos(self) -> bool:
        return any(a.palco for a in self.artistas)

    def maximo_no_palco(self, linha: Linha, dia: date, palco: str) -> Decimal:
        return max(
            (numero(self.valor(linha.id, a.id)) or Decimal(0) for a in self.artistas_do_palco(dia, palco)),
            default=Decimal(0),
        )

    def consumiveis_da_maquina(self, linha: Linha) -> list[Linha]:
        if linha.tipo != TIPO_EQUIPAMENTO or linha.origem_id is None:
            return []
        return [l for l in self.linhas if l.tipo == TIPO_CONSUMIVEL and l.maquina_id == linha.origem_id]

    def valor(self, linha_id: int, artista_id: int) -> str:
        return self.valores.get((linha_id, artista_id), "")

    def total_linha(self, linha: Linha) -> Decimal:
        """Equipamento: necessidade do pior dia. Restantes: soma de todos os artistas."""
        if linha.tipo == TIPO_EQUIPAMENTO:
            return max((self.maximo_no_dia(linha, d) for d in self.dias()), default=Decimal(0))
        return sum((numero(self.valor(linha.id, a.id)) or Decimal(0) for a in self.artistas), Decimal(0))

    def maximo_no_dia(self, linha: Linha, dia: date) -> Decimal:
        """Máquinas necessárias nesse dia: dentro de um palco reutilizam-se entre
        artistas (máximo); palcos diferentes funcionam em simultâneo (soma)."""
        return sum((self.maximo_no_palco(linha, dia, p) for p in self.palcos_do_dia(dia)), Decimal(0))


def numero(texto: str) -> Decimal | None:
    """Converte o texto de uma célula em número; ``None`` se não for numérico."""
    limpo = (texto or "").strip().replace(",", ".")
    if not limpo:
        return None
    try:
        valor = Decimal(limpo)
    except InvalidOperation:
        return None
    return valor if valor.is_finite() else None


def formatar_qtd(valor: Decimal) -> str:
    if valor == valor.to_integral_value():
        return str(int(valor))
    return f"{valor.normalize():f}".replace(".", ",")


def _d(valor) -> date | None:
    return date.fromisoformat(str(valor)[:10]) if valor else None


# --------------------------------------------------------------------------
# Planos
# --------------------------------------------------------------------------


def listar_orcamentos() -> list[dict]:
    """Orçamentos disponíveis para distribuir, com contagem de artistas já definidos."""
    return bd.consultar(
        "SELECT b.id, b.numero, b.projeto_nome, b.estado, b.local, b.data_inicial, b.data_final, "
        "       b.cliente_nome_snapshot AS cliente, p.id AS plano_id, "
        "       (SELECT COUNT(*) FROM dist_artistas a WHERE a.plano_id = p.id) AS n_artistas "
        "FROM budgets b LEFT JOIN dist_planos p ON p.budget_id = b.id "
        "ORDER BY COALESCE(b.data_inicial, b.data_criacao) DESC, b.id DESC"
    )


def obter_plano(budget_id: int) -> dict:
    """Devolve o plano do orçamento, criando-o (vazio) se ainda não existir."""
    plano = bd.um("SELECT * FROM dist_planos WHERE budget_id = ?", (budget_id,))
    if plano is None:
        if bd.um("SELECT id FROM budgets WHERE id = ?", (budget_id,)) is None:
            raise ValueError("Orçamento não encontrado.")
        bd.executar(
            "INSERT INTO dist_planos (budget_id, criado_em, atualizado_em) VALUES (?, ?, ?)",
            (budget_id, bd.agora(), bd.agora()),
        )
        plano = bd.um("SELECT * FROM dist_planos WHERE budget_id = ?", (budget_id,))
    sincronizar_linhas(plano["id"])
    return plano


def atualizar_plano(plano_id: int, referencia: str, subtitulo: str, notas: str = "") -> None:
    bd.executar(
        "UPDATE dist_planos SET referencia = ?, subtitulo = ?, notas = ?, atualizado_em = ? WHERE id = ?",
        (referencia.strip(), subtitulo.strip(), notas.strip(), bd.agora(), plano_id),
    )


def _tocar(con, plano_id: int) -> None:
    con.execute("UPDATE dist_planos SET atualizado_em = ? WHERE id = ?", (bd.agora(), plano_id))


def _grupo_por_omissao(tipo: str, origem_id: int | None) -> str:
    """Nada é gravado por omissão: o grupo vem do catálogo ao ler (ver ``_resolver_grupos``),
    para que mudar o nome do efeito ou a máquina associada se reflita em todas as grelhas."""
    return ""


def _linhas_orcamento(budget_id: int) -> list[dict]:
    """Equipamentos e consumíveis do orçamento, agregados por artigo."""
    return bd.consultar(
        "SELECT origem_tipo AS tipo, origem_id, MIN(descricao) AS descricao, SUM(quantidade) AS quantidade, "
        "       MIN(ordem) AS ordem, MIN(id) AS primeiro "
        "FROM budget_lines WHERE budget_id = ? AND origem_tipo IN ('equipment', 'consumable') "
        "GROUP BY origem_tipo, COALESCE(origem_id, -id) ORDER BY ordem, primeiro",
        (budget_id,),
    )


def sincronizar_linhas(plano_id: int) -> int:
    """Acrescenta à grelha os artigos do orçamento que ainda lá não estão.

    Nunca remove linhas: se um artigo sair do orçamento, a linha fica (sem
    quantidade orçamentada) para não se perder a distribuição já feita.
    """
    plano = bd.um("SELECT budget_id FROM dist_planos WHERE id = ?", (plano_id,))
    if plano is None:
        return 0
    existentes = bd.consultar("SELECT tipo, origem_id, descricao FROM dist_linhas WHERE plano_id = ?", (plano_id,))
    chaves = {(l["tipo"], l["origem_id"]) for l in existentes if l["origem_id"] is not None}
    descricoes = {(l["tipo"], l["descricao"]) for l in existentes if l["origem_id"] is None}
    ordem = (bd.um("SELECT COALESCE(MAX(ordem), -1) AS m FROM dist_linhas WHERE plano_id = ?", (plano_id,))["m"]) + 1
    novas = 0
    for l in _linhas_orcamento(plano["budget_id"]):
        if l["origem_id"] is not None and (l["tipo"], l["origem_id"]) in chaves:
            continue
        if l["origem_id"] is None and (l["tipo"], l["descricao"]) in descricoes:
            continue
        bd.executar(
            "INSERT INTO dist_linhas (plano_id, tipo, origem_id, descricao, grupo, ordem) VALUES (?, ?, ?, ?, ?, ?)",
            (plano_id, l["tipo"], l["origem_id"], l["descricao"], _grupo_por_omissao(l["tipo"], l["origem_id"]), ordem),
        )
        ordem += 1
        novas += 1
    return novas


# --------------------------------------------------------------------------
# Artistas (colunas)
# --------------------------------------------------------------------------


def _reordenar_artistas(con, plano_id: int) -> None:
    """Ordena por dia, depois por palco e por ordem.

    A ordem dos palcos é a ordem em que foram usados pela primeira vez no
    evento e fica guardada no plano, para não mudar quando se move um artista.
    """
    linhas = con.execute(
        "SELECT id, data, palco, ordem FROM dist_artistas WHERE plano_id = ? ORDER BY id", (plano_id,)).fetchall()
    reg = con.execute("SELECT palcos_json FROM dist_planos WHERE id = ?", (plano_id,)).fetchone()
    try:
        palcos = [p for p in json.loads(reg["palcos_json"] or "[]") if isinstance(p, str)] if reg else []
    except ValueError:
        palcos = []
    for r in linhas:
        if r["palco"] and r["palco"] not in palcos:
            palcos.append(r["palco"])
    con.execute("UPDATE dist_planos SET palcos_json = ? WHERE id = ?",
                (json.dumps(palcos, ensure_ascii=False), plano_id))
    posicao = {p: i for i, p in enumerate(palcos)}
    ordenados = sorted(linhas, key=lambda r: (r["data"], posicao.get(r["palco"], -1), r["ordem"], r["id"]))
    for i, r in enumerate(ordenados):
        con.execute("UPDATE dist_artistas SET ordem = ? WHERE id = ?", (i, r["id"]))


def palcos_conhecidos(plano_id: int | None = None) -> list[str]:
    """Sugestões para o campo «Palco»: os dois habituais e os já usados noutros eventos."""
    habituais = ["Palco Principal", "Palco Secundário"]
    usados = sorted({r["palco"] for r in bd.consultar("SELECT DISTINCT palco FROM dist_artistas WHERE palco <> ''")}
                    - set(habituais), key=str.casefold)
    return habituais + usados


def adicionar_artista(plano_id: int, dia: date, nome: str, hora: str = "", notas: str = "",
                      palco: str = "") -> int:
    nome = nome.strip()
    if not nome:
        raise ValueError("Indique o nome do artista.")
    with bd.ligacao() as con:
        cur = con.execute(
            "INSERT INTO dist_artistas (plano_id, data, nome, hora, notas, palco, ordem) "
            "VALUES (?, ?, ?, ?, ?, ?, 99999)",
            (plano_id, dia.isoformat(), nome, hora.strip(), notas.strip(), palco.strip()),
        )
        novo = int(cur.lastrowid)
        _reordenar_artistas(con, plano_id)
        _tocar(con, plano_id)
    return novo


def atualizar_artista(artista_id: int, dia: date, nome: str, hora: str = "", notas: str = "",
                      palco: str | None = None) -> None:
    nome = nome.strip()
    if not nome:
        raise ValueError("Indique o nome do artista.")
    with bd.ligacao() as con:
        reg = con.execute("SELECT plano_id, data, palco FROM dist_artistas WHERE id = ?", (artista_id,)).fetchone()
        if reg is None:
            return
        palco = reg["palco"] if palco is None else palco.strip()
        mudou = reg["data"] != dia.isoformat() or reg["palco"] != palco
        con.execute(
            "UPDATE dist_artistas SET data = ?, nome = ?, hora = ?, notas = ?, palco = ?"
            + (", ordem = 99999" if mudou else "") + " WHERE id = ?",
            (dia.isoformat(), nome, hora.strip(), notas.strip(), palco, artista_id),
        )
        _reordenar_artistas(con, reg["plano_id"])
        _tocar(con, reg["plano_id"])


def remover_artista(artista_id: int) -> None:
    with bd.ligacao() as con:
        reg = con.execute("SELECT plano_id FROM dist_artistas WHERE id = ?", (artista_id,)).fetchone()
        if reg is None:
            return
        con.execute("DELETE FROM dist_artistas WHERE id = ?", (artista_id,))
        _reordenar_artistas(con, reg["plano_id"])
        _tocar(con, reg["plano_id"])


def duplicar_artista(artista_id: int, nome: str, dia: date | None = None) -> int:
    """Cria um artista novo com as mesmas quantidades (opcionalmente noutro dia)."""
    origem = bd.um("SELECT * FROM dist_artistas WHERE id = ?", (artista_id,))
    if origem is None:
        raise ValueError("Artista não encontrado.")
    novo = adicionar_artista(origem["plano_id"], dia or _d(origem["data"]), nome, origem["hora"], origem["notas"],
                             origem["palco"])
    with bd.ligacao() as con:
        con.execute(
            "INSERT INTO dist_valores (linha_id, artista_id, valor) "
            "SELECT linha_id, ?, valor FROM dist_valores WHERE artista_id = ?",
            (novo, artista_id),
        )
    return novo


def mover_artista(artista_id: int, delta: int) -> bool:
    """Troca a ordem com o vizinho do mesmo dia e palco. Devolve ``False`` se não houver vizinho."""
    with bd.ligacao() as con:
        reg = con.execute("SELECT plano_id, data, palco FROM dist_artistas WHERE id = ?", (artista_id,)).fetchone()
        if reg is None:
            return False
        ids = [r["id"] for r in con.execute(
            "SELECT id FROM dist_artistas WHERE plano_id = ? AND data = ? AND palco = ? ORDER BY ordem, id",
            (reg["plano_id"], reg["data"], reg["palco"]))]
        i = ids.index(artista_id)
        j = i + delta
        if j < 0 or j >= len(ids):
            return False
        ids[i], ids[j] = ids[j], ids[i]
        base = min(r["ordem"] for r in con.execute(
            "SELECT ordem FROM dist_artistas WHERE plano_id = ? AND data = ? AND palco = ?",
            (reg["plano_id"], reg["data"], reg["palco"])))
        for pos, outro in enumerate(ids):
            con.execute("UPDATE dist_artistas SET ordem = ? WHERE id = ?", (base + pos, outro))
        _reordenar_artistas(con, reg["plano_id"])
        _tocar(con, reg["plano_id"])
    return True


# --------------------------------------------------------------------------
# Linhas e valores
# --------------------------------------------------------------------------


def adicionar_linha(plano_id: int, tipo: str, descricao: str, grupo: str = "", origem_id: int | None = None) -> int:
    descricao = descricao.strip()
    if not descricao:
        raise ValueError("Indique a descrição da linha.")
    if tipo not in ROTULOS_TIPO:
        raise ValueError(f"Tipo de linha desconhecido: {tipo}")
    if origem_id is not None:
        repetida = bd.um("SELECT id FROM dist_linhas WHERE plano_id = ? AND tipo = ? AND origem_id = ?",
                         (plano_id, tipo, origem_id))
        if repetida:
            return repetida["id"]
    ordem = bd.um("SELECT COALESCE(MAX(ordem), -1) + 1 AS m FROM dist_linhas WHERE plano_id = ?", (plano_id,))["m"]
    if not grupo.strip():
        grupo = _grupo_por_omissao(tipo, origem_id)
    return bd.executar(
        "INSERT INTO dist_linhas (plano_id, tipo, origem_id, descricao, grupo, ordem) VALUES (?, ?, ?, ?, ?, ?)",
        (plano_id, tipo, origem_id, descricao, grupo.strip(), ordem),
    )


def atualizar_linha(linha_id: int, descricao: str | None = None, grupo: str | None = None) -> None:
    with bd.ligacao() as con:
        if descricao is not None and descricao.strip():
            con.execute("UPDATE dist_linhas SET descricao = ? WHERE id = ?", (descricao.strip(), linha_id))
        if grupo is not None:
            con.execute("UPDATE dist_linhas SET grupo = ? WHERE id = ?", (grupo.strip(), linha_id))


def mover_linha(linha_id: int, delta: int) -> bool:
    """Sobe/desce a linha dentro do seu tipo. A ordem das linhas define a ordem
    dos grupos na folha do artista."""
    with bd.ligacao() as con:
        reg = con.execute("SELECT plano_id, tipo FROM dist_linhas WHERE id = ?", (linha_id,)).fetchone()
        if reg is None:
            return False
        ids = [r["id"] for r in con.execute(
            "SELECT id FROM dist_linhas WHERE plano_id = ? AND tipo = ? ORDER BY ordem, id",
            (reg["plano_id"], reg["tipo"]))]
        i = ids.index(linha_id)
        j = i + delta
        if j < 0 or j >= len(ids):
            return False
        ids[i], ids[j] = ids[j], ids[i]
        todos = [r["id"] for r in con.execute(
            "SELECT id FROM dist_linhas WHERE plano_id = ? AND tipo <> ? ORDER BY ordem, id",
            (reg["plano_id"], reg["tipo"]))]
        for pos, outro in enumerate(ids + todos):
            con.execute("UPDATE dist_linhas SET ordem = ? WHERE id = ?", (pos, outro))
        _tocar(con, reg["plano_id"])
    return True


def remover_linha(linha_id: int) -> None:
    bd.executar("DELETE FROM dist_linhas WHERE id = ?", (linha_id,))


def definir_valor(linha_id: int, artista_id: int, valor: str) -> None:
    valor = (valor or "").strip()
    n = numero(valor)
    if n is not None and n < 0:
        raise ValueError("A quantidade não pode ser negativa.")
    with bd.ligacao() as con:
        if not valor or (n is not None and n == 0):
            con.execute("DELETE FROM dist_valores WHERE linha_id = ? AND artista_id = ?", (linha_id, artista_id))
        else:
            con.execute(
                "INSERT INTO dist_valores (linha_id, artista_id, valor) VALUES (?, ?, ?) "
                "ON CONFLICT(linha_id, artista_id) DO UPDATE SET valor = excluded.valor",
                (linha_id, artista_id, formatar_qtd(n) if n is not None else valor),
            )


def grupos_conhecidos(plano_id: int | None = None) -> list[str]:
    """Grupos de efeito já usados (para sugerir ao escrever)."""
    nomes = {r["g"] for r in bd.consultar(
        "SELECT grupo AS g FROM dist_linhas WHERE grupo <> '' UNION "
        "SELECT grupo_efeito FROM consumables WHERE grupo_efeito <> '' UNION "
        "SELECT grupo_efeito FROM equipment WHERE grupo_efeito <> '' UNION "
        "SELECT categoria FROM equipment WHERE categoria <> ''")}
    return sorted(nomes, key=str.casefold)


# --------------------------------------------------------------------------
# Leitura da grelha, validação e estrutura para impressão
# --------------------------------------------------------------------------


def carregar_matriz(budget_id: int) -> Matriz:
    plano = obter_plano(budget_id)
    orcamento = bd.um(
        "SELECT id, numero, estado, projeto_nome, local, data_inicial, data_final, "
        "cliente_nome_snapshot AS cliente FROM budgets WHERE id = ?", (budget_id,))
    artistas = [
        Artista(r["id"], _d(r["data"]), r["nome"], r["hora"] or "", r["notas"] or "", r["ordem"], r["palco"] or "")
        for r in bd.consultar("SELECT * FROM dist_artistas WHERE plano_id = ? ORDER BY ordem, data, id", (plano["id"],))
    ]
    orcamentado = {
        (l["tipo"], l["origem_id"] if l["origem_id"] is not None else l["descricao"]): Decimal(str(l["quantidade"] or 0))
        for l in _linhas_orcamento(budget_id)
    }
    prioridade = {TIPO_EQUIPAMENTO: 0, TIPO_CONSUMIVEL: 1, TIPO_LIVRE: 2}
    linhas = [
        Linha(r["id"], r["tipo"], r["origem_id"], r["descricao"], r["grupo"] or "", r["ordem"],
              orcamentado.get((r["tipo"], r["origem_id"] if r["origem_id"] is not None else r["descricao"])))
        for r in bd.consultar("SELECT * FROM dist_linhas WHERE plano_id = ? ORDER BY ordem, id", (plano["id"],))
    ]
    linhas.sort(key=lambda l: (prioridade.get(l.tipo, 9), l.ordem, l.id))
    _resolver_grupos(linhas)
    valores = {
        (r["linha_id"], r["artista_id"]): r["valor"]
        for r in bd.consultar(
            "SELECT v.* FROM dist_valores v JOIN dist_linhas l ON l.id = v.linha_id WHERE l.plano_id = ?",
            (plano["id"],))
    }
    matriz = Matriz(plano, orcamento, artistas, linhas, valores)
    _validar(matriz)
    return matriz


def _resolver_grupos(linhas: list[Linha]) -> None:
    """Calcula o grupo que aparece no cartão de cada linha.

    Máquina: grupo escrito na grelha → «nome do efeito» do catálogo → categoria.
    Consumível: grupo escrito na grelha → grupo da máquina a que está associado.
    """
    equip = {e["id"]: e for e in bd.consultar("SELECT id, grupo_efeito, categoria FROM equipment")}
    cons = {c["id"]: c for c in bd.consultar("SELECT id, equipment_id, grupo_efeito FROM consumables")}

    def do_catalogo(equipment_id: int | None) -> str:
        e = equip.get(equipment_id)
        return ((e["grupo_efeito"] or e["categoria"] or "") if e else "").strip()

    grupo_da_maquina: dict[int, str] = {}
    for l in linhas:
        if l.tipo == TIPO_EQUIPAMENTO:
            l.grupo_efetivo = l.grupo.strip() or do_catalogo(l.origem_id)
            if l.origem_id is not None:
                grupo_da_maquina.setdefault(l.origem_id, l.grupo_efetivo)
    for l in linhas:
        if l.tipo == TIPO_CONSUMIVEL:
            c = cons.get(l.origem_id)
            l.maquina_id = c["equipment_id"] if c else None
            herdado = ""
            if l.maquina_id is not None:
                herdado = grupo_da_maquina.get(l.maquina_id) or do_catalogo(l.maquina_id)
            l.grupo_efetivo = l.grupo.strip() or herdado or ((c["grupo_efeito"] or "") if c else "").strip()
        elif l.tipo == TIPO_LIVRE:
            l.grupo_efetivo = l.grupo.strip()


def _validar(m: Matriz) -> None:
    budget_id = m.orcamento["id"]
    livre_cache: dict[date, dict[int, int | None]] = {}
    stock_cons = {s.consumable_id: s for s in stock.stock_consumiveis()}
    for linha in m.linhas:
        if linha.tipo == TIPO_EQUIPAMENTO:
            for dia in m.dias():
                pico = m.maximo_no_dia(linha, dia)
                if pico <= 0:
                    continue
                if linha.origem_id is not None:
                    if dia not in livre_cache:
                        livre_cache[dia] = stock.livre_no_dia(dia, excluir_budget_id=budget_id)
                    livre = livre_cache[dia].get(linha.origem_id)
                    if livre is not None and pico > livre:
                        for palco in m.palcos_do_dia(dia):
                            topo = m.maximo_no_palco(linha, dia, palco)
                            for a in m.artistas_do_palco(dia, palco):
                                if topo > 0 and (numero(m.valor(linha.id, a.id)) or 0) == topo:
                                    m.avisos_celula[(linha.id, a.id)] = Aviso(
                                        "erro",
                                        f"São precisas {formatar_qtd(pico)} neste dia e só há {max(livre, 0)} "
                                        f"livre(s) em {dia:%d/%m/%Y} (stock menos manutenção e outros eventos).")
                if linha.orcamentado is not None and pico > linha.orcamentado:
                    for palco in m.palcos_do_dia(dia):
                        topo = m.maximo_no_palco(linha, dia, palco)
                        for a in m.artistas_do_palco(dia, palco):
                            chave = (linha.id, a.id)
                            if (chave not in m.avisos_celula and topo > 0
                                    and (numero(m.valor(linha.id, a.id)) or 0) == topo):
                                m.avisos_celula[chave] = Aviso(
                                    "aviso", f"São precisas {formatar_qtd(pico)} neste dia; o orçamento tem "
                                             f"{formatar_qtd(linha.orcamentado)}.")
        elif linha.tipo == TIPO_CONSUMIVEL:
            total = m.total_linha(linha)
            if total <= 0:
                continue
            if linha.orcamentado is not None and total > linha.orcamentado:
                m.avisos_linha[linha.id] = Aviso(
                    "aviso",
                    f"Distribuído {formatar_qtd(total)}, orçamentado {formatar_qtd(linha.orcamentado)}.")
            s = stock_cons.get(linha.origem_id) if linha.origem_id is not None else None
            if s is not None and total > s.stock_atual and linha.id not in m.avisos_linha:
                m.avisos_linha[linha.id] = Aviso(
                    "aviso", f"Em stock: {formatar_qtd(s.stock_atual)} — é preciso comprar "
                             f"{formatar_qtd(total - s.stock_atual)}.")


def texto_linha(linha: Linha, valor: str) -> str | None:
    """Texto da linha tal como aparece na folha do artista (``None`` = não aparece)."""
    valor = (valor or "").strip()
    if not valor:
        return None
    n = numero(valor)
    if linha.tipo == TIPO_LIVRE:
        return f"{formatar_qtd(n)} {linha.descricao}" if n is not None else linha.descricao
    if n is None:
        return f"{linha.descricao} ({valor})"
    return f"{formatar_qtd(n)} x {linha.descricao}"


def _ordem_no_cartao(m: Matriz) -> list[Linha]:
    """Cada máquina seguida dos consumíveis que lhe estão associados; depois o resto."""
    ordenadas: list[Linha] = []
    usadas: set[int] = set()
    for linha in m.linhas:
        if linha.tipo != TIPO_EQUIPAMENTO:
            continue
        ordenadas.append(linha)
        for c in m.consumiveis_da_maquina(linha):
            if c.id not in usadas and c.grupo_efetivo == linha.grupo_efetivo:
                ordenadas.append(c)
                usadas.add(c.id)
    ordenadas += [l for l in m.linhas if l.tipo != TIPO_EQUIPAMENTO and l.id not in usadas]
    return ordenadas


def estrutura_por_artista(m: Matriz) -> list[dict]:
    """[{artista, grupos: [(nome do grupo, [linhas de texto])]}] pela ordem da grelha."""
    ordem = _ordem_no_cartao(m)
    resultado = []
    for a in m.artistas:
        grupos: dict[str, list[str]] = {}
        for linha in ordem:
            texto = texto_linha(linha, m.valor(linha.id, a.id))
            if texto is None:
                continue
            grupos.setdefault(linha.grupo_efetivo or SEM_GRUPO, []).append(texto)
        resultado.append({"artista": a, "grupos": list(grupos.items())})
    return resultado


def resumo_por_dia(m: Matriz) -> list[dict]:
    """Material a levar por dia: máximo das máquinas e soma dos consumíveis."""
    resultado = []
    for dia in m.dias():
        itens = []
        for linha in m.linhas:
            if linha.tipo == TIPO_EQUIPAMENTO:
                q = m.maximo_no_dia(linha, dia)
            elif linha.tipo == TIPO_CONSUMIVEL:
                q = sum((numero(m.valor(linha.id, a.id)) or Decimal(0) for a in m.artistas_do_dia(dia)), Decimal(0))
            else:
                continue
            if q > 0:
                itens.append((linha, q))
        resultado.append({"dia": dia, "artistas": m.artistas_do_dia(dia), "itens": itens})
    return resultado
