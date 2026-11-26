"""Painel inicial: o que está para acontecer e o que precisa de atenção."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from app.ui.widgets.common import hr, page_title, primary_button, secondary_button
from app.utils.formatting import format_currency

from devilfx import resumo
from devilfx.ui import estilo
from devilfx.ui.estilo import Cartao, Kpi, celula, tabela

ESTADOS = ["Rascunho", "Enviado", "Aprovado", "Recusado", "Cancelado"]


class _LinhaAlerta(QLabel):
    """Linha clicável (com quebra de linha) da lista «A precisar de atenção»."""

    clicado = Signal()

    def __init__(self, texto: str, urgente: bool, parent=None):
        super().__init__(("●  " if urgente else "○  ") + texto, parent)
        self.setObjectName("linhaAlerta")
        self.setProperty("tom", "erro" if urgente else "aviso")
        self.setWordWrap(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Clique para abrir")

    def mouseReleaseEvent(self, evento) -> None:
        if evento.button() == Qt.LeftButton:
            self.clicado.emit()
        super().mouseReleaseEvent(evento)


def _limpar(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()


class PainelView(QWidget):
    novo_orcamento = Signal()
    novo_cliente = Signal()
    abrir_orcamento = Signal(int)
    ir_para = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 20, 24, 16)
        raiz.setSpacing(12)
        topo = QHBoxLayout()
        topo.addWidget(page_title("Início"))
        self.data_hoje = estilo.texto_secundario("")
        topo.addWidget(self.data_hoje)
        topo.addStretch(1)
        b_cliente = secondary_button("+ Novo cliente")
        b_orc = primary_button("+ Novo orçamento")
        topo.addWidget(b_cliente)
        topo.addWidget(b_orc)
        raiz.addLayout(topo)
        raiz.addWidget(hr())

        linha_kpi = QHBoxLayout()
        linha_kpi.setSpacing(12)
        self.kpi_aberto = Kpi("Orçamentos em aberto")
        self.kpi_aprovado = Kpi("Aprovado este ano")
        self.kpi_eventos = Kpi("Eventos nos próximos 30 dias")
        self.kpi_alertas = Kpi("A precisar de atenção")
        for k in (self.kpi_aberto, self.kpi_aprovado, self.kpi_eventos, self.kpi_alertas):
            linha_kpi.addWidget(k, 1)
        raiz.addLayout(linha_kpi)

        meio = QHBoxLayout()
        meio.setSpacing(12)
        self.cartao_eventos = Cartao("Próximos eventos")
        self.cartao_eventos.cabecalho.addWidget(estilo.texto_secundario("Duplo clique para abrir o orçamento"))
        self.tab_eventos = tabela(["Datas", "Evento", "Cliente", "Local", "Estado", "Valor", "Distribuição"], esticar=1)
        self.cartao_eventos.corpo.addWidget(self.tab_eventos, 1)
        self.sem_eventos = estilo.texto_secundario("Não há eventos marcados nos próximos 60 dias.")
        self.cartao_eventos.corpo.addWidget(self.sem_eventos)
        meio.addWidget(self.cartao_eventos, 3)

        self.cartao_alertas = Cartao("A precisar de atenção")
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._lista_alertas = QWidget()
        self._lay_alertas = QVBoxLayout(self._lista_alertas)
        self._lay_alertas.setContentsMargins(0, 0, 0, 0)
        self._lay_alertas.setSpacing(0)
        area.setWidget(self._lista_alertas)
        self.cartao_alertas.corpo.addWidget(area, 1)
        meio.addWidget(self.cartao_alertas, 2)
        raiz.addLayout(meio, 1)

        self.cartao_estados = Cartao("Orçamentos por estado")
        self.linha_estados = QHBoxLayout()
        self.linha_estados.setSpacing(18)
        self.cartao_estados.corpo.addLayout(self.linha_estados)
        raiz.addWidget(self.cartao_estados)

        b_orc.clicked.connect(self.novo_orcamento.emit)
        b_cliente.clicked.connect(self.novo_cliente.emit)
        self.tab_eventos.cellDoubleClicked.connect(self._abrir_evento)
        self.atualizar()

    def _abrir_evento(self, linha: int, _coluna: int) -> None:
        item = self.tab_eventos.item(linha, 0)
        if item is not None:
            self.abrir_orcamento.emit(int(item.data(Qt.UserRole)))

    def atualizar(self) -> None:
        hoje = date.today()
        dias = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
        self.data_hoje.setText(f"{dias[hoje.weekday()].capitalize()}, {hoje:%d/%m/%Y}")
        orcamentos = resumo.orcamentos_com_totais()

        abertos = [o for o in orcamentos if o["estado"] in resumo.ESTADOS_EM_ABERTO]
        self.kpi_aberto.definir(str(len(abertos)),
                                format_currency(sum((o["total"] for o in abertos), Decimal(0))) + " com IVA")
        aprovados = [o for o in orcamentos if o["estado"] == "Aprovado"
                     and (o["data_inicial"] or o["data_criacao"] or hoje).year == hoje.year]
        self.kpi_aprovado.definir(format_currency(sum((o["total"] for o in aprovados), Decimal(0))),
                                  f"{len(aprovados)} orçamento(s)")
        proximos = resumo.proximos_eventos(orcamentos, hoje, 60)
        em_30 = [o for o in proximos if (o["data_inicial"] - hoje).days <= 30]
        seguinte = em_30[0] if em_30 else None
        self.kpi_eventos.definir(
            str(len(em_30)),
            f"Seguinte: {seguinte['projeto'] or seguinte['numero']} ({seguinte['data_inicial']:%d/%m})" if seguinte else "")
        lista = resumo.alertas(orcamentos, hoje)
        self.kpi_alertas.definir(str(len(lista)), "Tudo em ordem" if not lista else
                                 f"{sum(1 for a in lista if a.tom == 'erro')} urgente(s)",
                                 alerta=any(a.tom == "erro" for a in lista))

        t = self.tab_eventos
        t.setRowCount(0)
        for o in proximos:
            linha = t.rowCount()
            t.insertRow(linha)
            fundo = {"Aprovado": estilo.FUNDO_OK, "Enviado": estilo.FUNDO_AVISO}.get(o["estado"])
            t.setItem(linha, 0, celula(estilo.periodo(o["data_inicial"], o["data_final"]), o["id"]))
            t.setItem(linha, 1, celula(o["projeto"] or "(sem nome)", negrito=True, dica=o["numero"]))
            t.setItem(linha, 2, celula(o["cliente"]))
            t.setItem(linha, 3, celula(o["local"]))
            t.setItem(linha, 4, celula(o["estado"], fundo=fundo))
            t.setItem(linha, 5, celula(format_currency(o["total"]), direita=True))
            t.setItem(linha, 6, celula(f"{o['n_artistas']} artista(s)" if o["n_artistas"] else "—"))
        t.setVisible(bool(proximos))
        self.sem_eventos.setVisible(not proximos)

        _limpar(self._lay_alertas)
        if not lista:
            self._lay_alertas.addWidget(estilo.texto_secundario(
                "Nada a assinalar: não há conflitos de equipamento, faltas de consumíveis nem orçamentos atrasados."))
        for a in lista[:40]:
            b = _LinhaAlerta(a.texto, a.tom == "erro")
            b.clicado.connect(lambda alerta=a: self.ir_para.emit(alerta.destino, alerta.dado))
            self._lay_alertas.addWidget(b)
        self._lay_alertas.addStretch(1)

        _limpar(self.linha_estados)
        for estado in ESTADOS:
            do_estado = [o for o in orcamentos if o["estado"] == estado]
            caixa = QWidget()
            lay = QVBoxLayout(caixa)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(2)
            cab = QHBoxLayout()
            cab.addWidget(estilo.etiqueta(estado, estilo.tom_estado(estado)))
            cab.addStretch(1)
            lay.addLayout(cab)
            n = QLabel(str(len(do_estado)))
            n.setObjectName("kpiValor")
            lay.addWidget(n)
            lay.addWidget(estilo.texto_secundario(format_currency(sum((o["total"] for o in do_estado), Decimal(0)))))
            self.linha_estados.addWidget(caixa, 1)
