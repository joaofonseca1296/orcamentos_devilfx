"""Clientes com ficha e histórico de orçamentos (substitui a lista simples)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.db import repositories
from app.db.models import Client
from app.ui.widgets.common import (
    avisar,
    confirmar,
    danger_button,
    erro,
    hr,
    page_title,
    primary_button,
    secondary_button,
    section_label,
)
from app.utils.formatting import format_currency

from devilfx import bd, resumo
from devilfx.ui import estilo
from devilfx.ui.estilo import Cartao, Kpi, celula, tabela

CAMPOS = [
    ("nome", "Nome / empresa"), ("pessoa_contacto", "Pessoa de contacto"), ("nif", "NIF"),
    ("telefone", "Telefone"), ("email", "E-mail"), ("morada", "Morada"),
    ("codigo_postal", "Código postal"), ("localidade", "Localidade"), ("pais", "País"),
]


class _DialogoCliente(QDialog):
    def __init__(self, cliente: dict | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editar cliente" if cliente else "Novo cliente")
        self.setMinimumWidth(480)
        form = QFormLayout(self)
        self.campos: dict[str, QLineEdit] = {}
        for chave, rotulo in CAMPOS:
            campo = QLineEdit((cliente or {}).get(chave) or ("Portugal" if chave == "pais" and not cliente else ""))
            self.campos[chave] = campo
            form.addRow(rotulo, campo)
        self.observacoes = QPlainTextEdit((cliente or {}).get("observacoes") or "")
        self.observacoes.setFixedHeight(80)
        form.addRow("Notas", self.observacoes)
        self.ativo = QCheckBox("Cliente ativo")
        self.ativo.setChecked(bool((cliente or {"ativo": 1})["ativo"]))
        form.addRow("", self.ativo)
        botoes = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        botoes.button(QDialogButtonBox.Save).setText("Guardar")
        botoes.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botoes.accepted.connect(self._aceitar)
        botoes.rejected.connect(self.reject)
        form.addRow(botoes)

    def _aceitar(self) -> None:
        if not self.campos["nome"].text().strip():
            avisar(self, "Cliente", "Indique o nome do cliente.")
            return
        self.accept()

    def valores(self) -> dict:
        dados = {chave: campo.text().strip() for chave, campo in self.campos.items()}
        dados["observacoes"] = self.observacoes.toPlainText().strip()
        dados["ativo"] = self.ativo.isChecked()
        return dados


class ClientesCrmView(QWidget):
    abrir_orcamento = Signal(int)
    novo_orcamento = Signal()
    alterado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._orcamentos: list[dict] = []
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 20, 24, 16)
        raiz.setSpacing(10)
        topo = QHBoxLayout()
        topo.addWidget(page_title("Clientes"))
        topo.addStretch(1)
        b_novo = primary_button("+ Novo cliente")
        topo.addWidget(b_novo)
        raiz.addLayout(topo)
        raiz.addWidget(hr())

        divisor = QSplitter(Qt.Horizontal)
        esquerda = QWidget()
        el = QVBoxLayout(esquerda)
        el.setContentsMargins(0, 0, 8, 0)
        self.pesquisa = QLineEdit()
        self.pesquisa.setPlaceholderText("Pesquisar por nome, NIF, contacto ou localidade…")
        self.pesquisa.setClearButtonEnabled(True)
        el.addWidget(self.pesquisa)
        self.ver_inativos = QCheckBox("Mostrar inativos")
        el.addWidget(self.ver_inativos)
        self.lista = tabela(["Cliente", "Orçamentos", "Aprovado"])
        el.addWidget(self.lista, 1)
        divisor.addWidget(esquerda)

        self.ficha = Cartao()
        cab = QHBoxLayout()
        self.nome = QLabel("")
        self.nome.setObjectName("fichaNome")
        self.nome.setWordWrap(True)
        self.estado = estilo.etiqueta("")
        cab.addWidget(self.nome, 1)
        cab.addWidget(self.estado)
        self.ficha.corpo.addLayout(cab)
        self.contactos = estilo.texto_secundario("")
        self.contactos.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.ficha.corpo.addWidget(self.contactos)
        self.notas = estilo.barra_aviso("", "aviso")
        self.ficha.corpo.addWidget(self.notas)
        kpis = QHBoxLayout()
        self.kpi_n = Kpi("Orçamentos")
        self.kpi_aprovado = Kpi("Aprovado")
        self.kpi_aberto = Kpi("Em aberto")
        for k in (self.kpi_n, self.kpi_aprovado, self.kpi_aberto):
            kpis.addWidget(k, 1)
        self.ficha.corpo.addLayout(kpis)
        self.ficha.corpo.addWidget(section_label("HISTÓRICO DE ORÇAMENTOS E EVENTOS"))
        self.historico = tabela(["Datas do evento", "Evento", "N.º", "Estado", "Valor"], esticar=1)
        self.ficha.corpo.addWidget(self.historico, 1)
        acoes = QHBoxLayout()
        self.b_editar = secondary_button("Editar cliente")
        self.b_orc = secondary_button("+ Novo orçamento")
        self.b_eliminar = danger_button("Eliminar")
        acoes.addWidget(self.b_editar)
        acoes.addWidget(self.b_orc)
        acoes.addStretch(1)
        acoes.addWidget(self.b_eliminar)
        self.ficha.corpo.addLayout(acoes)
        divisor.addWidget(self.ficha)
        divisor.setStretchFactor(0, 2)
        divisor.setStretchFactor(1, 3)
        raiz.addWidget(divisor, 1)

        b_novo.clicked.connect(self.novo)
        self.pesquisa.textChanged.connect(self._carregar_lista)
        self.ver_inativos.toggled.connect(self._carregar_lista)
        self.lista.itemSelectionChanged.connect(self._carregar_ficha)
        self.lista.cellDoubleClicked.connect(lambda *_: self._editar())
        self.historico.cellDoubleClicked.connect(self._abrir_historico)
        self.b_editar.clicked.connect(self._editar)
        self.b_orc.clicked.connect(self.novo_orcamento.emit)
        self.b_eliminar.clicked.connect(self._eliminar)
        self.atualizar()

    def focar_pesquisa(self) -> None:
        self.pesquisa.setFocus()
        self.pesquisa.selectAll()

    def atualizar(self) -> None:
        self._orcamentos = resumo.orcamentos_com_totais()
        self._carregar_lista()

    def _clientes(self) -> list[dict]:
        termo = self.pesquisa.text().strip().casefold()
        linhas = bd.consultar("SELECT * FROM clients ORDER BY nome COLLATE NOCASE")
        resultado = []
        for c in linhas:
            if not c["ativo"] and not self.ver_inativos.isChecked():
                continue
            texto = " ".join(str(c.get(k) or "") for k in ("nome", "nif", "pessoa_contacto", "localidade", "email"))
            if termo and termo not in texto.casefold():
                continue
            resultado.append(c)
        return resultado

    def _carregar_lista(self) -> None:
        anterior = estilo.dado_selecionado(self.lista)
        self._lista = self._clientes()
        t = self.lista
        t.blockSignals(True)
        t.setRowCount(0)
        for c in self._lista:
            r = resumo.resumo_cliente(c["id"], self._orcamentos)
            linha = t.rowCount()
            t.insertRow(linha)
            t.setItem(linha, 0, celula(c["nome"] + ("" if c["ativo"] else "  (inativo)"), c["id"], negrito=True,
                                       dica=c["localidade"] or ""))
            t.setItem(linha, 1, celula(str(len(r["orcamentos"])), direita=True))
            t.setItem(linha, 2, celula(format_currency(r["total_aprovado"]) if r["total_aprovado"] else "", direita=True))
            if c["id"] == anterior:
                t.selectRow(linha)
        if t.currentRow() < 0 and t.rowCount():
            t.selectRow(0)
        t.blockSignals(False)
        self._carregar_ficha()

    def _atual(self) -> dict | None:
        cid = estilo.dado_selecionado(self.lista)
        return next((c for c in getattr(self, "_lista", []) if c["id"] == cid), None)

    def _carregar_ficha(self) -> None:
        c = self._atual()
        for w in (self.b_editar, self.b_eliminar):
            w.setEnabled(c is not None)
        if c is None:
            self.nome.setText("Sem clientes" if not self.pesquisa.text() else "Nenhum cliente corresponde à pesquisa")
            self.estado.setVisible(False)
            self.contactos.setText("Crie o primeiro cliente em «+ Novo cliente»." if not self.pesquisa.text() else "")
            self.notas.setVisible(False)
            self.historico.setRowCount(0)
            for k in (self.kpi_n, self.kpi_aprovado, self.kpi_aberto):
                k.definir("—")
            return
        self.nome.setText(c["nome"])
        self.estado.setVisible(True)
        self.estado.setText("Ativo" if c["ativo"] else "Inativo")
        estilo.definir_tom(self.estado, "ok" if c["ativo"] else "erro")
        morada = ", ".join(p for p in [c["morada"], " ".join(p for p in [c["codigo_postal"], c["localidade"]] if p),
                                       c["pais"]] if p)
        linhas = [
            " · ".join(p for p in [c["pessoa_contacto"], c["telefone"], c["email"]] if p),
            " · ".join(p for p in [f"NIF {c['nif']}" if c["nif"] else "", morada] if p),
        ]
        self.contactos.setText("\n".join(l for l in linhas if l) or "Sem contactos registados.")
        self.notas.setText(c["observacoes"] or "")
        self.notas.setVisible(bool(c["observacoes"]))
        r = resumo.resumo_cliente(c["id"], self._orcamentos)
        self.kpi_n.definir(str(len(r["orcamentos"])), f"{r['n_aprovados']} aprovado(s)")
        self.kpi_aprovado.definir(format_currency(r["total_aprovado"]), "com IVA")
        self.kpi_aberto.definir(format_currency(r["total_em_aberto"]), "rascunhos e enviados")
        t = self.historico
        t.setRowCount(0)
        for o in r["orcamentos"]:
            linha = t.rowCount()
            t.insertRow(linha)
            fundo = {"Aprovado": estilo.FUNDO_OK, "Enviado": estilo.FUNDO_AVISO,
                     "Recusado": estilo.FUNDO_ERRO, "Cancelado": estilo.FUNDO_ERRO}.get(o["estado"])
            t.setItem(linha, 0, celula(estilo.periodo(o["data_inicial"], o["data_final"]), o["id"]))
            t.setItem(linha, 1, celula(o["projeto"] or "(sem nome)", dica=o["local"]))
            t.setItem(linha, 2, celula(o["numero"]))
            t.setItem(linha, 3, celula(o["estado"], fundo=fundo))
            t.setItem(linha, 4, celula(format_currency(o["total"]), direita=True))

    def _abrir_historico(self, linha: int, _coluna: int) -> None:
        item = self.historico.item(linha, 0)
        if item is not None:
            self.abrir_orcamento.emit(int(item.data(Qt.UserRole)))

    def _guardar(self, dados: dict, cliente_id: int | None) -> bool:
        if dados["nif"]:
            outro = bd.um("SELECT nome FROM clients WHERE nif = ? AND id <> ?", (dados["nif"], cliente_id or 0))
            if outro and not confirmar(self, "NIF repetido",
                                       f"Já existe o cliente «{outro['nome']}» com este NIF. Guardar mesmo assim?"):
                return False
        try:
            repositories.guardar(Client, dados, cliente_id)
        except Exception as exc:  # noqa: BLE001 - mostrar o erro ao utilizador em vez de fechar
            erro(self, "Não foi possível guardar o cliente", str(exc))
            return False
        return True

    def novo(self) -> None:
        dlg = _DialogoCliente(None, self)
        if dlg.exec() == QDialog.Accepted and self._guardar(dlg.valores(), None):
            self.pesquisa.clear()
            self.atualizar()
            novo = bd.um("SELECT MAX(id) AS id FROM clients")
            for linha in range(self.lista.rowCount()):
                if self.lista.item(linha, 0).data(Qt.UserRole) == novo["id"]:
                    self.lista.selectRow(linha)
            self.alterado.emit()

    def _editar(self) -> None:
        c = self._atual()
        if c is None:
            return
        dlg = _DialogoCliente(c, self)
        if dlg.exec() == QDialog.Accepted and self._guardar(dlg.valores(), c["id"]):
            self.atualizar()
            self.alterado.emit()

    def _eliminar(self) -> None:
        c = self._atual()
        if c is None:
            return
        if repositories.cliente_em_uso(c["id"]):
            if confirmar(self, "Cliente com orçamentos",
                         f"«{c['nome']}» tem orçamentos e não pode ser eliminado. Quer marcá-lo como inativo?"):
                bd.executar("UPDATE clients SET ativo = 0 WHERE id = ?", (c["id"],))
                self.atualizar()
                self.alterado.emit()
            return
        if confirmar(self, "Eliminar cliente", f"Eliminar «{c['nome']}»? Não pode ser desfeito."):
            repositories.eliminar(Client, c["id"])
            self.atualizar()
            self.alterado.emit()
