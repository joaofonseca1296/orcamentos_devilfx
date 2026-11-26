"""Estilos e pequenos componentes partilhados pelos ecrãs novos."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

VERMELHO = "#E2231A"
VERDE = "#1E8E3E"
LARANJA = "#C77700"
CINZA = "#6B6B6B"

FUNDO_ERRO = QColor("#FBD5D2")
FUNDO_AVISO = QColor("#FFE9BF")
FUNDO_OK = QColor("#DDF3E2")
FUNDO_SECCAO = QColor("#0A0A0A")
FUNDO_DIA = QColor("#2B2B2B")
FUNDO_FIXO = QColor("#F5F5F5")

QSS_EXTRA = """
/* ---- DevilFx 1.3 ---- */
QLabel#sidebarSeccao {
    color: #7A7A7A; background: transparent; font-size: 10px; font-weight: 700;
    letter-spacing: 1.5px; padding: 16px 18px 4px 18px;
}
QFrame#cartao {
    background: #FFFFFF; border: 1px solid #E2E2E2; border-radius: 6px;
}
QFrame#cartaoKpi {
    background: #F5F5F5; border: none; border-radius: 6px;
}
QFrame#cartaoKpi[alerta="true"] { background: #FCE7E5; }
QLabel#kpiTitulo { color: #6B6B6B; font-size: 10px; font-weight: 700; letter-spacing: 1px; }
QLabel#kpiValor { color: #0A0A0A; font-size: 24px; font-weight: 700; }
QLabel#kpiNota { color: #6B6B6B; font-size: 11px; }
QLabel#textoSecundario { color: #6B6B6B; font-size: 12px; }
QLabel#tituloCartao { color: #0A0A0A; font-size: 14px; font-weight: 700; }
QLabel#fichaNome { color: #0A0A0A; font-size: 20px; font-weight: 700; }
QLabel#etiqueta {
    border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 700;
    background: #F0F0F0; color: #2B2B2B;
}
QLabel#etiqueta[tom="ok"] { background: #DDF3E2; color: #14602A; }
QLabel#etiqueta[tom="aviso"] { background: #FFE9BF; color: #7A4A00; }
QLabel#etiqueta[tom="erro"] { background: #FBD5D2; color: #8C1C13; }
QLabel#barraAviso {
    background: #FFF4DC; color: #7A4A00; border: 1px solid #F0D090; border-radius: 4px;
    padding: 7px 10px; font-size: 12px;
}
QLabel#barraAviso[tom="erro"] { background: #FCE7E5; color: #8C1C13; border-color: #F0B4AE; }
QLabel#barraAviso[tom="ok"] { background: #E9F6EC; color: #14602A; border-color: #B9DFC2; }
QLabel#linhaAlerta {
    border-bottom: 1px solid #EDEDED; background: transparent;
    padding: 9px 6px; font-size: 12px; color: #1A1A1A;
}
QLabel#linhaAlerta:hover { background: #FAFAFA; }
QLabel#linhaAlerta[tom="erro"] { color: #B3261E; font-weight: 700; }
QTableWidget#grelha { gridline-color: #D9D9D9; }
"""


def aplicar_qss_extra(app) -> None:
    atual = app.styleSheet()
    if "/* ---- DevilFx 1.3 ---- */" not in atual:
        app.setStyleSheet(atual + QSS_EXTRA)


def etiqueta(texto: str, tom: str = "") -> QLabel:
    lbl = QLabel(texto)
    lbl.setObjectName("etiqueta")
    if tom:
        lbl.setProperty("tom", tom)
    lbl.setAlignment(Qt.AlignCenter)
    return lbl


def tom_estado(estado: str) -> str:
    return {"Aprovado": "ok", "Enviado": "aviso", "Recusado": "erro", "Cancelado": "erro"}.get(estado, "")


def texto_secundario(texto: str) -> QLabel:
    lbl = QLabel(texto)
    lbl.setObjectName("textoSecundario")
    lbl.setWordWrap(True)
    return lbl


def barra_aviso(texto: str = "", tom: str = "aviso") -> QLabel:
    lbl = QLabel(texto)
    lbl.setObjectName("barraAviso")
    lbl.setProperty("tom", tom)
    lbl.setWordWrap(True)
    return lbl


def definir_tom(widget: QWidget, tom: str) -> None:
    widget.setProperty("tom", tom)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class Cartao(QFrame):
    """Caixa branca com título opcional."""

    def __init__(self, titulo: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("cartao")
        self.corpo = QVBoxLayout(self)
        self.corpo.setContentsMargins(16, 14, 16, 14)
        self.corpo.setSpacing(8)
        self.cabecalho = QHBoxLayout()
        if titulo:
            lbl = QLabel(titulo)
            lbl.setObjectName("tituloCartao")
            self.cabecalho.addWidget(lbl)
        self.cabecalho.addStretch(1)
        self.corpo.addLayout(self.cabecalho)


class Kpi(QFrame):
    """Indicador grande com legenda."""

    def __init__(self, titulo: str, parent=None):
        super().__init__(parent)
        self.setObjectName("cartaoKpi")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        t = QLabel(titulo.upper())
        t.setObjectName("kpiTitulo")
        self.valor = QLabel("—")
        self.valor.setObjectName("kpiValor")
        self.nota = QLabel("")
        self.nota.setObjectName("kpiNota")
        lay.addWidget(t)
        lay.addWidget(self.valor)
        lay.addWidget(self.nota)

    def definir(self, valor: str, nota: str = "", alerta: bool = False) -> None:
        self.valor.setText(valor)
        self.nota.setText(nota)
        self.setProperty("alerta", "true" if alerta else "false")
        self.style().unpolish(self)
        self.style().polish(self)


def tabela(colunas: list[str], esticar: int | None = 0) -> QTableWidget:
    """Tabela só de leitura, seleção por linha, com o estilo da aplicação."""
    t = QTableWidget(0, len(colunas))
    t.setHorizontalHeaderLabels(colunas)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    cab = t.horizontalHeader()
    cab.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    cab.setSectionResizeMode(QHeaderView.ResizeToContents)
    if esticar is not None:
        cab.setSectionResizeMode(esticar, QHeaderView.Stretch)
    return t


def celula(texto: str, dado=None, direita: bool = False, fundo: QColor | None = None,
           dica: str = "", negrito: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(texto)
    if dado is not None:
        item.setData(Qt.UserRole, dado)
    if direita:
        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if fundo is not None:
        item.setBackground(QBrush(fundo))
    if dica:
        item.setToolTip(dica)
    if negrito:
        f = item.font()
        f.setBold(True)
        item.setFont(f)
    return item


def dado_selecionado(t: QTableWidget):
    linha = t.currentRow()
    if linha < 0 or t.item(linha, 0) is None:
        return None
    return t.item(linha, 0).data(Qt.UserRole)


def campo_data(valor: date | None = None) -> QDateEdit:
    campo = QDateEdit()
    campo.setCalendarPopup(True)
    campo.setDisplayFormat("dd/MM/yyyy")
    valor = valor or date.today()
    campo.setDate(QDate(valor.year, valor.month, valor.day))
    return campo


def ler_data(campo: QDateEdit) -> date:
    d = campo.date()
    return date(d.year(), d.month(), d.day())


def data_curta(valor) -> str:
    if not valor:
        return "—"
    d = valor if isinstance(valor, date) else date.fromisoformat(str(valor)[:10])
    return d.strftime("%d/%m/%Y")


def periodo(inicio, fim) -> str:
    if not inicio:
        return "Sem data"
    if not fim or str(fim)[:10] == str(inicio)[:10]:
        return data_curta(inicio)
    return f"{data_curta(inicio)} – {data_curta(fim)}"
