"""Janela principal 1.3: a janela original com a navegação e os ecrãs novos."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton, QWidget

from app.ui.main_window import MainWindow

from devilfx.ui import estilo
from devilfx.ui.clientes_view import ClientesCrmView
from devilfx.ui.distribuicao_view import DistribuicaoView
from devilfx.ui.painel import PainelView
from devilfx.ui.stock_view import StockView

# (chave, rótulo) — None abre uma secção com esse título
NAVEGACAO = [
    ("inicio", "Início"),
    (None, "VENDAS"),
    ("orcamentos", "Orçamentos"),
    ("clientes_crm", "Clientes"),
    (None, "OPERAÇÃO"),
    ("distribuicao", "Distribuição"),
    ("stock", "Stock"),
    ("cronogramas", "Cronogramas"),
    (None, "BASE"),
    ("catalogo", "Catálogo"),
    ("configuracoes", "Configurações"),
]


class JanelaPrincipal(MainWindow):
    def __init__(self):
        self._novas: dict[str, QWidget] = {}
        super().__init__()
        self.painel = PainelView()
        self.clientes_crm = ClientesCrmView()
        self.distribuicao = DistribuicaoView()
        self.stock_view = StockView()
        self._novas = {
            "inicio": self.painel,
            "clientes_crm": self.clientes_crm,
            "distribuicao": self.distribuicao,
            "stock": self.stock_view,
        }
        for vista in self._novas.values():
            self.stack.addWidget(vista)
        self._refazer_barra_lateral()
        self._ligar()
        estilo.aplicar_qss_extra(QApplication.instance())
        self._nav_select("inicio")

    # ------------------------------------------------------------------
    def _refazer_barra_lateral(self) -> None:
        barra = self.findChild(QWidget, "sidebar")
        lay = barra.layout()
        antigos = dict(self._nav_buttons)
        for botao in antigos.values():
            lay.removeWidget(botao)
        # os dois ecrãs substituídos ficam escondidos (continuam a existir)
        for chave in ("dashboard", "clientes"):
            if chave in antigos:
                antigos[chave].hide()
        modelo = next(iter(antigos.values()))
        posicao = 1  # a seguir ao logótipo
        for chave, rotulo in NAVEGACAO:
            if chave is None:
                titulo = QLabel(rotulo)
                titulo.setObjectName("sidebarSeccao")
                lay.insertWidget(posicao, titulo)
            elif chave in antigos:
                lay.insertWidget(posicao, antigos[chave])
            else:
                botao = QPushButton(rotulo)
                botao.setObjectName("navButton")
                botao.setCheckable(True)
                botao.setCursor(modelo.cursor())
                botao.clicked.connect(lambda _=False, k=chave: self._nav_select(k))
                self._nav_buttons[chave] = botao
                lay.insertWidget(posicao, botao)
            posicao += 1

    def _ligar(self) -> None:
        p = self.painel
        p.novo_orcamento.connect(lambda: self._abrir_editor(None))
        p.novo_cliente.connect(self._novo_cliente)
        p.abrir_orcamento.connect(self._abrir_editor)
        p.ir_para.connect(self._ir_para)
        self.clientes_crm.abrir_orcamento.connect(self._abrir_editor)
        self.clientes_crm.novo_orcamento.connect(lambda: self._abrir_editor(None))
        self.distribuicao.abrir_orcamento.connect(self._abrir_editor)
        self.distribuicao.ver_stock.connect(self._ver_stock)
        self.stock_view.abrir_orcamento.connect(self._abrir_editor)

    # ------------------------------------------------------------------
    def _nav_select(self, key: str) -> None:
        if self._novas:  # durante a construção da janela original ainda não existem
            key = {"dashboard": "inicio", "clientes": "clientes_crm"}.get(key, key)
        if key in self._novas:
            vista = self._novas[key]
            vista.atualizar()
            self.stack.setCurrentWidget(vista)
            for chave, botao in self._nav_buttons.items():
                botao.setChecked(chave == key)
            self._nav_buttons[key].setFocus()
            return
        super()._nav_select(key)
        for chave, botao in self._nav_buttons.items():
            if chave in self._novas:
                botao.setChecked(False)

    def _ir_para(self, destino: str, dado) -> None:
        if destino == "orcamento":
            self._abrir_editor(dado)
        elif destino == "distribuicao":
            self._nav_select("distribuicao")
            self.distribuicao.abrir(int(dado))
        elif destino.startswith("stock"):
            self._nav_select("stock")
            separador = {"stock_disponibilidade": 0, "stock_equipamento": 1, "stock_consumiveis": 2}.get(destino, 0)
            self.stock_view.separadores.setCurrentIndex(separador)
            if destino == "stock_disponibilidade" and dado:
                self.stock_view.mostrar_intervalo(dado[0], dado[1])

    def _ver_stock(self, inicio, fim) -> None:
        self._nav_select("stock")
        self.stock_view.mostrar_intervalo(inicio, fim)

    def _novo_cliente(self) -> None:
        self._nav_select("clientes_crm")
        self.clientes_crm.novo()

    def _voltar_da_edicao(self) -> None:
        super()._voltar_da_edicao()
        for botao in (self._nav_buttons[k] for k in self._novas):
            botao.setChecked(False)

    def _criar_cronograma(self, budget_id: int) -> None:
        """O botão «Cronograma» do orçamento passa a oferecer a distribuição nova."""
        caixa = QMessageBox(self)
        caixa.setWindowTitle("Planear o evento")
        caixa.setText("Como quer distribuir o material deste orçamento?")
        caixa.setInformativeText(
            "A distribuição por dias e artistas é uma grelha simples (artigo × artista) com verificação de stock "
            "e PDF por artista. O cronograma clássico mantém-se disponível.")
        nova = caixa.addButton("Distribuição por dias e artistas", QMessageBox.AcceptRole)
        classico = caixa.addButton("Cronograma clássico", QMessageBox.ActionRole)
        caixa.addButton("Cancelar", QMessageBox.RejectRole)
        caixa.setDefaultButton(nova)
        caixa.exec()
        if caixa.clickedButton() is nova:
            self._nav_select("distribuicao")
            self.distribuicao.abrir(budget_id)
        elif caixa.clickedButton() is classico:
            super()._criar_cronograma(budget_id)

    def _aplicar_tema(self) -> None:
        super()._aplicar_tema()
        estilo.aplicar_qss_extra(QApplication.instance())

    def _focar_pesquisa(self) -> None:
        if self.stack.currentWidget() is self.clientes_crm:
            self.clientes_crm.focar_pesquisa()
        else:
            super()._focar_pesquisa()
