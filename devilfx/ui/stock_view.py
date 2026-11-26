"""Ecrã de stock: disponibilidade por datas, estado do equipamento e consumíveis."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QCheckBox,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui.widgets.common import (
    avisar,
    confirmar,
    danger_button,
    erro,
    hr,
    informar,
    page_title,
    primary_button,
    secondary_button,
    section_label,
)

from devilfx import stock
from devilfx.distribuicao import formatar_qtd
from devilfx.ui import estilo
from devilfx.ui.estilo import celula, tabela


class _DialogoIndisponivel(QDialog):
    def __init__(self, equipamentos: list[dict], selecionado: int | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Registar manutenção ou avaria")
        self.setMinimumWidth(440)
        form = QFormLayout(self)
        self.equipamento = QComboBox()
        for e in equipamentos:
            self.equipamento.addItem(f"{e['nome']}  (stock {e['stock_total']})", e["id"])
        if selecionado is not None:
            self.equipamento.setCurrentIndex(max(self.equipamento.findData(selecionado), 0))
        self.quantidade = QSpinBox()
        self.quantidade.setRange(1, 9999)
        self.estado = QComboBox()
        for chave, rotulo in stock.ESTADOS_INDISPONIVEL.items():
            self.estado.addItem(rotulo, chave)
        self.motivo = QLineEdit()
        self.motivo.setPlaceholderText("Ex.: válvula a perder pressão, enviado para reparação")
        self.inicio = estilo.campo_data()
        self.tem_fim = QCheckBox("Sei quando volta a estar disponível")
        self.fim = estilo.campo_data(date.today() + timedelta(days=7))
        self.fim.setEnabled(False)
        self.tem_fim.toggled.connect(self.fim.setEnabled)
        form.addRow("Equipamento", self.equipamento)
        form.addRow("Unidades", self.quantidade)
        form.addRow("Estado", self.estado)
        form.addRow("Motivo", self.motivo)
        form.addRow("Desde", self.inicio)
        form.addRow("", self.tem_fim)
        form.addRow("Até", self.fim)
        botoes = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        botoes.button(QDialogButtonBox.Save).setText("Guardar")
        botoes.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        form.addRow(botoes)


class _DialogoMovimento(QDialog):
    def __init__(self, tipo: str, item: stock.StockConsumivel, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{stock.TIPOS_MOVIMENTO[tipo]} — {item.nome}")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        form.addRow("Em stock agora", QLabel(f"{formatar_qtd(item.stock_atual)} {item.unidade}"))
        self.quantidade = QDoubleSpinBox()
        self.quantidade.setDecimals(2)
        self.quantidade.setRange(0, 999999)
        if tipo == "acerto":
            self.quantidade.setValue(float(max(item.stock_atual, Decimal(0))))
        self.data = estilo.campo_data()
        self.nota = QLineEdit()
        self.nota.setPlaceholderText({"entrada": "Ex.: compra ao fornecedor", "saida": "Ex.: evento, quebra",
                                      "acerto": "Ex.: contagem de armazém"}[tipo])
        form.addRow("Contagem real" if tipo == "acerto" else "Quantidade", self.quantidade)
        form.addRow("Data", self.data)
        form.addRow("Nota", self.nota)
        botoes = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        botoes.button(QDialogButtonBox.Save).setText("Guardar")
        botoes.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        form.addRow(botoes)


class StockView(QWidget):
    abrir_orcamento = Signal(int)
    alterado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 20, 24, 16)
        raiz.setSpacing(10)
        raiz.addWidget(page_title("Stock"))
        raiz.addWidget(hr())
        self.aviso_conflitos = estilo.barra_aviso("", "erro")
        raiz.addWidget(self.aviso_conflitos)
        self.separadores = QTabWidget()
        raiz.addWidget(self.separadores, 1)
        self.separadores.addTab(self._construir_disponibilidade(), "Disponibilidade por datas")
        self.separadores.addTab(self._construir_equipamento(), "Equipamento e manutenção")
        self.separadores.addTab(self._construir_consumiveis(), "Consumíveis")
        self.atualizar()

    # ------------------------------------------------------------------
    # Disponibilidade
    # ------------------------------------------------------------------
    def _construir_disponibilidade(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 12, 4, 4)
        barra = QHBoxLayout()
        barra.addWidget(QLabel("De"))
        self.disp_de = estilo.campo_data()
        barra.addWidget(self.disp_de)
        barra.addWidget(QLabel("até"))
        self.disp_ate = estilo.campo_data(date.today() + timedelta(days=30))
        barra.addWidget(self.disp_ate)
        for rotulo, dias in (("Hoje", 0), ("7 dias", 7), ("30 dias", 30), ("90 dias", 90)):
            b = secondary_button(rotulo)
            b.clicked.connect(lambda _=False, d=dias: self._intervalo_rapido(d))
            barra.addWidget(b)
        barra.addStretch(1)
        lay.addLayout(barra)
        lay.addWidget(estilo.texto_secundario(
            "Mostra o pior dia do intervalo. «Confirmado» são orçamentos aprovados; «Previsto» são rascunhos e "
            "enviados. Recusados e cancelados não ocupam equipamento."))
        divisor = QSplitter(Qt.Vertical)
        self.tab_disp = tabela(["Equipamento", "Categoria", "Stock", "Indisponível", "Confirmado", "Previsto", "Livre"])
        divisor.addWidget(self.tab_disp)
        baixo = QWidget()
        bl = QVBoxLayout(baixo)
        bl.setContentsMargins(0, 6, 0, 0)
        self.rotulo_reservas = section_label("EVENTOS QUE USAM ESTE EQUIPAMENTO")
        bl.addWidget(self.rotulo_reservas)
        self.tab_reservas = tabela(["Evento", "Orçamento", "Datas", "Estado", "Qtd."])
        bl.addWidget(self.tab_reservas)
        divisor.addWidget(baixo)
        divisor.setStretchFactor(0, 3)
        divisor.setStretchFactor(1, 2)
        lay.addWidget(divisor, 1)
        self.disp_de.dateChanged.connect(self._carregar_disponibilidade)
        self.disp_ate.dateChanged.connect(self._carregar_disponibilidade)
        self.tab_disp.itemSelectionChanged.connect(self._carregar_reservas)
        self.tab_reservas.cellDoubleClicked.connect(self._abrir_reserva)
        return w

    def _intervalo_rapido(self, dias: int) -> None:
        hoje = date.today()
        self.disp_de.blockSignals(True)
        self.disp_de.setDate(hoje)
        self.disp_de.blockSignals(False)
        self.disp_ate.setDate(hoje + timedelta(days=dias))
        self._carregar_disponibilidade()

    def mostrar_intervalo(self, inicio: date, fim: date) -> None:
        """Usado por outros ecrãs para abrir o stock já nas datas de um evento."""
        self.separadores.setCurrentIndex(0)
        self.disp_de.blockSignals(True)
        self.disp_de.setDate(inicio)
        self.disp_de.blockSignals(False)
        self.disp_ate.setDate(fim)
        self._carregar_disponibilidade()

    def _carregar_disponibilidade(self) -> None:
        inicio, fim = estilo.ler_data(self.disp_de), estilo.ler_data(self.disp_ate)
        self._disp = stock.disponibilidade(inicio, fim)
        anterior = estilo.dado_selecionado(self.tab_disp)
        t = self.tab_disp
        t.setRowCount(0)
        for d in self._disp:
            linha = t.rowCount()
            t.insertRow(linha)
            if d.sem_stock_definido:
                livre_txt, fundo, dica = "—", estilo.FUNDO_AVISO if d.reservado else None, \
                    "Stock não definido. Defina-o em «Equipamento e manutenção»."
                stock_txt = "por definir"
            else:
                livre_txt = str(d.livre)
                fundo = estilo.FUNDO_ERRO if d.livre < 0 else (estilo.FUNDO_OK if d.livre > 0 and d.reservado else None)
                dica = f"Faltam {-d.livre} unidade(s) no pior dia do intervalo." if d.livre < 0 else ""
                stock_txt = str(d.stock_total)
            t.setItem(linha, 0, celula(d.nome, d.equipment_id))
            t.setItem(linha, 1, celula(d.categoria))
            t.setItem(linha, 2, celula(stock_txt, direita=True))
            t.setItem(linha, 3, celula(str(d.indisponivel) if d.indisponivel else "", direita=True))
            t.setItem(linha, 4, celula(str(d.reservado_confirmado) if d.reservado_confirmado else "", direita=True))
            t.setItem(linha, 5, celula(str(d.reservado_previsto) if d.reservado_previsto else "", direita=True))
            t.setItem(linha, 6, celula(livre_txt, direita=True, fundo=fundo, dica=dica, negrito=True))
            if d.equipment_id == anterior:
                t.selectRow(linha)
        if t.currentRow() < 0 and t.rowCount():
            t.selectRow(0)
        self._carregar_reservas()

    def _carregar_reservas(self) -> None:
        eq_id = estilo.dado_selecionado(self.tab_disp)
        t = self.tab_reservas
        t.setRowCount(0)
        d = next((x for x in getattr(self, "_disp", []) if x.equipment_id == eq_id), None)
        if d is None:
            return
        self.rotulo_reservas.setText(f"EVENTOS QUE USAM {d.nome.upper()} NESTE INTERVALO")
        for r in d.reservas:
            linha = t.rowCount()
            t.insertRow(linha)
            t.setItem(linha, 0, celula(r.projeto or "(sem nome)", r.budget_id))
            t.setItem(linha, 1, celula(r.numero))
            t.setItem(linha, 2, celula(estilo.periodo(r.inicio, r.fim)))
            t.setItem(linha, 3, celula(r.estado))
            t.setItem(linha, 4, celula(str(r.quantidade), direita=True))

    def _abrir_reserva(self, linha: int, _coluna: int) -> None:
        item = self.tab_reservas.item(linha, 0)
        if item is not None:
            self.abrir_orcamento.emit(int(item.data(Qt.UserRole)))

    # ------------------------------------------------------------------
    # Equipamento e manutenção
    # ------------------------------------------------------------------
    def _construir_equipamento(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 12, 4, 4)
        barra = QHBoxLayout()
        b_stock = primary_button("Definir stock…")
        b_ind = secondary_button("Registar manutenção / avaria…")
        b_efeito = secondary_button("Nome do efeito…")
        b_efeito.setToolTip("Título do cartão deste equipamento na folha do artista (ex.: FIRE MACHINE).")
        barra.addWidget(b_stock)
        barra.addWidget(b_ind)
        barra.addWidget(b_efeito)
        barra.addStretch(1)
        lay.addLayout(barra)
        lay.addWidget(estilo.texto_secundario(
            "«Stock» é o número de unidades que a empresa tem. Unidades em manutenção ou avariadas deixam de "
            "contar como disponíveis até serem marcadas como resolvidas."))
        divisor = QSplitter(Qt.Vertical)
        self.tab_equip = tabela(["Equipamento", "Categoria", "Nome do efeito (cartão)", "Stock",
                                 "Indisponíveis hoje", "Operacionais hoje"])
        divisor.addWidget(self.tab_equip)
        baixo = QWidget()
        bl = QVBoxLayout(baixo)
        bl.setContentsMargins(0, 6, 0, 0)
        cab = QHBoxLayout()
        cab.addWidget(section_label("MANUTENÇÕES E AVARIAS"))
        cab.addStretch(1)
        self.ver_resolvidas = QCheckBox("Mostrar resolvidas")
        b_res = secondary_button("Marcar como resolvido")
        b_del = danger_button("Eliminar registo")
        cab.addWidget(self.ver_resolvidas)
        cab.addWidget(b_res)
        cab.addWidget(b_del)
        bl.addLayout(cab)
        self.tab_ind = tabela(["Equipamento", "Unid.", "Estado", "Motivo", "Desde", "Até", "Situação"], esticar=3)
        bl.addWidget(self.tab_ind)
        divisor.addWidget(baixo)
        lay.addWidget(divisor, 1)
        b_stock.clicked.connect(self._definir_stock)
        b_efeito.clicked.connect(self._definir_efeito)
        self.tab_equip.cellDoubleClicked.connect(lambda *_: self._definir_stock())
        b_ind.clicked.connect(self._nova_indisponibilidade)
        b_res.clicked.connect(self._resolver)
        b_del.clicked.connect(self._eliminar_indisponibilidade)
        self.ver_resolvidas.toggled.connect(self._carregar_equipamento)
        return w

    def _carregar_equipamento(self) -> None:
        hoje = date.today()
        anterior = estilo.dado_selecionado(self.tab_equip)
        t = self.tab_equip
        t.setRowCount(0)
        efeitos = {e["id"]: e["grupo_efeito"] for e in stock.listar_equipamento()}
        for d in stock.disponibilidade(hoje, hoje):
            linha = t.rowCount()
            t.insertRow(linha)
            efeito = efeitos.get(d.equipment_id) or ""
            t.setItem(linha, 0, celula(d.nome, d.equipment_id))
            t.setItem(linha, 1, celula(d.categoria))
            t.setItem(linha, 2, celula(efeito or f"({d.categoria})" if (efeito or d.categoria) else "",
                                       dica="Sem nome próprio usa-se a categoria." if not efeito else ""))
            t.setItem(linha, 3, celula("por definir" if d.sem_stock_definido else str(d.stock_total), direita=True,
                                       fundo=estilo.FUNDO_AVISO if d.sem_stock_definido else None))
            t.setItem(linha, 4, celula(str(d.indisponivel) if d.indisponivel else "", direita=True,
                                       fundo=estilo.FUNDO_AVISO if d.indisponivel else None))
            t.setItem(linha, 5, celula("" if d.sem_stock_definido else str(d.utilizavel), direita=True, negrito=True))
            if d.equipment_id == anterior:
                t.selectRow(linha)
        t2 = self.tab_ind
        t2.setRowCount(0)
        for r in stock.listar_indisponibilidades(apenas_abertas=not self.ver_resolvidas.isChecked()):
            linha = t2.rowCount()
            t2.insertRow(linha)
            t2.setItem(linha, 0, celula(r["equipamento"], r["id"]))
            t2.setItem(linha, 1, celula(str(r["quantidade"]), direita=True))
            t2.setItem(linha, 2, celula(stock.ESTADOS_INDISPONIVEL.get(r["estado"], r["estado"])))
            t2.setItem(linha, 3, celula(r["motivo"]))
            t2.setItem(linha, 4, celula(estilo.data_curta(r["data_inicio"])))
            t2.setItem(linha, 5, celula(estilo.data_curta(r["data_fim"]) if r["data_fim"] else "em aberto"))
            t2.setItem(linha, 6, celula("Resolvido" if r["resolvido"] else "Em curso",
                                        fundo=None if r["resolvido"] else estilo.FUNDO_AVISO))

    def _definir_stock(self) -> None:
        eq_id = estilo.dado_selecionado(self.tab_equip)
        if eq_id is None:
            avisar(self, "Stock", "Selecione primeiro um equipamento na tabela.")
            return
        eq = next(e for e in stock.listar_equipamento() if e["id"] == eq_id)
        valor, ok = QInputDialog.getInt(self, "Definir stock", f"Quantas unidades de «{eq['nome']}» tem a empresa?",
                                        int(eq["stock_total"] or 0), 0, 99999)
        if ok:
            stock.definir_stock_total(eq_id, valor)
            self._depois_de_alterar()

    def _definir_efeito(self) -> None:
        eq_id = estilo.dado_selecionado(self.tab_equip)
        if eq_id is None:
            avisar(self, "Nome do efeito", "Selecione primeiro um equipamento na tabela.")
            return
        eq = next(e for e in stock.listar_equipamento() if e["id"] == eq_id)
        texto, ok = QInputDialog.getText(
            self, "Nome do efeito",
            f"Título do cartão de «{eq['nome']}» na folha do artista\n(ex.: FIRE MACHINE, CO2 JET, STADIUM SHOT). "
            "Vazio = usar a categoria.", text=eq["grupo_efeito"] or "")
        if ok:
            stock.definir_grupo_efeito(eq_id, texto)
            self._depois_de_alterar()

    def _nova_indisponibilidade(self) -> None:
        equipamentos = stock.listar_equipamento()
        if not equipamentos:
            avisar(self, "Stock", "Ainda não há equipamentos no catálogo.")
            return
        dlg = _DialogoIndisponivel(equipamentos, estilo.dado_selecionado(self.tab_equip), self)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            stock.registar_indisponibilidade(
                dlg.equipamento.currentData(), dlg.quantidade.value(), dlg.estado.currentData(), dlg.motivo.text(),
                estilo.ler_data(dlg.inicio), estilo.ler_data(dlg.fim) if dlg.tem_fim.isChecked() else None)
        except ValueError as exc:
            erro(self, "Não foi possível guardar", str(exc))
            return
        self._depois_de_alterar()

    def _resolver(self) -> None:
        reg = estilo.dado_selecionado(self.tab_ind)
        if reg is None:
            avisar(self, "Manutenção", "Selecione um registo na lista de manutenções e avarias.")
            return
        stock.resolver_indisponibilidade(reg)
        self._depois_de_alterar()

    def _eliminar_indisponibilidade(self) -> None:
        reg = estilo.dado_selecionado(self.tab_ind)
        if reg is None:
            avisar(self, "Manutenção", "Selecione um registo na lista de manutenções e avarias.")
            return
        if confirmar(self, "Eliminar registo", "Eliminar este registo de manutenção/avaria? Não pode ser desfeito."):
            stock.eliminar_indisponibilidade(reg)
            self._depois_de_alterar()

    # ------------------------------------------------------------------
    # Consumíveis
    # ------------------------------------------------------------------
    def _construir_consumiveis(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 12, 4, 4)
        barra = QHBoxLayout()
        b_ent = primary_button("+ Entrada…")
        b_sai = secondary_button("− Saída…")
        b_ace = secondary_button("Acerto de inventário…")
        b_min = secondary_button("Definir mínimo…")
        b_maq = secondary_button("Associar a máquina…")
        b_maq.setToolTip("Na distribuição, o consumível aparece no mesmo cartão da máquina a que está associado.")
        for b in (b_ent, b_sai, b_ace, b_min, b_maq):
            barra.addWidget(b)
        barra.addStretch(1)
        lay.addLayout(barra)
        divisor = QSplitter(Qt.Vertical)
        self.tab_cons = tabela(["Consumível", "Máquina associada", "Unid.", "Em stock", "Mínimo", "Para eventos",
                                "Depois dos eventos", "Situação"])
        divisor.addWidget(self.tab_cons)
        baixo = QWidget()
        bl = QVBoxLayout(baixo)
        bl.setContentsMargins(0, 6, 0, 0)
        linha_evento = QHBoxLayout()
        linha_evento.addWidget(section_label("SAÍDA POR EVENTO"))
        self.combo_evento = QComboBox()
        self.combo_evento.setMinimumWidth(360)
        self.b_saida_evento = primary_button("Dar saída dos consumíveis")
        self.b_anular_evento = secondary_button("Anular saída")
        linha_evento.addWidget(self.combo_evento, 1)
        linha_evento.addWidget(self.b_saida_evento)
        linha_evento.addWidget(self.b_anular_evento)
        bl.addLayout(linha_evento)
        cab = QHBoxLayout()
        self.rotulo_mov = section_label("MOVIMENTOS")
        cab.addWidget(self.rotulo_mov)
        cab.addStretch(1)
        self.todos_mov = QCheckBox("De todos os consumíveis")
        b_del = danger_button("Eliminar movimento")
        cab.addWidget(self.todos_mov)
        cab.addWidget(b_del)
        bl.addLayout(cab)
        self.tab_mov = tabela(["Data", "Consumível", "Tipo", "Quantidade", "Evento", "Nota"], esticar=5)
        bl.addWidget(self.tab_mov)
        divisor.addWidget(baixo)
        divisor.setStretchFactor(0, 3)
        divisor.setStretchFactor(1, 2)
        lay.addWidget(divisor, 1)
        b_ent.clicked.connect(lambda: self._movimento("entrada"))
        b_sai.clicked.connect(lambda: self._movimento("saida"))
        b_ace.clicked.connect(lambda: self._movimento("acerto"))
        b_min.clicked.connect(self._definir_minimo)
        b_maq.clicked.connect(self._associar_maquina)
        b_del.clicked.connect(self._eliminar_movimento)
        self.tab_cons.itemSelectionChanged.connect(self._carregar_movimentos)
        self.todos_mov.toggled.connect(self._carregar_movimentos)
        self.combo_evento.currentIndexChanged.connect(self._atualizar_botoes_evento)
        self.b_saida_evento.clicked.connect(self._saida_evento)
        self.b_anular_evento.clicked.connect(self._anular_evento)
        return w

    def _carregar_consumiveis(self) -> None:
        self._cons = stock.stock_consumiveis()
        anterior = estilo.dado_selecionado(self.tab_cons)
        t = self.tab_cons
        t.setRowCount(0)
        for s in self._cons:
            linha = t.rowCount()
            t.insertRow(linha)
            if s.insuficiente:
                situacao, fundo = f"Comprar {formatar_qtd(-s.apos_previsto)}", estilo.FUNDO_ERRO
            elif s.abaixo_do_minimo:
                situacao, fundo = "Abaixo do mínimo", estilo.FUNDO_AVISO
            else:
                situacao, fundo = "OK", None
            t.setItem(linha, 0, celula(s.nome, s.consumable_id, dica=s.referencia))
            t.setItem(linha, 1, celula(s.maquina or "—"))
            t.setItem(linha, 2, celula(s.unidade))
            t.setItem(linha, 3, celula(formatar_qtd(s.stock_atual), direita=True, negrito=True))
            t.setItem(linha, 4, celula(formatar_qtd(s.stock_minimo) if s.stock_minimo else "", direita=True))
            t.setItem(linha, 5, celula(formatar_qtd(s.previsto) if s.previsto else "", direita=True,
                                       dica="Soma dos orçamentos ativos por realizar, ainda sem saída de stock."))
            t.setItem(linha, 6, celula(formatar_qtd(s.apos_previsto) if s.previsto else "", direita=True))
            t.setItem(linha, 7, celula(situacao, fundo=fundo))
            if s.consumable_id == anterior:
                t.selectRow(linha)
        if t.currentRow() < 0 and t.rowCount():
            t.selectRow(0)
        atual = self.combo_evento.currentData()
        self.combo_evento.blockSignals(True)
        self.combo_evento.clear()
        for o in stock.orcamentos_para_saida():
            marca = " ✓ saída feita" if o["com_saida"] else ""
            self.combo_evento.addItem(
                f"{o['numero']} · {o['projeto_nome'] or '(sem nome)'} · {estilo.periodo(o['data_inicial'], o['data_final'])}{marca}",
                (o["id"], bool(o["com_saida"])))
        for i in range(self.combo_evento.count()):
            if atual and self.combo_evento.itemData(i)[0] == atual[0]:
                self.combo_evento.setCurrentIndex(i)
        self.combo_evento.blockSignals(False)
        self._atualizar_botoes_evento()
        self._carregar_movimentos()

    def _atualizar_botoes_evento(self) -> None:
        dado = self.combo_evento.currentData()
        self.b_saida_evento.setEnabled(bool(dado) and not dado[1])
        self.b_anular_evento.setEnabled(bool(dado) and dado[1])

    def _consumivel_selecionado(self) -> stock.StockConsumivel | None:
        cid = estilo.dado_selecionado(self.tab_cons)
        return next((s for s in getattr(self, "_cons", []) if s.consumable_id == cid), None)

    def _carregar_movimentos(self) -> None:
        item = self._consumivel_selecionado()
        todos = self.todos_mov.isChecked() or item is None
        self.rotulo_mov.setText("MOVIMENTOS" if todos else f"MOVIMENTOS DE {item.nome.upper()}")
        t = self.tab_mov
        t.setRowCount(0)
        for m in stock.listar_movimentos(None if todos else item.consumable_id):
            linha = t.rowCount()
            t.insertRow(linha)
            q = Decimal(str(m["quantidade"]))
            t.setItem(linha, 0, celula(estilo.data_curta(m["data"]), m["id"]))
            t.setItem(linha, 1, celula(m["consumivel"]))
            t.setItem(linha, 2, celula(stock.TIPOS_MOVIMENTO.get(m["tipo"], m["tipo"])))
            t.setItem(linha, 3, celula(("+" if q > 0 else "") + formatar_qtd(q), direita=True))
            t.setItem(linha, 4, celula(m["orcamento"] or ""))
            t.setItem(linha, 5, celula(m["nota"]))

    def _movimento(self, tipo: str) -> None:
        item = self._consumivel_selecionado()
        if item is None:
            avisar(self, "Consumíveis", "Selecione primeiro um consumível na tabela.")
            return
        dlg = _DialogoMovimento(tipo, item, self)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            stock.registar_movimento(item.consumable_id, tipo, Decimal(str(dlg.quantidade.value())),
                                     dlg.nota.text(), estilo.ler_data(dlg.data))
        except ValueError as exc:
            erro(self, "Não foi possível guardar", str(exc))
            return
        self._depois_de_alterar()

    def _definir_minimo(self) -> None:
        item = self._consumivel_selecionado()
        if item is None:
            avisar(self, "Consumíveis", "Selecione primeiro um consumível na tabela.")
            return
        valor, ok = QInputDialog.getDouble(self, "Stock mínimo",
                                           f"Avisar quando «{item.nome}» ficar abaixo de:",
                                           float(item.stock_minimo), 0, 999999, 2)
        if ok:
            stock.definir_stock_minimo(item.consumable_id, Decimal(str(valor)))
            self._depois_de_alterar()

    def _associar_maquina(self) -> None:
        item = self._consumivel_selecionado()
        if item is None:
            avisar(self, "Consumíveis", "Selecione primeiro um consumível na tabela.")
            return
        equipamentos = stock.listar_equipamento()
        opcoes = ["(nenhuma)"] + [e["nome"] for e in equipamentos]
        atual = next((i + 1 for i, e in enumerate(equipamentos) if e["id"] == item.equipment_id), 0)
        escolha, ok = QInputDialog.getItem(
            self, "Associar a máquina",
            f"«{item.nome}» é usado em que máquina?\nNa distribuição aparece no cartão dessa máquina.",
            opcoes, atual, False)
        if not ok:
            return
        indice = opcoes.index(escolha)
        stock.associar_consumivel(item.consumable_id, equipamentos[indice - 1]["id"] if indice else None)
        self._depois_de_alterar()

    def _eliminar_movimento(self) -> None:
        mov = estilo.dado_selecionado(self.tab_mov)
        if mov is None:
            avisar(self, "Consumíveis", "Selecione um movimento na lista.")
            return
        if confirmar(self, "Eliminar movimento", "Eliminar este movimento? O stock é recalculado."):
            stock.eliminar_movimento(mov)
            self._depois_de_alterar()

    def _saida_evento(self) -> None:
        dado = self.combo_evento.currentData()
        if not dado:
            return
        if not confirmar(self, "Saída por evento",
                         "Dar saída de stock de todos os consumíveis deste orçamento, com a data de hoje?"):
            return
        try:
            n = stock.dar_saida_orcamento(dado[0])
        except ValueError as exc:
            erro(self, "Saída por evento", str(exc))
            return
        informar(self, "Saída por evento", f"Foram registadas {n} saída(s) de stock.")
        self._depois_de_alterar()

    def _anular_evento(self) -> None:
        dado = self.combo_evento.currentData()
        if dado and confirmar(self, "Anular saída", "Repor em stock os consumíveis deste orçamento?"):
            stock.anular_saida_orcamento(dado[0])
            self._depois_de_alterar()

    # ------------------------------------------------------------------
    def _depois_de_alterar(self) -> None:
        self.atualizar()
        self.alterado.emit()

    def atualizar(self) -> None:
        lista = stock.conflitos()
        if lista:
            partes = [f"{c.nome}: faltam {c.em_falta} ({estilo.periodo(c.inicio, c.fim)})" for c in lista[:4]]
            mais = f" e mais {len(lista) - 4}" if len(lista) > 4 else ""
            self.aviso_conflitos.setText("Equipamento em falta — " + " · ".join(partes) + mais)
        self.aviso_conflitos.setVisible(bool(lista))
        self._carregar_disponibilidade()
        self._carregar_equipamento()
        self._carregar_consumiveis()
