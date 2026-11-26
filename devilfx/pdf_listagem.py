"""PDF «Listagem por artista»: capa + uma folha por artista (+ resumo por dia)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Callable

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from devilfx import bd, distribuicao as dist
from devilfx.arranque import raiz_recursos

LARGURA, ALTURA = A4
MARGEM = 43
PRETO = HexColor("#0A0A0A")
CINZA = HexColor("#6B6B6B")
CINZA_FUNDO = HexColor("#F0F0F0")
CINZA_LINHA = HexColor("#D9D9D9")
BRANCO = HexColor("#FFFFFF")

FONTE_NEGRA = "Helvetica-Bold"
"""Fonte dos nomes de artista e das faixas de palco. No macOS usa-se a Arial
Black do sistema (mais pesada); se não existir fica a Helvetica-Bold."""


def _registar_fonte_negra() -> str:
    global FONTE_NEGRA  # noqa: PLW0603
    if FONTE_NEGRA != "Helvetica-Bold":
        return FONTE_NEGRA
    from reportlab.pdfbase import pdfmetrics  # noqa: PLC0415
    from reportlab.pdfbase.ttfonts import TTFont  # noqa: PLC0415

    for caminho in ("/System/Library/Fonts/Supplemental/Arial Black.ttf", "/Library/Fonts/Arial Black.ttf",
                    "C:/Windows/Fonts/ariblk.ttf"):
        if Path(caminho).is_file():
            try:
                pdfmetrics.registerFont(TTFont("DFXNegra", caminho))
                FONTE_NEGRA = "DFXNegra"
                break
            except Exception:  # noqa: BLE001 - fonte ilegível: fica a Helvetica-Bold
                continue
    return FONTE_NEGRA


MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
         "outubro", "novembro", "dezembro"]
DIAS_SEMANA = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]


def intervalo_datas(inicio: date | None, fim: date | None) -> str:
    """'1 a 4 de outubro de 2026', '30 de setembro a 2 de outubro de 2026', …"""
    if inicio is None:
        return ""
    fim = fim or inicio
    if inicio == fim:
        return f"{inicio.day} de {MESES[inicio.month - 1]} de {inicio.year}"
    if (inicio.year, inicio.month) == (fim.year, fim.month):
        return f"{inicio.day} a {fim.day} de {MESES[fim.month - 1]} de {fim.year}"
    if inicio.year == fim.year:
        return f"{inicio.day} de {MESES[inicio.month - 1]} a {fim.day} de {MESES[fim.month - 1]} de {fim.year}"
    return (f"{inicio.day} de {MESES[inicio.month - 1]} de {inicio.year} a "
            f"{fim.day} de {MESES[fim.month - 1]} de {fim.year}")


def _espacado(texto: str) -> str:
    return " ".join(texto.upper())


def _partir(texto: str, fonte: str, tamanho: float, largura: float) -> list[str]:
    linhas, atual = [], ""
    for palavra in texto.split():
        tentativa = f"{atual} {palavra}".strip()
        if stringWidth(tentativa, fonte, tamanho) <= largura or not atual:
            atual = tentativa
        else:
            linhas.append(atual)
            atual = palavra
    if atual:
        linhas.append(atual)
    return linhas or [""]


class _Documento:
    def __init__(self, matriz: dist.Matriz, empresa: dict):
        self.m = matriz
        self.empresa = empresa
        self.destaque = HexColor(empresa.get("cor_destaque") or "#E2231A")
        self.evento = matriz.orcamento["projeto_nome"] or matriz.orcamento["numero"]
        self.paginas: list[Callable[[Canvas], None]] = []
        self.logo = self._carregar_logo()
        self.negra = _registar_fonte_negra()
        self.legenda_capa = "Uma folha por artista"

    def _carregar_logo(self):
        candidatos = [self.empresa.get("logo_path") or "",
                      str(raiz_recursos() / "legacy" / "resources" / "logo_devilfx_wordmark.png")]
        for caminho in candidatos:
            if caminho and Path(caminho).is_file():
                try:
                    return ImageReader(caminho)
                except Exception:  # noqa: BLE001 - logótipo ilegível não impede o PDF
                    continue
        return None

    # ---- moldura comum -------------------------------------------------
    def _moldura(self, c: Canvas, numero: int, total: int) -> None:
        e = self.empresa
        topo = ALTURA - 36
        if self.logo is not None:
            lw, lh = self.logo.getSize()
            altura = 30
            c.drawImage(self.logo, MARGEM, topo - altura + 4, width=altura * lw / lh, height=altura,
                        mask="auto", preserveAspectRatio=True)
        else:
            c.setFont("Helvetica-Bold", 16)
            c.setFillColor(PRETO)
            c.drawString(MARGEM, topo - 18, (e.get("nome") or "DevilFX").upper())
        x = LARGURA - MARGEM
        c.setFillColor(PRETO)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawRightString(x, topo, e.get("nome") or "")
        c.setFont("Helvetica", 7)
        c.setFillColor(CINZA)
        y = topo - 10
        morada = ", ".join(p for p in [e.get("morada"), " ".join(
            p for p in [e.get("codigo_postal"), e.get("localidade")] if p)] if p)
        for texto in [f"NIF: {e['nif']}" if e.get("nif") else "", morada]:
            if texto:
                c.drawRightString(x, y, texto)
                y -= 9
        if e.get("email"):
            c.setFillColor(self.destaque)
            c.drawRightString(x, y, e["email"])
        c.setStrokeColor(self.destaque)
        c.setLineWidth(1.2)
        c.line(MARGEM, ALTURA - 82, LARGURA - MARGEM, ALTURA - 82)
        # rodapé
        c.setStrokeColor(CINZA_LINHA)
        c.setLineWidth(0.5)
        c.line(MARGEM, 44, LARGURA - MARGEM, 44)
        c.setFont("Helvetica", 7)
        c.setFillColor(CINZA)
        c.drawString(MARGEM, 32, f"Listagem por artista · {self.evento}")
        c.drawRightString(LARGURA - MARGEM, 32, f"PÁG. {numero} / {total}")

    # ---- capa ----------------------------------------------------------
    def capa(self) -> None:
        orc, plano = self.m.orcamento, self.m.plano
        dias = self.m.dias()
        inicio = dias[0] if dias else dist._d(orc["data_inicial"])
        fim = dias[-1] if dias else dist._d(orc["data_final"])

        def desenhar(c: Canvas) -> None:
            y = ALTURA - 250
            c.setFillColor(self.destaque)
            c.setFont("Helvetica-Bold", 8)
            referencia = plano["referencia"] or orc["numero"]
            c.drawString(MARGEM, y, f"{_espacado('Listagem por artista')}   /   {_espacado('Doc')}   {_espacado(referencia)}")
            y -= 52
            c.setFillColor(PRETO)
            for linha in _partir(self.evento.upper(), self.negra, 42, LARGURA - 2 * MARGEM):
                c.setFont(self.negra, 42)
                c.drawString(MARGEM, y, linha)
                y -= 48
            y -= 2
            c.setFillColor(self.destaque)
            c.setFont("Helvetica-Bold", 15)
            c.drawString(MARGEM, y, intervalo_datas(inicio, fim).upper())
            y -= 34
            c.setFillColor(CINZA)
            c.setFont("Helvetica", 10)
            partes = [self.legenda_capa] + ([plano["subtitulo"]] if plano["subtitulo"] else [])
            c.drawString(MARGEM, y, " · ".join(partes))
            y -= 46
            c.setStrokeColor(PRETO)
            c.setLineWidth(1)
            c.line(MARGEM, y + 22, LARGURA - MARGEM, y + 22)
            colunas = [("Evento", self.evento), ("Datas", intervalo_datas(inicio, fim)),
                       ("Cliente", orc["cliente"] or "—")]
            if orc["local"]:
                colunas.insert(2, ("Local", orc["local"]))
            largura = (LARGURA - 2 * MARGEM) / len(colunas)
            for i, (rotulo, valor) in enumerate(colunas):
                x = MARGEM + i * largura
                c.setFillColor(CINZA)
                c.setFont("Helvetica-Bold", 6.5)
                c.drawString(x, y, _espacado(rotulo))
                c.setFillColor(PRETO)
                yy = y - 15
                for linha in _partir(valor, "Helvetica-Bold", 10, largura - 10)[:3]:
                    c.setFont("Helvetica-Bold", 10)
                    c.drawString(x, yy, linha)
                    yy -= 13

        self.paginas.append(desenhar)

    # ---- folhas de artista --------------------------------------------
    def _cabecalho_dia(self, c: Canvas, dia: date, titulo: str, legenda: str) -> float:
        topo = ALTURA - 104
        lado = 78
        c.setFillColor(PRETO)
        c.rect(MARGEM, topo - lado, lado, lado, stroke=0, fill=1)
        c.setFillColor(BRANCO)
        c.setFont("Helvetica-Bold", 40)
        c.drawCentredString(MARGEM + lado / 2, topo - 48, str(dia.day))
        c.setFillColor(self.destaque)
        c.setFont("Helvetica-Bold", 6.5)
        c.drawCentredString(MARGEM + lado / 2, topo - 66, _espacado(MESES[dia.month - 1]))
        x = MARGEM + lado + 18
        c.setFillColor(CINZA)
        c.setFont("Helvetica-Bold", 6.5)
        c.drawString(x, topo - 22, f"{_espacado('Dia')}   /   {_espacado('Day')}")
        c.setFillColor(PRETO)
        c.setFont("Helvetica-Bold", 17)
        c.drawString(x, topo - 44, titulo)
        c.setFillColor(CINZA)
        c.setFont("Helvetica", 9)
        c.drawString(x, topo - 60, legenda)
        return topo - lado - 28

    # ---- blocos ---------------------------------------------------------
    def _altura_grupo(self, linhas: list[str]) -> float:
        total = 0
        for texto in linhas:
            total += 16 * len(_partir(texto, "Helvetica", 10.5, LARGURA - 2 * MARGEM - 48))
        return 36 + total + 8

    def _grupo(self, c: Canvas, y: float, titulo: str, linhas: list[str]) -> float:
        """Cartão de um efeito: título + máquina e consumíveis associados."""
        altura = self._altura_grupo(linhas)
        largura = LARGURA - 2 * MARGEM
        c.setFillColor(CINZA_FUNDO)
        c.rect(MARGEM, y - altura, largura, altura, stroke=0, fill=1)
        c.setFillColor(self.destaque)
        c.rect(MARGEM, y - altura, 3, altura, stroke=0, fill=1)
        t = c.beginText(MARGEM + 18, y - 22)
        t.setFont("Helvetica-Bold", 10.5)
        t.setCharSpace(2.6)
        t.setFillColor(PRETO)
        t.textOut(titulo.upper())
        t.setCharSpace(0)
        c.drawText(t)
        yy = y - 43
        for texto in linhas:
            partes = _partir(texto, "Helvetica", 10.5, largura - 48)
            c.setFillColor(self.destaque)
            c.setFont("Helvetica-Bold", 10.5)
            c.drawString(MARGEM + 18, yy, "—")
            c.setFillColor(PRETO)
            c.setFont("Helvetica", 10.5)
            for parte in partes:
                c.drawString(MARGEM + 33, yy, parte)
                yy -= 16
        return y - altura - 12

    ALTURA_FAIXA = 30 + 16

    def _faixa_palco(self, c: Canvas, y: float, palco: str, continuacao: bool = False) -> float:
        """Faixa de cor com o nome do palco."""
        largura = LARGURA - 2 * MARGEM
        c.setFillColor(self.destaque)
        c.rect(MARGEM, y - 30, largura, 30, stroke=0, fill=1)
        c.setFillColor(BRANCO)
        c.setFont("Helvetica-Bold", 6.5)
        c.drawString(MARGEM + 16, y - 18, f"{_espacado('Palco')}     /")
        t = c.beginText(MARGEM + 96, y - 20)
        t.setFont(self.negra, 12)
        t.setCharSpace(2.4)
        t.setFillColor(BRANCO)
        t.textOut((palco or "Palco").upper() + ("  (cont.)" if continuacao else ""))
        t.setCharSpace(0)
        c.drawText(t)
        return y - self.ALTURA_FAIXA

    def _altura_artista(self, a: dist.Artista) -> float:
        notas = 14 * len(_partir(a.notas, "Helvetica-Oblique", 9, LARGURA - 2 * MARGEM)[:2]) + 4 if a.notas else 0
        return 12 + 34 + 12 + 12 + notas

    def _cabeca_artista(self, c: Canvas, y: float, a: dist.Artista, continuacao: bool = False) -> float:
        """«ARTISTA / ARTIST», nome em negro carregado e filete por baixo."""
        c.setFillColor(self.destaque)
        c.setFont("Helvetica-Bold", 6.5)
        rotulo = f"{_espacado('Artista')}   /   "
        c.drawString(MARGEM, y - 8, rotulo)
        c.setFillColor(CINZA)
        c.drawString(MARGEM + stringWidth(rotulo, "Helvetica-Bold", 6.5), y - 8, _espacado("Artist"))
        nome = a.nome.upper() + (" (cont.)" if continuacao else "")
        largura_hora = stringWidth(a.hora, "Helvetica-Bold", 11) + 14 if a.hora else 0
        tamanho = 28
        while tamanho > 15 and stringWidth(nome, self.negra, tamanho) > LARGURA - 2 * MARGEM - largura_hora:
            tamanho -= 1
        c.setFillColor(PRETO)
        c.setFont(self.negra, tamanho)
        c.drawString(MARGEM, y - 42, nome)
        if a.hora:
            c.setFillColor(CINZA)
            c.setFont("Helvetica-Bold", 11)
            c.drawRightString(LARGURA - MARGEM, y - 42, a.hora)
        c.setStrokeColor(PRETO)
        c.setLineWidth(1.3)
        c.line(MARGEM, y - 52, LARGURA - MARGEM, y - 52)
        yy = y - 58
        if a.notas and not continuacao:
            c.setFillColor(CINZA)
            c.setFont("Helvetica-Oblique", 9)
            yy -= 8
            for linha in _partir(a.notas, "Helvetica-Oblique", 9, LARGURA - 2 * MARGEM)[:2]:
                c.drawString(MARGEM, yy, linha)
                yy -= 14
            yy += 4
        return y - self._altura_artista(a)

    def _sem_equipamento(self, c: Canvas, y: float) -> float:
        c.setFillColor(CINZA)
        c.setFont("Helvetica", 10.5)
        c.drawCentredString(LARGURA / 2, y - 22, "— Sem equipamento —")
        return y - 46

    # ---- folhas por dia / palco / artista -------------------------------
    def dia(self, dia: date, folhas: list[dict], folha_por_artista: bool) -> None:
        """Programa de um dia: faixa por palco, artistas e os seus cartões.

        ``folha_por_artista``: cada artista começa numa página nova; caso
        contrário seguem-se na mesma página enquanto couberem.
        """
        legenda = f"{DIAS_SEMANA[dia.weekday()].capitalize()}, {dia.day} de {MESES[dia.month - 1]} de {dia.year}"
        disponivel = (ALTURA - 104 - 78 - 28) - 62
        palcos: list[str] = []
        for f in folhas:
            if f["artista"].palco not in palcos:
                palcos.append(f["artista"].palco)
        mostrar_faixa = any(palcos)

        paginas: list[list[tuple[Callable[[Canvas, float], float], float]]] = [[]]
        restante = [disponivel]

        def nova_pagina() -> None:
            paginas.append([])
            restante[0] = disponivel

        def por(desenhar: Callable[[Canvas, float], float], altura: float) -> None:
            paginas[-1].append((desenhar, altura))
            restante[0] -= altura

        for palco in palcos:
            do_palco = [f for f in folhas if f["artista"].palco == palco]
            faixa_feita = False
            for f in do_palco:
                a: dist.Artista = f["artista"]
                grupos: list[tuple[str, list[str]]] = f["grupos"]
                primeiro = (self._altura_grupo(grupos[0][1]) + 12) if grupos else 46
                precisa = self._altura_artista(a) + primeiro + (0 if faixa_feita or not mostrar_faixa else self.ALTURA_FAIXA)
                if paginas[-1] and (folha_por_artista or precisa > restante[0]):
                    nova_pagina()
                if mostrar_faixa and (not faixa_feita or not paginas[-1]):
                    por(lambda c, y, p=palco, cont=faixa_feita: self._faixa_palco(c, y, p, cont), self.ALTURA_FAIXA)
                    faixa_feita = True
                por(lambda c, y, a=a: self._cabeca_artista(c, y, a), self._altura_artista(a))
                if not grupos:
                    por(self._sem_equipamento, 46)
                for titulo, linhas in grupos:
                    altura = self._altura_grupo(linhas) + 12
                    if altura > restante[0] and paginas[-1]:
                        nova_pagina()
                        if mostrar_faixa:
                            por(lambda c, y, p=palco: self._faixa_palco(c, y, p, True), self.ALTURA_FAIXA)
                        por(lambda c, y, a=a: self._cabeca_artista(c, y, a, True), self._altura_artista(a))
                    por(lambda c, y, t=titulo, ls=linhas: self._grupo(c, y, t, ls), altura)
                por(lambda c, y: y - 10, 10)  # respiro entre artistas

        for blocos in paginas:
            def desenhar(c: Canvas, blocos=blocos) -> None:
                y = self._cabecalho_dia(c, dia, "Programa do dia", legenda)
                for bloco, _altura in blocos:
                    y = bloco(c, y)

            self.paginas.append(desenhar)

    # ---- resumo por dia -----------------------------------------------
    def resumo(self) -> None:
        for r in dist.resumo_por_dia(self.m):
            dia: date = r["dia"]
            nomes = ", ".join(a.nome + (f" ({a.palco})" if a.palco else "") for a in r["artistas"]) or "—"
            equip = [f"{dist.formatar_qtd(q)} x {l.descricao}" for l, q in r["itens"] if l.tipo == dist.TIPO_EQUIPAMENTO]
            cons = [f"{dist.formatar_qtd(q)} x {l.descricao}" for l, q in r["itens"] if l.tipo == dist.TIPO_CONSUMIVEL]

            def desenhar(c: Canvas, dia=dia, nomes=nomes, equip=equip, cons=cons) -> None:
                legenda = f"{DIAS_SEMANA[dia.weekday()].capitalize()}, {dia.day} de {MESES[dia.month - 1]} de {dia.year}"
                y = self._cabecalho_dia(c, dia, "Material do dia", legenda)
                c.setFillColor(self.destaque)
                c.setFont("Helvetica-Bold", 6.5)
                c.drawString(MARGEM, y, _espacado("Artistas"))
                y -= 16
                c.setFillColor(PRETO)
                for linha in _partir(nomes, "Helvetica-Bold", 11, LARGURA - 2 * MARGEM)[:3]:
                    c.setFont("Helvetica-Bold", 11)
                    c.drawString(MARGEM, y, linha)
                    y -= 15
                y -= 14
                if not equip and not cons:
                    c.setFillColor(CINZA)
                    c.setFont("Helvetica", 11)
                    c.drawCentredString(LARGURA / 2, y - 30, "— Sem equipamento —")
                    return
                if equip:
                    y = self._grupo(c, y, "Equipamento a levar", equip)
                if cons:
                    self._grupo(c, y, "Consumíveis (total do dia)", cons)

            self.paginas.append(desenhar)

    def gravar(self, destino: Path) -> Path:
        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        c = Canvas(str(destino), pagesize=A4)
        c.setTitle(f"Listagem por artista — {self.evento}")
        c.setAuthor(self.empresa.get("nome") or "DevilFX")
        total = len(self.paginas)
        for numero, desenhar in enumerate(self.paginas, start=1):
            self._moldura(c, numero, total)
            desenhar(c)
            c.showPage()
        c.save()
        return destino


def dados_empresa() -> dict:
    return bd.um("SELECT * FROM company_settings ORDER BY id LIMIT 1") or {}


def nome_ficheiro(matriz: dist.Matriz) -> str:
    evento = matriz.orcamento["projeto_nome"] or matriz.orcamento["numero"]
    limpo = "".join(ch if ch.isalnum() else "_" for ch in evento).strip("_")
    while "__" in limpo:
        limpo = limpo.replace("__", "_")
    return f"Listagem_{limpo}_PorArtista.pdf"


def gerar_listagem(budget_id: int, destino: Path, incluir_capa: bool = True, incluir_resumo: bool = True,
                   folha_por_artista: bool = True) -> Path:
    """Gera o PDF da distribuição do orçamento. Levanta ``ValueError`` se não houver artistas."""
    matriz = dist.carregar_matriz(budget_id)
    if not matriz.artistas:
        raise ValueError("Ainda não há artistas nesta distribuição.")
    doc = _Documento(matriz, dados_empresa())
    doc.legenda_capa = ("Uma folha por artista" if folha_por_artista
                        else "Programa por dia e por palco" if matriz.tem_palcos() else "Programa por dia")
    if incluir_capa:
        doc.capa()
    folhas = dist.estrutura_por_artista(matriz)
    for dia in matriz.dias():
        doc.dia(dia, [f for f in folhas if f["artista"].data == dia], folha_por_artista)
    if incluir_resumo:
        doc.resumo()
    return doc.gravar(destino)
