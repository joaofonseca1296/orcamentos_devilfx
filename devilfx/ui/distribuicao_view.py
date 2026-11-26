"""Ecrã de distribuição: grelha artigo × artista, agrupada por dia."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QStackedWidget,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ui.widgets.common import (
    EstadoVazio,
    avisar,
    confirmar,
    danger_button,
    erro,
    hr,
    page_title,
    primary_button,
    secondary_button,
)

from devilfx import bd, distribuicao as dist, pdf_listagem
from devilfx.ui import estilo

DIAS_ABREV = ["SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM"]
COL_GRUPO, COL_ARTIGO, COL_ORC, COL_TOTAL, COL_PRIMEIRO_ARTISTA = 0, 1, 2, 3, 4
PAPEL_CORES = Qt.UserRole + 1  # (fundo, texto) pintados pelo delegado, imunes à folha de estilos
LINHA_DIAS = 0  # a seguir: linha dos palcos (se houver), linha dos artistas e as linhas de artigos
BRANCO = QBrush(QColor("#FFFFFF"))


class _DelegadoGrupo(QStyledItemDelegate):
    """Pinta os cabeçalhos escuros e, na coluna «Grupo», edita com a lista dos grupos já usados."""

    def paint(self, painter, option, index):
        cores = index.data(PAPEL_CORES)
        if not cores:
            super().paint(painter, option, index)
            return
        painter.save()
        painter.fillRect(option.rect, QColor(cores[0]))
        painter.setPen(QColor(cores[1]))
        fonte = index.data(Qt.FontRole)
        if fonte is not None:
            painter.setFont(fonte)
        alinhamento = index.data(Qt.TextAlignmentRole) or int(Qt.AlignLeft | Qt.AlignVCenter)
        painter.drawText(option.rect.adjusted(6, 0, -6, 0), int(alinhamento) | int(Qt.TextWordWrap),
                         str(index.data(Qt.DisplayRole) or ""))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawLine(option.rect.topRight(), option.rect.bottomRight())
        painter.restore()

    def createEditor(self, parent, option, index):
        if index.column() != COL_GRUPO:
            return super().createEditor(parent, option, index)
        combo = QComboBox(parent)
        combo.setEditable(True)
        combo.addItems(dist.grupos_conhecidos())
        return combo

    def setEditorData(self, editor, index):
        if isinstance(editor, QComboBox):
            editor.setCurrentText(index.data(Qt.EditRole) or "")
        else:
            super().setEditorData(editor, index)

    def setModelData(self, editor, model, index):
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentText().strip(), Qt.EditRole)
        else:
            super().setModelData(editor, model, index)


class _DialogoArtista(QDialog):
    def __init__(self, titulo: str, dias: list[date], dia: date | None, nome: str = "", hora: str = "",
                 notas: str = "", palco: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        self.dia = QComboBox()
        for d in dias:
            self.dia.addItem(f"{DIAS_ABREV[d.weekday()].capitalize()} {d:%d/%m/%Y}", d)
        self.dia.addItem("Outra data…", None)
        self.outra = estilo.campo_data(dia or (dias[0] if dias else date.today()))
        indice = self.dia.findData(dia) if dia in dias else (0 if dias and dia is None else self.dia.count() - 1)
        self.dia.setCurrentIndex(indice)
        self.outra.setEnabled(self.dia.currentData() is None)
        self.dia.currentIndexChanged.connect(lambda: self.outra.setEnabled(self.dia.currentData() is None))
        self.palco = QComboBox()
        self.palco.setEditable(True)
        self.palco.addItem("")
        self.palco.addItems(dist.palcos_conhecidos())
        self.palco.setCurrentText(palco)
        self.palco.lineEdit().setPlaceholderText("Opcional — escolha ou escreva (ex.: Palco Principal)")
        self.nome = QLineEdit(nome)
        self.nome.setPlaceholderText("Nome do artista ou momento (ex.: Abertura de portas)")
        self.hora = QLineEdit(hora)
        self.hora.setPlaceholderText("Opcional — ex.: 23:30")
        self.notas = QLineEdit(notas)
        self.notas.setPlaceholderText("Opcional — aparece na folha do artista")
        form.addRow("Dia", self.dia)
        form.addRow("", self.outra)
        form.addRow("Palco", self.palco)
        form.addRow("Artista", self.nome)
        form.addRow("Hora", self.hora)
        form.addRow("Notas", self.notas)
        botoes = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        botoes.button(QDialogButtonBox.Save).setText("Guardar")
        botoes.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        form.addRow(botoes)
        self.nome.setFocus()

    def data_escolhida(self) -> date:
        return self.dia.currentData() or estilo.ler_data(self.outra)


class DistribuicaoView(QWidget):
    abrir_orcamento = Signal(int)
    ver_stock = Signal(object, object)
    alterado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.matriz: dist.Matriz | None = None
        self._a_preencher = False
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 20, 24, 16)
        raiz.setSpacing(8)

        topo = QHBoxLayout()
        topo.addWidget(page_title("Distribuição por dias e artistas"))
        topo.addStretch(1)
        self.com_capa = QCheckBox("Capa")
        self.com_capa.setChecked(True)
        self.com_resumo = QCheckBox("Resumo por dia")
        self.com_resumo.setChecked(True)
        self.folha_por_artista = QCheckBox("Uma folha por artista")
        self.folha_por_artista.setChecked(True)
        self.folha_por_artista.setToolTip("Desligado: os artistas do mesmo dia seguem-se na mesma página, por palco.")
        self.b_pdf = primary_button("Exportar PDF por artista…")
        topo.addWidget(self.com_capa)
        topo.addWidget(self.com_resumo)
        topo.addWidget(self.folha_por_artista)
        topo.addWidget(self.b_pdf)
        raiz.addLayout(topo)
        raiz.addWidget(hr())

        escolha = QHBoxLayout()
        escolha.addWidget(QLabel("Evento"))
        self.combo = QComboBox()
        self.combo.setMinimumWidth(420)
        escolha.addWidget(self.combo, 1)
        self.b_orcamento = secondary_button("Abrir orçamento")
        self.b_stock = secondary_button("Ver stock nestas datas")
        escolha.addWidget(self.b_orcamento)
        escolha.addWidget(self.b_stock)
        raiz.addLayout(escolha)
        self.info = estilo.texto_secundario("")
        raiz.addWidget(self.info)

        cab_doc = QHBoxLayout()
        cab_doc.addWidget(QLabel("Referência do documento"))
        self.referencia = QLineEdit()
        self.referencia.setPlaceholderText("Ex.: 2026-FL-02 (se vazio usa o n.º do orçamento)")
        self.referencia.setMaximumWidth(280)
        cab_doc.addWidget(self.referencia)
        cab_doc.addWidget(QLabel("Subtítulo da capa"))
        self.subtitulo = QLineEdit()
        self.subtitulo.setPlaceholderText("Ex.: Special Effects · Confetti & CO2")
        cab_doc.addWidget(self.subtitulo, 1)
        self.auto_consumiveis = QCheckBox("Preencher consumíveis da máquina")
        self.auto_consumiveis.setChecked(True)
        self.auto_consumiveis.setToolTip(
            "Ao escrever a quantidade de uma máquina, os consumíveis associados a ela (Stock → Consumíveis) "
            "recebem a mesma quantidade, se a célula ainda estiver vazia.")
        cab_doc.addWidget(self.auto_consumiveis)
        raiz.addLayout(cab_doc)

        barra = QHBoxLayout()
        barra.setSpacing(6)
        self.b_novo_artista = primary_button("+ Artista")
        self.b_editar_artista = secondary_button("Editar")
        self.b_duplicar_artista = secondary_button("Duplicar")
        self.b_esq = secondary_button("◀")
        self.b_dir = secondary_button("▶")
        self.b_remover_artista = danger_button("Remover artista")
        self.b_catalogo = secondary_button("+ Artigo do catálogo")
        self.b_livre = secondary_button("+ Linha livre")
        self.b_cima = secondary_button("▲")
        self.b_baixo = secondary_button("▼")
        self.b_remover_linha = danger_button("Remover linha")
        for b in (self.b_novo_artista, self.b_editar_artista, self.b_duplicar_artista, self.b_esq, self.b_dir,
                  self.b_remover_artista):
            barra.addWidget(b)
        barra.addSpacing(18)
        for b in (self.b_catalogo, self.b_livre, self.b_cima, self.b_baixo, self.b_remover_linha):
            barra.addWidget(b)
        barra.addStretch(1)
        raiz.addLayout(barra)
        self.b_esq.setToolTip("Mover o artista para antes (dentro do mesmo dia e palco)")
        self.b_dir.setToolTip("Mover o artista para depois (dentro do mesmo dia e palco)")
        self.b_cima.setToolTip("Subir a linha — a ordem das linhas define a ordem dos grupos na folha")
        self.b_baixo.setToolTip("Descer a linha")

        self.aviso = estilo.barra_aviso("")
        raiz.addWidget(self.aviso)

        self.pilha = QStackedWidget()
        self.grelha = QTableWidget()
        self.grelha.setObjectName("grelha")
        self.grelha.horizontalHeader().setVisible(False)
        self.grelha.verticalHeader().setVisible(False)
        self.grelha.setSelectionMode(QAbstractItemView.SingleSelection)
        self.grelha.setItemDelegate(_DelegadoGrupo(self.grelha))
        self.grelha.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.AnyKeyPressed
                                    | QAbstractItemView.EditKeyPressed | QAbstractItemView.SelectedClicked)
        self.pilha.addWidget(self.grelha)
        self.vazio = EstadoVazio("Ainda não há orçamentos. Crie um orçamento para o poder distribuir por artistas.")
        self.pilha.addWidget(self.vazio)
        raiz.addWidget(self.pilha, 1)
        raiz.addWidget(estilo.texto_secundario(
            "Escreva em cada célula a quantidade que o artista usa. As máquinas reutilizam-se entre artistas do mesmo "
            "palco (conta o máximo) e somam entre palcos do mesmo dia; os consumíveis somam sempre. Nas linhas livres pode escrever um número "
            "(«4 disparos…») ou «x» para a frase aparecer sem quantidade."))

        self.combo.currentIndexChanged.connect(self._ao_mudar_evento)
        self.grelha.itemChanged.connect(self._ao_editar)
        self.grelha.cellDoubleClicked.connect(self._ao_duplo_clique)
        self.b_novo_artista.clicked.connect(self._novo_artista)
        self.b_editar_artista.clicked.connect(self._editar_artista)
        self.b_duplicar_artista.clicked.connect(self._duplicar_artista)
        self.b_esq.clicked.connect(lambda: self._mover_artista(-1))
        self.b_dir.clicked.connect(lambda: self._mover_artista(1))
        self.b_remover_artista.clicked.connect(self._remover_artista)
        self.b_catalogo.clicked.connect(self._artigo_do_catalogo)
        self.b_livre.clicked.connect(self._linha_livre)
        self.b_cima.clicked.connect(lambda: self._mover_linha(-1))
        self.b_baixo.clicked.connect(lambda: self._mover_linha(1))
        self.b_remover_linha.clicked.connect(self._remover_linha)
        self.b_pdf.clicked.connect(self._exportar)
        self.b_orcamento.clicked.connect(lambda: self.budget_id and self.abrir_orcamento.emit(self.budget_id))
        self.b_stock.clicked.connect(self._ver_stock)
        self.referencia.editingFinished.connect(self._guardar_cabecalho)
        self.subtitulo.editingFinished.connect(self._guardar_cabecalho)
        self.atualizar()

    # ------------------------------------------------------------------
    @property
    def budget_id(self) -> int | None:
        return self.combo.currentData()

    def atualizar(self) -> None:
        """Recarrega a lista de eventos (mantendo o selecionado) e a grelha."""
        atual = self.budget_id
        self.combo.blockSignals(True)
        self.combo.clear()
        for o in dist.listar_orcamentos():
            marca = f" · {o['n_artistas']} artista(s)" if o["n_artistas"] else ""
            self.combo.addItem(
                f"{o['projeto_nome'] or '(sem nome)'} · {estilo.periodo(o['data_inicial'], o['data_final'])} · "
                f"{o['numero']}{marca}", o["id"])
        if atual is not None:
            self.combo.setCurrentIndex(max(self.combo.findData(atual), 0))
        self.combo.blockSignals(False)
        self._recarregar()

    def abrir(self, budget_id: int) -> None:
        self.atualizar()
        indice = self.combo.findData(budget_id)
        if indice >= 0:
            self.combo.setCurrentIndex(indice)
            self._recarregar()

    def _ao_mudar_evento(self) -> None:
        self._recarregar()

    # ------------------------------------------------------------------
    def _recarregar(self) -> None:
        tem = self.budget_id is not None
        self.pilha.setCurrentIndex(0 if tem else 1)
        for w in (self.b_pdf, self.b_orcamento, self.b_stock, self.b_novo_artista, self.b_catalogo, self.b_livre,
                  self.referencia, self.subtitulo):
            w.setEnabled(tem)
        if not tem:
            self.matriz = None
            self.info.setText("")
            self.aviso.setVisible(False)
            return
        linha_atual, coluna_atual = self.grelha.currentRow(), self.grelha.currentColumn()
        self.matriz = m = dist.carregar_matriz(self.budget_id)
        o = m.orcamento
        self.info.setText(" · ".join(p for p in [
            o["cliente"] or "", o["local"] or "", estilo.periodo(o["data_inicial"], o["data_final"]),
            f"Estado: {o['estado']}"] if p))
        if not self.referencia.hasFocus():
            self.referencia.setText(m.plano["referencia"])
        if not self.subtitulo.hasFocus():
            self.subtitulo.setText(m.plano["subtitulo"])
        self._preencher(m)
        if 0 <= linha_atual < self.grelha.rowCount() and 0 <= coluna_atual < self.grelha.columnCount():
            self.grelha.setCurrentCell(linha_atual, coluna_atual)
        self._resumir_avisos(m)

    def _fixa(self, texto: str, fundo: QColor | None = None, cor: str | None = None, negrito: bool = False,
              centro: bool = False, dica: str = "") -> QTableWidgetItem:
        item = QTableWidgetItem(texto)
        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        if fundo is not None:
            item.setBackground(QBrush(fundo))
        if cor and fundo is not None:
            item.setData(PAPEL_CORES, (fundo.name(), cor))
        if negrito:
            f = item.font()
            f.setBold(True)
            item.setFont(f)
        if centro:
            item.setTextAlignment(Qt.AlignCenter)
        if dica:
            item.setToolTip(dica)
        return item

    def _preencher(self, m: dist.Matriz) -> None:
        self._a_preencher = True
        g = self.grelha
        g.clear()
        g.clearSpans()
        n = len(m.artistas)
        col_total = COL_TOTAL
        g.setColumnCount(COL_PRIMEIRO_ARTISTA + n)
        tipo_anterior = None
        linhas_grelha: list[tuple[str, object]] = []
        for linha in m.linhas:
            if linha.tipo != tipo_anterior:
                linhas_grelha.append(("seccao", linha.tipo))
                tipo_anterior = linha.tipo
            linhas_grelha.append(("linha", linha))
        com_palcos = m.tem_palcos()
        self._linha_artistas = 2 if com_palcos else 1
        self._primeira_linha = self._linha_artistas + 1
        LINHA_ARTISTAS, PRIMEIRA_LINHA = self._linha_artistas, self._primeira_linha
        g.setRowCount(PRIMEIRA_LINHA + len(linhas_grelha))

        # cabeçalhos: dias (agrupados), palcos (se houver) e artistas
        for coluna, texto in ((COL_GRUPO, "GRUPO"), (COL_ARTIGO, "ARTIGO"), (COL_ORC, "ORÇ."), (col_total, "TOTAL")):
            g.setItem(LINHA_DIAS, coluna, self._fixa(texto, estilo.FUNDO_SECCAO, "#FFFFFF", True, True))
            g.setSpan(LINHA_DIAS, coluna, PRIMEIRA_LINHA, 1)
        coluna = COL_PRIMEIRO_ARTISTA
        for dia in m.dias():
            do_dia = m.artistas_do_dia(dia)
            g.setItem(LINHA_DIAS, coluna, self._fixa(
                f"{DIAS_ABREV[dia.weekday()]} {dia:%d/%m}", estilo.FUNDO_DIA, "#FFFFFF", True, True))
            if len(do_dia) > 1:
                g.setSpan(LINHA_DIAS, coluna, 1, len(do_dia))
            for palco in m.palcos_do_dia(dia):
                do_palco = m.artistas_do_palco(dia, palco)
                if com_palcos:
                    g.setItem(1, coluna, self._fixa((palco or "sem palco").upper(), QColor("#E2231A"), "#FFFFFF",
                                                    True, True))
                    if len(do_palco) > 1:
                        g.setSpan(1, coluna, 1, len(do_palco))
                for a in do_palco:
                    item = self._fixa(a.nome + (f"\n{a.hora}" if a.hora else ""), estilo.FUNDO_FIXO, None, True, True,
                                      "Duplo clique para editar o artista" + (f"\n{a.notas}" if a.notas else ""))
                    item.setData(Qt.UserRole, ("artista", a.id))
                    g.setItem(LINHA_ARTISTAS, coluna, item)
                    coluna += 1
        if n == 0:
            g.setColumnCount(COL_PRIMEIRO_ARTISTA + 1)
            g.setItem(LINHA_DIAS, COL_PRIMEIRO_ARTISTA, self._fixa(
                "Ainda sem artistas — carregue em «+ Artista» para criar a primeira coluna.",
                estilo.FUNDO_AVISO, None, False, False))
            g.setSpan(LINHA_DIAS, COL_PRIMEIRO_ARTISTA, PRIMEIRA_LINHA, 1)

        for indice, (tipo, dado) in enumerate(linhas_grelha):
            r = PRIMEIRA_LINHA + indice
            if tipo == "seccao":
                g.setItem(r, 0, self._fixa("  " + dist.ROTULOS_TIPO[dado].upper(), QColor("#E2231A"), "#FFFFFF", True))
                g.setSpan(r, 0, 1, g.columnCount())
                continue
            linha: dist.Linha = dado
            grupo = QTableWidgetItem(linha.grupo_efetivo)
            grupo.setData(Qt.UserRole, ("grupo", linha.id))
            origem = ("escrito nesta grelha" if linha.grupo.strip() else
                      "herdado da máquina associada" if linha.tipo == dist.TIPO_CONSUMIVEL and linha.maquina_id
                      else "vem do catálogo")
            grupo.setToolTip("Título do cartão na folha do artista (ex.: FIRE MACHINE) — " + origem +
                             ". Duplo clique para alterar só neste evento; apague o texto para voltar ao do catálogo.")
            g.setItem(r, COL_GRUPO, grupo)
            if linha.tipo == dist.TIPO_LIVRE:
                artigo = QTableWidgetItem(linha.descricao)
                artigo.setData(Qt.UserRole, ("descricao", linha.id))
            else:
                artigo = self._fixa(linha.descricao)
                artigo.setData(Qt.UserRole, ("artigo", linha.id))
            g.setItem(r, COL_ARTIGO, artigo)
            orc = "" if linha.orcamentado is None else dist.formatar_qtd(linha.orcamentado)
            g.setItem(r, COL_ORC, self._fixa(orc, estilo.FUNDO_FIXO, None, False, True,
                                              "Quantidade no orçamento" if orc else "Não está no orçamento"))
            for j, a in enumerate(m.artistas):
                celula = QTableWidgetItem(m.valor(linha.id, a.id))
                celula.setTextAlignment(Qt.AlignCenter)
                celula.setData(Qt.UserRole, ("valor", linha.id, a.id))
                aviso = m.avisos_celula.get((linha.id, a.id))
                if aviso:
                    celula.setBackground(QBrush(estilo.FUNDO_ERRO if aviso.nivel == "erro" else estilo.FUNDO_AVISO))
                    celula.setToolTip(aviso.mensagem)
                g.setItem(r, COL_PRIMEIRO_ARTISTA + j, celula)
            if linha.tipo == dist.TIPO_LIVRE:
                total_txt, fundo, dica = "", estilo.FUNDO_FIXO, ""
            else:
                total = m.total_linha(linha)
                total_txt = dist.formatar_qtd(total) if total else ""
                aviso = m.avisos_linha.get(linha.id)
                fundo = estilo.FUNDO_AVISO if aviso else estilo.FUNDO_FIXO
                dica = aviso.mensagem if aviso else (
                    "Máquinas necessárias no pior dia (máximo por palco, somado entre palcos)"
                    if linha.tipo == dist.TIPO_EQUIPAMENTO else "Soma de todos os artistas")
                if linha.tipo == dist.TIPO_EQUIPAMENTO and total_txt:
                    total_txt = f"máx. {total_txt}"
            g.setItem(r, col_total, self._fixa(total_txt, fundo, None, True, True, dica))

        cab = g.horizontalHeader()
        cab.setSectionResizeMode(QHeaderView.Fixed)
        g.setColumnWidth(COL_GRUPO, 140)
        g.setColumnWidth(COL_ARTIGO, 290)
        g.setColumnWidth(COL_ORC, 56)
        for j in range(n):
            g.setColumnWidth(COL_PRIMEIRO_ARTISTA + j, 118)
        g.setColumnWidth(col_total, 76)
        if n == 0:
            g.setColumnWidth(COL_PRIMEIRO_ARTISTA, 470)
        g.setRowHeight(LINHA_DIAS, 28)
        if com_palcos:
            g.setRowHeight(1, 26)
        g.setRowHeight(LINHA_ARTISTAS, 44)
        self._a_preencher = False

    def _resumir_avisos(self, m: dist.Matriz) -> None:
        erros = [a for a in m.avisos_celula.values() if a.nivel == "erro"]
        avisos = [a for a in m.avisos_celula.values() if a.nivel == "aviso"] + list(m.avisos_linha.values())
        if erros:
            self.aviso.setText(f"{len(erros)} célula(s) pedem mais equipamento do que há disponível nesse dia. "
                               "Passe o rato pelas células a vermelho para ver o detalhe.")
            estilo.definir_tom(self.aviso, "erro")
        elif avisos:
            self.aviso.setText(f"{len(avisos)} quantidade(s) acima do orçamentado ou do stock de consumíveis "
                               "(a amarelo). Pode continuar, mas convém rever.")
            estilo.definir_tom(self.aviso, "aviso")
        elif m.artistas:
            self.aviso.setText("Tudo dentro do orçamentado e do stock disponível.")
            estilo.definir_tom(self.aviso, "ok")
        self.aviso.setVisible(bool(erros or avisos or m.artistas))

    # ------------------------------------------------------------------
    # Seleção atual
    # ------------------------------------------------------------------
    def _dado_atual(self):
        item = self.grelha.currentItem()
        return item.data(Qt.UserRole) if item is not None else None

    def _artista_atual(self) -> dist.Artista | None:
        if self.matriz is None:
            return None
        coluna = self.grelha.currentColumn() - COL_PRIMEIRO_ARTISTA
        if 0 <= coluna < len(self.matriz.artistas):
            return self.matriz.artistas[coluna]
        return None

    def _linha_atual(self) -> dist.Linha | None:
        if self.matriz is None or self.grelha.currentRow() < getattr(self, "_primeira_linha", 2):
            return None
        for coluna in (COL_GRUPO, COL_ARTIGO):
            item = self.grelha.item(self.grelha.currentRow(), coluna)
            dado = item.data(Qt.UserRole) if item is not None else None
            if dado and dado[0] in ("grupo", "descricao", "artigo"):
                return next((l for l in self.matriz.linhas if l.id == dado[1]), None)
        return None

    def _dias_possiveis(self) -> list[date]:
        dias: list[date] = []
        if self.matriz is not None:
            o = self.matriz.orcamento
            inicio, fim = dist._d(o["data_inicial"]), dist._d(o["data_final"])
            if inicio:
                fim = fim if fim and fim >= inicio else inicio
                atual = inicio
                while atual <= fim and len(dias) < 31:
                    dias.append(atual)
                    atual += timedelta(days=1)
            for d in self.matriz.dias():
                if d not in dias:
                    dias.append(d)
        return sorted(dias)

    # ------------------------------------------------------------------
    # Edição
    # ------------------------------------------------------------------
    def _ao_editar(self, item: QTableWidgetItem) -> None:
        if self._a_preencher:
            return
        dado = item.data(Qt.UserRole)
        if not dado:
            return
        try:
            if dado[0] == "valor":
                dist.definir_valor(dado[1], dado[2], item.text())
                self._preencher_consumiveis(dado[1], dado[2], item.text())
            elif dado[0] == "grupo":
                linha = next((l for l in self.matriz.linhas if l.id == dado[1]), None) if self.matriz else None
                novo = item.text().strip()
                if linha is not None and not linha.grupo.strip() and novo == linha.grupo_efetivo:
                    novo = ""  # não mudou: continua a seguir o catálogo
                dist.atualizar_linha(dado[1], grupo=novo)
            elif dado[0] == "descricao":
                if not item.text().strip():
                    raise ValueError("A descrição não pode ficar vazia.")
                dist.atualizar_linha(dado[1], descricao=item.text())
        except ValueError as exc:
            mensagem = str(exc)
            QTimer.singleShot(0, lambda: erro(self, "Valor inválido", mensagem))
        QTimer.singleShot(0, self._depois_de_alterar)

    def _preencher_consumiveis(self, linha_id: int, artista_id: int, valor: str) -> None:
        if self.matriz is None or not self.auto_consumiveis.isChecked() or dist.numero(valor) is None:
            return
        linha = next((l for l in self.matriz.linhas if l.id == linha_id), None)
        if linha is None:
            return
        for consumivel in self.matriz.consumiveis_da_maquina(linha):
            if not self.matriz.valor(consumivel.id, artista_id):
                dist.definir_valor(consumivel.id, artista_id, valor)

    def _depois_de_alterar(self) -> None:
        self._recarregar()
        self.alterado.emit()

    def _ao_duplo_clique(self, linha: int, coluna: int) -> None:
        if linha == getattr(self, "_linha_artistas", 1) and coluna >= COL_PRIMEIRO_ARTISTA:
            self._editar_artista()

    def _guardar_cabecalho(self) -> None:
        if self.matriz is None:
            return
        p = self.matriz.plano
        if (self.referencia.text().strip(), self.subtitulo.text().strip()) != (p["referencia"], p["subtitulo"]):
            dist.atualizar_plano(p["id"], self.referencia.text(), self.subtitulo.text(), p["notas"])
            self.matriz.plano = bd.um("SELECT * FROM dist_planos WHERE id = ?", (p["id"],))

    def _novo_artista(self) -> None:
        if self.matriz is None:
            return
        atual = self._artista_atual()
        dias = self._dias_possiveis()
        sugerido = atual.data if atual else (self.matriz.dias()[-1] if self.matriz.dias() else (dias[0] if dias else None))
        dlg = _DialogoArtista("Novo artista", dias, sugerido, palco=atual.palco if atual else "", parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            dist.adicionar_artista(self.matriz.plano["id"], dlg.data_escolhida(), dlg.nome.text(), dlg.hora.text(),
                                   dlg.notas.text(), dlg.palco.currentText())
        except ValueError as exc:
            erro(self, "Novo artista", str(exc))
            return
        self._depois_de_alterar()

    def _exigir_artista(self) -> dist.Artista | None:
        a = self._artista_atual()
        if a is None:
            avisar(self, "Artista", "Clique primeiro numa célula da coluna do artista.")
        return a

    def _editar_artista(self) -> None:
        a = self._exigir_artista()
        if a is None:
            return
        dlg = _DialogoArtista("Editar artista", self._dias_possiveis(), a.data, a.nome, a.hora, a.notas, a.palco, self)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            dist.atualizar_artista(a.id, dlg.data_escolhida(), dlg.nome.text(), dlg.hora.text(), dlg.notas.text(),
                                   dlg.palco.currentText())
        except ValueError as exc:
            erro(self, "Editar artista", str(exc))
            return
        self._depois_de_alterar()

    def _duplicar_artista(self) -> None:
        a = self._exigir_artista()
        if a is None:
            return
        dlg = _DialogoArtista(f"Duplicar «{a.nome}» (copia as quantidades)", self._dias_possiveis(), a.data, "",
                              a.hora, a.notas, a.palco, self)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            novo = dist.duplicar_artista(a.id, dlg.nome.text(), dlg.data_escolhida())
            dist.atualizar_artista(novo, dlg.data_escolhida(), dlg.nome.text(), dlg.hora.text(), dlg.notas.text(),
                                   dlg.palco.currentText())
        except ValueError as exc:
            erro(self, "Duplicar artista", str(exc))
            return
        self._depois_de_alterar()

    def _mover_artista(self, delta: int) -> None:
        a = self._exigir_artista()
        if a is None:
            return
        if dist.mover_artista(a.id, delta):
            coluna = self.grelha.currentColumn() + delta
            self._depois_de_alterar()
            self.grelha.setCurrentCell(self.grelha.currentRow(), coluna)

    def _remover_artista(self) -> None:
        a = self._exigir_artista()
        if a is None:
            return
        if confirmar(self, "Remover artista", f"Remover «{a.nome}» e as quantidades que lhe estão atribuídas?"):
            dist.remover_artista(a.id)
            self._depois_de_alterar()

    def _artigo_do_catalogo(self) -> None:
        if self.matriz is None:
            return
        existentes = {(l.tipo, l.origem_id) for l in self.matriz.linhas}
        opcoes: list[tuple[str, str, int, str]] = []
        for e in bd.consultar("SELECT id, nome FROM equipment WHERE ativo = 1 ORDER BY nome COLLATE NOCASE"):
            if (dist.TIPO_EQUIPAMENTO, e["id"]) not in existentes:
                opcoes.append((f"Equipamento · {e['nome']}", dist.TIPO_EQUIPAMENTO, e["id"], e["nome"]))
        for c in bd.consultar("SELECT id, nome FROM consumables WHERE ativo = 1 ORDER BY nome COLLATE NOCASE"):
            if (dist.TIPO_CONSUMIVEL, c["id"]) not in existentes:
                opcoes.append((f"Consumível · {c['nome']}", dist.TIPO_CONSUMIVEL, c["id"], c["nome"]))
        if not opcoes:
            avisar(self, "Catálogo", "Todos os artigos do catálogo já estão na grelha.")
            return
        escolha, ok = QInputDialog.getItem(self, "Artigo do catálogo",
                                           "Artigo a acrescentar (fora do orçamento):", [o[0] for o in opcoes], 0, False)
        if not ok:
            return
        _, tipo, origem, nome = next(o for o in opcoes if o[0] == escolha)
        dist.adicionar_linha(self.matriz.plano["id"], tipo, nome, origem_id=origem)
        self._depois_de_alterar()

    def _linha_livre(self) -> None:
        if self.matriz is None:
            return
        texto, ok = QInputDialog.getText(
            self, "Linha livre", "Texto da linha (ex.: «disparos confetis brancos» ou «Biodegradável e ignífugo»):")
        if not ok or not texto.strip():
            return
        atual = self._linha_atual()
        dist.adicionar_linha(self.matriz.plano["id"], dist.TIPO_LIVRE, texto, atual.grupo if atual else "")
        self._depois_de_alterar()

    def _exigir_linha(self) -> dist.Linha | None:
        linha = self._linha_atual()
        if linha is None:
            avisar(self, "Linha", "Clique primeiro numa linha da grelha.")
        return linha

    def _mover_linha(self, delta: int) -> None:
        linha = self._exigir_linha()
        if linha is not None and dist.mover_linha(linha.id, delta):
            destino = self.grelha.currentRow() + delta
            self._depois_de_alterar()
            self.grelha.setCurrentCell(destino, self.grelha.currentColumn())

    def _remover_linha(self) -> None:
        linha = self._exigir_linha()
        if linha is None:
            return
        if linha.orcamentado is not None:
            avisar(self, "Remover linha", "Esta linha vem do orçamento e não pode ser removida da grelha. "
                                          "Deixe as células vazias se não for usada.")
            return
        if confirmar(self, "Remover linha", f"Remover «{linha.descricao}» da grelha?"):
            dist.remover_linha(linha.id)
            self._depois_de_alterar()

    # ------------------------------------------------------------------
    def _ver_stock(self) -> None:
        if self.matriz is None:
            return
        o = self.matriz.orcamento
        dias = self.matriz.dias()
        inicio = dist._d(o["data_inicial"]) or (dias[0] if dias else date.today())
        fim = dist._d(o["data_final"]) or (dias[-1] if dias else inicio)
        self.ver_stock.emit(inicio, max(fim, inicio))

    def _exportar(self) -> None:
        if self.matriz is None:
            return
        self._guardar_cabecalho()
        if not self.matriz.artistas:
            avisar(self, "Exportar PDF", "Acrescente pelo menos um artista antes de exportar.")
            return
        import app.config as cfg  # noqa: PLC0415

        pasta = Path(cfg.EXPORT_DIR_DEFAULT)
        try:
            pasta.mkdir(parents=True, exist_ok=True)
        except OSError:
            pasta = Path.home()
        destino, _ = QFileDialog.getSaveFileName(self, "Guardar listagem por artista",
                                                 str(pasta / pdf_listagem.nome_ficheiro(self.matriz)), "PDF (*.pdf)")
        if not destino:
            return
        try:
            caminho = pdf_listagem.gerar_listagem(self.budget_id, Path(destino), self.com_capa.isChecked(),
                                                  self.com_resumo.isChecked(), self.folha_por_artista.isChecked())
        except (ValueError, OSError) as exc:
            erro(self, "Exportar PDF", f"Não foi possível criar o PDF: {exc}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho)))
