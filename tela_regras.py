"""
tela_regras.py — aba "Regras": cria e edita as regras de conferência do XML e o Mapa dos Incentivos Fiscais.

Sub-abas:
  • Regras de conferência — lista de regras (criar, editar, duplicar, excluir, ativar, ordenar)
  • Mapa de incentivos    — localidade × origem × finalidade → ICMS / IPI / PIS-COFINS / II
  • Municípios            — ZFM e ALCs (os demais municípios das UFs da AOC são Amazônia Ocidental)
  • NCM com restrição     — nota 7 do mapa (sem incentivo / verificar)
  • Configuração          — finalidade padrão, origens estrangeiras, ICMS só interestadual
Nada é gravado até clicar em "Salvar alterações" (dados/regras.json).
"""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListView, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

import regras
import tema


# ------------------------------------------------------------------ widgets
class _Lista(QComboBox):
    """Lista suspensa que abre abaixo do campo e alarga até caber a maior opção."""

    def showPopup(self):
        v = self.view()
        v.setMinimumWidth(max(self.width(), v.sizeHintForColumn(0) + 40))
        super().showPopup()


def combo(itens=(), editavel=False):
    cb = _Lista()
    cb.setView(QListView())
    cb.setMaxVisibleItems(18)
    cb.setEditable(editavel)
    for it in itens:
        if isinstance(it, tuple):
            cb.addItem(it[1], it[0])
        else:
            cb.addItem(it, it)
    return cb


def _selecionar(cb: QComboBox, dado):
    i = cb.findData(dado)
    if i < 0:
        i = cb.findText(str(dado))
    if i >= 0:
        cb.setCurrentIndex(i)
    elif cb.isEditable():
        cb.setEditText(str(dado or ""))


def _item(texto="", editavel=False, checavel=None):
    it = QTableWidgetItem(str(texto))
    flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
    if editavel:
        flags |= Qt.ItemIsEditable
    if checavel is not None:
        flags |= Qt.ItemIsUserCheckable
        it.setCheckState(Qt.Checked if checavel else Qt.Unchecked)
        it.setTextAlignment(Qt.AlignCenter)
    it.setFlags(flags)
    return it


def _tabela(colunas, esticar=None):
    t = QTableWidget(0, len(colunas))
    t.setHorizontalHeaderLabels(colunas)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setAlternatingRowColors(True)
    t.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed |
                      QAbstractItemView.AnyKeyPressed)
    hh = t.horizontalHeader()
    hh.setSectionResizeMode(QHeaderView.ResizeToContents)
    if esticar is not None:
        hh.setSectionResizeMode(esticar, QHeaderView.Stretch)
    t.verticalHeader().setDefaultSectionSize(30)
    return t


def _dica(texto):
    lb = QLabel(texto)
    lb.setWordWrap(True)
    lb.setProperty("suave", True)
    lb.setStyleSheet(f"color:{tema.cor('suave')};")
    return lb


# ============================================================ diálogo regra
class _LinhaCondicao(QWidget):
    mudou = Signal()
    remover = Signal(object)

    def __init__(self, nivel, cond, primeira):
        super().__init__()
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
        self.conector = combo([("E", "E"), ("OU", "OU")])
        self.lb_se = QLabel("Se"); self.lb_se.setFixedWidth(62); self.lb_se.setAlignment(Qt.AlignCenter)
        self.conector.setFixedWidth(62)
        self.campo = combo()
        self.campo.setMinimumWidth(300)
        self.op = combo([(o, r) for o, r, _ in regras.OPERADORES])
        self.op.setMinimumWidth(170)
        self.valor = combo(editavel=True)
        self.valor.setMinimumWidth(170)
        self.valor.lineEdit().setPlaceholderText("valor (lista: separe por vírgula)")
        bt = QToolButton(); bt.setText("✕"); bt.setToolTip("Remover esta condição"); bt.setAutoRaise(True)
        bt.clicked.connect(lambda: self.remover.emit(self))
        h.addWidget(self.lb_se); h.addWidget(self.conector); h.addWidget(self.campo, 3); h.addWidget(self.op, 2)
        h.addWidget(self.valor, 2); h.addWidget(bt)
        self.definir_primeira(primeira)
        self.definir_nivel(nivel, cond.get("campo"))
        _selecionar(self.conector, str(cond.get("conector") or "E").upper())
        _selecionar(self.op, cond.get("op", "igual"))
        self._sugestoes()
        self.valor.setEditText(str(cond.get("valor", "")))
        self._habilitar_valor()
        self.campo.currentIndexChanged.connect(self._campo_mudou)
        self.op.currentIndexChanged.connect(lambda *_: (self._habilitar_valor(), self.mudou.emit()))
        self.conector.currentIndexChanged.connect(lambda *_: self.mudou.emit())
        self.valor.editTextChanged.connect(lambda *_: self.mudou.emit())

    def definir_primeira(self, primeira):
        self.primeira = primeira
        self.lb_se.setVisible(primeira); self.conector.setVisible(not primeira)

    def definir_nivel(self, nivel, manter=None):
        manter = manter or self.campo.currentData()
        self.campo.blockSignals(True); self.campo.clear()
        for cid in regras.campos_do_nivel(nivel):
            prefixo = "Nota · " if cid.startswith("nota.") else "Item · "
            self.campo.addItem(prefixo + regras.rotulo_campo(cid), cid)
        _selecionar(self.campo, manter)
        if self.campo.currentIndex() < 0:
            self.campo.setCurrentIndex(0)
        self.campo.blockSignals(False)

    def _campo_mudou(self, *_):
        txt = self.valor.currentText()
        self._sugestoes(); self.valor.setEditText(txt)
        self.mudou.emit()

    def _sugestoes(self):
        self.valor.blockSignals(True)
        self.valor.clear()
        self.valor.addItems(regras.CAMPOS.get(self.campo.currentData(), ("", "", []))[2])
        self.valor.blockSignals(False)

    def _habilitar_valor(self):
        precisa = self.op.currentData() in regras.OP_COM_VALOR
        self.valor.setEnabled(precisa)
        if not precisa:
            self.valor.setEditText("")

    def valor_dict(self):
        return {"conector": "" if self.primeira else self.conector.currentData(),
                "campo": self.campo.currentData(), "op": self.op.currentData(),
                "valor": self.valor.currentText().strip() if self.op.currentData() in regras.OP_COM_VALOR else ""}


class DialogoRegra(QDialog):
    def __init__(self, parent, regra: dict | None = None):
        super().__init__(parent)
        nova = regra is None
        self.regra = copy.deepcopy(regra) if regra else {
            "id": regras.novo_id(), "nome": "", "nivel": "item", "resultado": "erro", "ativa": True,
            "condicoes": [{"campo": "item.pedido", "op": "vazio", "valor": ""}], "acao": "", "base": "",
            "padrao": False}
        self.setWindowTitle("Nova regra" if nova else "Editar regra")
        self.resize(980, 620)
        lay = QVBoxLayout(self)

        form = QFormLayout()
        self.nome = QLineEdit(self.regra.get("nome", ""))
        self.nome.setPlaceholderText("Ex.: Pedido de compra não informado")
        self.ativa = QCheckBox("Regra ativa"); self.ativa.setChecked(self.regra.get("ativa", True))
        linha = QHBoxLayout(); linha.addWidget(self.nome, 1); linha.addWidget(self.ativa)
        form.addRow("Nome:", linha)
        self.nivel = combo([("item", "Item — confere cada item da nota"), ("nota", "Nota — confere a nota inteira")])
        _selecionar(self.nivel, self.regra.get("nivel", "item"))
        self.resultado = combo([("erro", "✖ Nota errada (erro)"), ("alerta", "⚠ Alerta (verificar)")])
        _selecionar(self.resultado, self.regra.get("resultado", "erro"))
        linha2 = QHBoxLayout(); linha2.addWidget(QLabel("Nível:")); linha2.addWidget(self.nivel, 1)
        linha2.addSpacing(16); linha2.addWidget(QLabel("Resultado:")); linha2.addWidget(self.resultado, 1)
        form.addRow(linha2)
        lay.addLayout(form)

        lay.addWidget(QLabel("<b>Condições</b> — a regra dispara quando as condições são verdadeiras:"))
        lay.addWidget(_dica("“E” vale antes de “OU”: A E B OU C E D = (A e B) ou (C e D). Em regra de item, basta um "
                            "item cumprir as condições. Para listas, separe os valores por vírgula (ex.: 6101, 6102)."))
        self.area = QWidget(); self.v_cond = QVBoxLayout(self.area); self.v_cond.setContentsMargins(0, 0, 0, 0)
        self.v_cond.setSpacing(6); self.v_cond.addStretch()
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setWidget(self.area); sc.setMinimumHeight(180)
        lay.addWidget(sc, 1)
        bt_add = QPushButton("+ Adicionar condição"); bt_add.clicked.connect(lambda: self._adicionar({}))
        h = QHBoxLayout(); h.addWidget(bt_add); h.addStretch(); lay.addLayout(h)
        self.previa = QLabel(); self.previa.setWordWrap(True)
        self.previa.setStyleSheet(f"background:{tema.cor('alternada')}; border:1px solid {tema.cor('borda_suave')};"
                                  f" border-radius:4px; padding:6px;")
        self.previa.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.previa)

        form2 = QFormLayout()
        self.acao = QPlainTextEdit(self.regra.get("acao", "")); self.acao.setFixedHeight(58)
        self.acao.setPlaceholderText("Ex.: Nota errada — solicitar carta de correção ao fornecedor informando o pedido.")
        self.base = QLineEdit(self.regra.get("base", ""))
        self.base.setPlaceholderText("Base legal ou observação (opcional)")
        form2.addRow("Ação sugerida:", self.acao); form2.addRow("Base / observação:", self.base)
        lay.addLayout(form2)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("OK")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self.linhas: list[_LinhaCondicao] = []
        for c in self.regra.get("condicoes", []) or [{}]:
            self._adicionar(c)
        self.nivel.currentIndexChanged.connect(self._nivel_mudou)
        self._previa()

    def _adicionar(self, cond):
        ln = _LinhaCondicao(self.nivel.currentData(), cond or {"op": "igual"}, not self.linhas)
        ln.mudou.connect(self._previa); ln.remover.connect(self._remover)
        self.v_cond.insertWidget(len(self.linhas), ln)
        self.linhas.append(ln)
        self._previa()

    def _remover(self, ln):
        if len(self.linhas) == 1:
            QMessageBox.information(self, "Condições", "A regra precisa de pelo menos uma condição.")
            return
        self.linhas.remove(ln); ln.deleteLater()
        for i, l in enumerate(self.linhas):
            l.definir_primeira(i == 0)
        self._previa()

    def _nivel_mudou(self, *_):
        for ln in self.linhas:
            ln.definir_nivel(self.nivel.currentData())
        self._previa()

    def _previa(self):
        conds = [ln.valor_dict() for ln in self.linhas]
        grupos = regras.grupos_condicoes(conds)
        txt = " <b>OU</b> ".join("(" + regras.descrever_condicoes(g).replace(" E ", " <b>E</b> ") + ")"
                                 if len(grupos) > 1 else regras.descrever_condicoes(g).replace(" E ", " <b>E</b> ")
                                 for g in grupos)
        quem = "algum item" if self.nivel.currentData() == "item" else "a nota"
        self.previa.setText(f"<b>Dispara quando {quem} tiver:</b> {txt}")

    def _ok(self):
        r = dict(self.regra)
        r.update(nome=self.nome.text().strip(), ativa=self.ativa.isChecked(), nivel=self.nivel.currentData(),
                 resultado=self.resultado.currentData(), condicoes=[ln.valor_dict() for ln in self.linhas],
                 acao=self.acao.toPlainText().strip(), base=self.base.text().strip())
        erros = regras.validar_regra(r)
        if erros:
            QMessageBox.warning(self, "Regra incompleta", "\n".join(erros))
            return
        self.regra = r
        self.accept()


# ================================================================ aba
class AbaRegras(QWidget):
    salvo = Signal()          # regras gravadas: o painel refaz a conferência

    COLS_REGRAS = ["Ativa", "Resultado", "Nível", "Nome", "Quando dispara", "Ação sugerida"]
    COLS_MAPA = ["Localidade", "Origem", "Finalidade", "ICMS isento", "IPI isento", "PIS/COFINS", "II isento",
                 "Observação"]
    COLS_MUN = ["Código IBGE", "Município", "UF", "Área", "Mercadoria", "Observação"]
    COLS_NCM = ["Prefixo NCM", "Descrição", "Sem isenção ICMS", "Sem isenção IPI", "Efeito", "Observação"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._carregando = False
        self._sujo = False
        self.dados = copy.deepcopy(regras.carregar())
        lay = QVBoxLayout(self)
        lay.addWidget(_dica("A conferência lê o XML de cada nota e aplica estas regras. “Nota errada” aparece em vermelho "
                            "no painel, com a ação sugerida (ex.: solicitar carta de correção); “Alerta” pede verificação. "
                            "O mapa dos incentivos (ZFM, ALC e AOC) decide o que é isento conforme a localidade do "
                            "destinatário, a origem da mercadoria e a finalidade da entrada."))
        self.sub = QTabWidget()
        self.sub.addTab(self._aba_regras(), "Regras de conferência")
        self.sub.addTab(self._aba_mapa(), "Mapa de incentivos")
        self.sub.addTab(self._aba_municipios(), "Municípios")
        self.sub.addTab(self._aba_ncm(), "NCM com restrição")
        self.sub.addTab(self._aba_config(), "Configuração")
        lay.addWidget(self.sub, 1)

        barra = QHBoxLayout()
        self.lb_estado = QLabel(); self.lb_estado.setWordWrap(True)
        b_imp = QPushButton("Importar…"); b_imp.clicked.connect(self._importar)
        b_imp.setToolTip("Carrega regras de um arquivo .json (ex.: exportado por outro colega)")
        b_exp = QPushButton("Exportar…"); b_exp.clicked.connect(self._exportar)
        b_exp.setToolTip("Salva as regras atuais num arquivo .json para compartilhar")
        b_pad = QPushButton("Restaurar padrão…"); b_pad.clicked.connect(self._restaurar)
        self.bt_descartar = QPushButton("Descartar"); self.bt_descartar.clicked.connect(self.descartar)
        self.bt_salvar = QPushButton("Salvar alterações"); self.bt_salvar.setObjectName("primario")
        self.bt_salvar.clicked.connect(self.salvar)
        barra.addWidget(self.lb_estado, 1)
        for b in (b_imp, b_exp, b_pad, self.bt_descartar, self.bt_salvar):
            barra.addWidget(b)
        lay.addLayout(barra)
        self._preencher_tudo()

    # ------------------------------------------------------------ sub-abas
    def _aba_regras(self):
        w = QWidget(); lay = QVBoxLayout(w)
        self.t_regras = _tabela(self.COLS_REGRAS, esticar=4)
        self.t_regras.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t_regras.horizontalHeader().setSectionResizeMode(3, QHeaderView.Interactive)
        self.t_regras.setColumnWidth(3, 300)
        self.t_regras.horizontalHeader().setSectionResizeMode(5, QHeaderView.Interactive)
        self.t_regras.setColumnWidth(5, 340)
        self.t_regras.setWordWrap(True)
        self.t_regras.horizontalHeader().sectionResized.connect(lambda *_: self._ajustar_alturas())
        self.t_regras.itemChanged.connect(self._ativa_mudou)
        self.t_regras.cellDoubleClicked.connect(lambda *_: self._editar())
        lay.addWidget(self.t_regras, 1)
        bts = QHBoxLayout()
        self.bt_nova_regra = QPushButton("+ Nova regra"); self.bt_nova_regra.setObjectName("primario")
        self.bt_nova_regra.clicked.connect(self._nova)
        b_ed = QPushButton("Editar"); b_ed.clicked.connect(self._editar)
        b_dup = QPushButton("Duplicar"); b_dup.clicked.connect(self._duplicar)
        b_exc = QPushButton("Excluir"); b_exc.setObjectName("perigo"); b_exc.clicked.connect(self._excluir)
        b_sob = QPushButton("▲"); b_sob.setToolTip("Subir (a ordem é a das ocorrências no painel)")
        b_sob.clicked.connect(lambda: self._mover(-1))
        b_des = QPushButton("▼"); b_des.setToolTip("Descer"); b_des.clicked.connect(lambda: self._mover(1))
        for b in (self.bt_nova_regra, b_ed, b_dup, b_exc, b_sob, b_des):
            bts.addWidget(b)
        bts.addStretch()
        lay.addLayout(bts)
        return w

    def _aba_mapa(self):
        w = QWidget(); lay = QVBoxLayout(w)
        lay.addWidget(_dica("Mapa dos Incentivos Fiscais (ZFM, ALC e AOC) — SUFRAMA. Regra geral: o destinatário precisa "
                            "estar com a inscrição ativa no CADSUF. “Nacional” e “Estrangeira” seguem a origem do item no "
                            "XML (configurável na aba Configuração). Marque o que é isento em cada combinação."))
        self.t_mapa = _tabela(self.COLS_MAPA, esticar=7)
        self.t_mapa.itemChanged.connect(self._sujar)
        lay.addWidget(self.t_mapa, 1)
        return w

    def _aba_municipios(self):
        w = QWidget(); lay = QVBoxLayout(w)
        lay.addWidget(_dica("Municípios da Zona Franca de Manaus e das Áreas de Livre Comércio. O destinatário é localizado "
                            "pelo código IBGE (ou pelo nome + UF). “Mercadoria” restringe o município a mercadoria "
                            "nacional ou estrangeira (ex.: Itacoatiara só para estrangeira)."))
        self.t_mun = _tabela(self.COLS_MUN, esticar=5)
        self.t_mun.itemChanged.connect(self._sujar)
        lay.addWidget(self.t_mun, 1)
        h = QHBoxLayout()
        b_add = QPushButton("+ Adicionar município"); b_add.clicked.connect(lambda: self._add_mun({}))
        b_rem = QPushButton("Remover"); b_rem.setObjectName("perigo"); b_rem.clicked.connect(lambda: self._remover(self.t_mun))
        h.addWidget(b_add); h.addWidget(b_rem); h.addSpacing(20)
        h.addWidget(QLabel("UFs da Amazônia Ocidental (demais municípios):"))
        self.ufs_aoc = QLineEdit(); self.ufs_aoc.setMaximumWidth(200); self.ufs_aoc.textEdited.connect(self._sujar)
        h.addWidget(self.ufs_aoc); h.addStretch()
        lay.addLayout(h)
        return w

    def _aba_ncm(self):
        w = QWidget(); lay = QVBoxLayout(w)
        lay.addWidget(_dica("Nota 7 do mapa — produtos que não usufruem dos incentivos. O prefixo casa com o começo do NCM "
                            "(ex.: 2208 pega 22083020). “Sem incentivo” tira a isenção marcada no mapa; “Verificar” mantém "
                            "a isenção e só gera alerta (ex.: perfumaria para consumo interno)."))
        self.t_ncm = _tabela(self.COLS_NCM, esticar=5)
        self.t_ncm.itemChanged.connect(self._sujar)
        lay.addWidget(self.t_ncm, 1)
        h = QHBoxLayout()
        b_add = QPushButton("+ Adicionar NCM"); b_add.clicked.connect(lambda: self._add_ncm({}))
        b_rem = QPushButton("Remover"); b_rem.setObjectName("perigo"); b_rem.clicked.connect(lambda: self._remover(self.t_ncm))
        h.addWidget(b_add); h.addWidget(b_rem); h.addStretch()
        lay.addLayout(h)
        return w

    def _aba_config(self):
        w = QWidget(); lay = QVBoxLayout(w)
        f = QFormLayout()
        self.cfg_fin = combo(regras.FINALIDADES); self.cfg_fin.currentIndexChanged.connect(self._sujar)
        f.addRow("Finalidade padrão da entrada:", self.cfg_fin)
        f.addRow("", _dica("Usada quando a empresa não tem finalidade no cadastro (aba Empresas) e a nota não foi "
                           "ajustada no painel. Ex.: comércio = Comercialização; geração de energia = Uso e consumo."))
        self.cfg_orig = QLineEdit(); self.cfg_orig.textEdited.connect(self._sujar); self.cfg_orig.setMaximumWidth(220)
        f.addRow("Origens tratadas como estrangeira:", self.cfg_orig)
        f.addRow("", _dica("Códigos do campo “orig” do ICMS. Padrão 1, 2, 6, 7 (estrangeira). 0, 3, 4, 5 e 8 são nacional."))
        self.cfg_inter = QCheckBox("Isenção do ICMS só em operação interestadual (Conv. ICM 65/88 e Conv. ICMS 52/92)")
        self.cfg_inter.toggled.connect(self._sujar)
        f.addRow("ICMS:", self.cfg_inter)
        lay.addLayout(f)
        lay.addStretch()
        return w

    # ------------------------------------------------------------ preencher
    def _preencher_tudo(self):
        self._carregando = True
        self._preencher_regras()
        self._preencher_mapa()
        self.t_mun.setRowCount(0)
        for m in self.dados["municipios"]:
            self._add_mun(m)
        self.t_ncm.setRowCount(0)
        for n in self.dados["ncm_restricao"]:
            self._add_ncm(n)
        cfg = self.dados["config"]
        self.ufs_aoc.setText(cfg.get("ufs_aoc", ""))
        _selecionar(self.cfg_fin, cfg.get("finalidade_padrao"))
        self.cfg_orig.setText(cfg.get("origens_estrangeiras", ""))
        self.cfg_inter.setChecked(bool(cfg.get("icms_so_interestadual", True)))
        self._carregando = False
        self._definir_sujo(False)

    def _preencher_regras(self, selecionar=None):
        carregando = self._carregando
        self._carregando = True
        t = self.t_regras
        t.setRowCount(0)
        for r in self.dados["regras"]:
            i = t.rowCount(); t.insertRow(i)
            erro = r.get("resultado") == "erro"
            res = _item(regras.RESULTADOS.get(r.get("resultado"), ""))
            res.setForeground(QColor(tema.cor("erro") if erro else tema.cor("laranja")))
            f = res.font(); f.setBold(True); res.setFont(f)
            nome = _item(r.get("nome", "") + ("" if r.get("padrao") else "  ✎"))
            nome.setToolTip("Regra padrão" if r.get("padrao") else "Regra criada pela equipe")
            desc = _item(regras.descrever_condicoes(r.get("condicoes", [])))
            desc.setToolTip(desc.text())
            acao = _item(r.get("acao", "")); acao.setToolTip(r.get("acao", "") + (f"\n\n{r['base']}" if r.get("base") else ""))
            for c, it in enumerate([_item("", checavel=r.get("ativa", True)), res,
                                    _item(regras.NIVEIS.get(r.get("nivel"), "")), nome, desc, acao]):
                if not r.get("ativa", True) and c:
                    it.setForeground(QColor(tema.cor("desabilitado")))
                t.setItem(i, c, it)
            t.item(i, 0).setData(Qt.UserRole, r.get("id"))
        self._ajustar_alturas()
        if selecionar is not None and 0 <= selecionar < t.rowCount():
            t.selectRow(selecionar)
        self._carregando = carregando

    def _ajustar_alturas(self):
        """Altura das linhas pelo texto quebrado (refeita quando a coluna muda de largura)."""
        def ajustar():
            self.t_regras.resizeRowsToContents()
            for i in range(self.t_regras.rowCount()):
                self.t_regras.setRowHeight(i, self.t_regras.rowHeight(i) + 8)
        QTimer.singleShot(0, ajustar)

    def showEvent(self, ev):
        super().showEvent(ev)
        self._ajustar_alturas()

    def _preencher_mapa(self):
        t = self.t_mapa
        t.setRowCount(0)
        ordem_loc = {k: i for i, k in enumerate(regras.LOCALIDADES)}
        ordem_fin = {k: i for i, k in enumerate(regras.FINALIDADES)}
        linhas = sorted(self.dados["mapa"], key=lambda m: (ordem_loc.get(m.get("localidade"), 9),
                                                          0 if m.get("origem") == "Nacional" else 1,
                                                          ordem_fin.get(m.get("finalidade"), 9)))
        anterior = None
        for m in linhas:
            i = t.rowCount(); t.insertRow(i)
            loc = _item(f"{m['localidade']} — {regras.NOMES_LOCALIDADE.get(m['localidade'], '')}")
            loc.setData(Qt.UserRole, m["localidade"])
            if (m["localidade"], m["origem"]) != anterior:
                f = loc.font(); f.setBold(True); loc.setFont(f)
            anterior = (m["localidade"], m["origem"])
            t.setItem(i, 0, loc)
            t.setItem(i, 1, _item(m["origem"]))
            t.setItem(i, 2, _item(m["finalidade"]))
            t.setItem(i, 3, _item("", checavel=bool(m.get("icms"))))
            t.setItem(i, 4, _item("", checavel=bool(m.get("ipi"))))
            cb = combo(regras.PIS_COFINS); _selecionar(cb, m.get("pis_cofins", "Não"))
            cb.currentIndexChanged.connect(self._sujar)
            t.setCellWidget(i, 5, cb)
            t.setItem(i, 6, _item("", checavel=bool(m.get("ii"))))
            t.setItem(i, 7, _item(m.get("obs", ""), editavel=True))

    def _add_mun(self, m):
        carregando = self._carregando
        self._carregando = True
        t = self.t_mun
        i = t.rowCount(); t.insertRow(i)
        t.setItem(i, 0, _item(m.get("cMun", ""), True))
        t.setItem(i, 1, _item(m.get("municipio", ""), True))
        t.setItem(i, 2, _item(m.get("uf", ""), True))
        cb = combo(regras.LOCALIDADES[:2]); _selecionar(cb, m.get("area", "ALC")); cb.currentIndexChanged.connect(self._sujar)
        t.setCellWidget(i, 3, cb)
        cb2 = combo(regras.MERCADORIA_MUNICIPIO); _selecionar(cb2, m.get("mercadoria", "Ambas"))
        cb2.currentIndexChanged.connect(self._sujar)
        t.setCellWidget(i, 4, cb2)
        t.setItem(i, 5, _item(m.get("obs", ""), True))
        self._carregando = carregando
        if not m:
            self._sujar(); t.selectRow(i); t.editItem(t.item(i, 0))

    def _add_ncm(self, n):
        carregando = self._carregando
        self._carregando = True
        t = self.t_ncm
        i = t.rowCount(); t.insertRow(i)
        t.setItem(i, 0, _item(n.get("prefixo", ""), True))
        t.setItem(i, 1, _item(n.get("descricao", ""), True))
        t.setItem(i, 2, _item("", checavel=bool(n.get("sem_icms", True))))
        t.setItem(i, 3, _item("", checavel=bool(n.get("sem_ipi", True))))
        cb = combo(regras.EFEITOS_NCM); _selecionar(cb, n.get("efeito", "Sem incentivo"))
        cb.currentIndexChanged.connect(self._sujar)
        t.setCellWidget(i, 4, cb)
        t.setItem(i, 5, _item(n.get("obs", ""), True))
        self._carregando = carregando
        if not n:
            self._sujar(); t.selectRow(i); t.editItem(t.item(i, 0))

    def _remover(self, t):
        r = t.currentRow()
        if r >= 0:
            t.removeRow(r); self._sujar()

    # ------------------------------------------------------------ regras
    def _linha_regra(self):
        r = self.t_regras.currentRow()
        if r < 0:
            QMessageBox.information(self, "Regras", "Selecione uma regra na lista.")
        return r

    def _nova(self):
        dlg = DialogoRegra(self)
        if dlg.exec():
            self.dados["regras"].append(dlg.regra)
            self._preencher_regras(len(self.dados["regras"]) - 1); self._sujar()

    def _editar(self):
        r = self._linha_regra()
        if r < 0:
            return
        dlg = DialogoRegra(self, self.dados["regras"][r])
        if dlg.exec():
            self.dados["regras"][r] = dlg.regra
            self._preencher_regras(r); self._sujar()

    def _duplicar(self):
        r = self._linha_regra()
        if r < 0:
            return
        nova = copy.deepcopy(self.dados["regras"][r])
        nova.update(id=regras.novo_id(), nome=nova.get("nome", "") + " (cópia)", padrao=False)
        self.dados["regras"].insert(r + 1, nova)
        self._preencher_regras(r + 1); self._sujar()

    def _excluir(self):
        r = self._linha_regra()
        if r < 0:
            return
        reg = self.dados["regras"][r]
        extra = "\n\nÉ uma regra padrão: para só deixar de usar, desmarque “Ativa”." if reg.get("padrao") else ""
        if QMessageBox.question(self, "Excluir regra", f"Excluir a regra “{reg.get('nome')}”?{extra}") != QMessageBox.Yes:
            return
        del self.dados["regras"][r]
        self._preencher_regras(min(r, len(self.dados["regras"]) - 1)); self._sujar()

    def _mover(self, passo):
        r = self.t_regras.currentRow()
        n = r + passo
        if r < 0 or not 0 <= n < len(self.dados["regras"]):
            return
        lst = self.dados["regras"]
        lst[r], lst[n] = lst[n], lst[r]
        self._preencher_regras(n); self._sujar()

    def _ativa_mudou(self, it):
        if self._carregando or it.column() != 0:
            return
        rid = it.data(Qt.UserRole)
        for r in self.dados["regras"]:
            if r.get("id") == rid:
                r["ativa"] = it.checkState() == Qt.Checked
        linha = it.row()
        self._sujar()
        QTimer.singleShot(0, lambda: self._preencher_regras(linha))     # redesenha fora do sinal da tabela

    # ------------------------------------------------------------ coletar
    def _coletar(self) -> list[str]:
        """Lê as tabelas para self.dados. Devolve avisos de linhas ignoradas."""
        avisos = []
        mapa = []
        t = self.t_mapa
        for i in range(t.rowCount()):
            mapa.append({"localidade": t.item(i, 0).data(Qt.UserRole), "origem": t.item(i, 1).text(),
                         "finalidade": t.item(i, 2).text(), "icms": t.item(i, 3).checkState() == Qt.Checked,
                         "ipi": t.item(i, 4).checkState() == Qt.Checked, "pis_cofins": t.cellWidget(i, 5).currentData(),
                         "ii": t.item(i, 6).checkState() == Qt.Checked, "obs": t.item(i, 7).text().strip()})
        self.dados["mapa"] = mapa

        mun = []
        t = self.t_mun
        for i in range(t.rowCount()):
            cod, nome, uf = (t.item(i, c).text().strip() for c in (0, 1, 2))
            if not cod and not nome:
                avisos.append(f"Município na linha {i + 1} sem código e sem nome — ignorado.")
                continue
            mun.append({"cMun": "".join(ch for ch in cod if ch.isdigit()), "municipio": nome, "uf": uf.upper(),
                        "area": t.cellWidget(i, 3).currentData(), "mercadoria": t.cellWidget(i, 4).currentData(),
                        "obs": t.item(i, 5).text().strip()})
        self.dados["municipios"] = mun

        ncm = []
        t = self.t_ncm
        for i in range(t.rowCount()):
            pref = "".join(ch for ch in t.item(i, 0).text() if ch.isdigit())
            if not pref:
                avisos.append(f"NCM na linha {i + 1} sem prefixo numérico — ignorado.")
                continue
            ncm.append({"prefixo": pref, "descricao": t.item(i, 1).text().strip(),
                        "sem_icms": t.item(i, 2).checkState() == Qt.Checked,
                        "sem_ipi": t.item(i, 3).checkState() == Qt.Checked,
                        "efeito": t.cellWidget(i, 4).currentData(), "obs": t.item(i, 5).text().strip()})
        self.dados["ncm_restricao"] = ncm

        self.dados["config"].update(finalidade_padrao=self.cfg_fin.currentData(),
                                    origens_estrangeiras=self.cfg_orig.text().strip(),
                                    ufs_aoc=self.ufs_aoc.text().strip().upper(),
                                    icms_so_interestadual=self.cfg_inter.isChecked())
        return avisos

    # ------------------------------------------------------------ estado
    def _sujar(self, *_):
        if not self._carregando:
            self._definir_sujo(True)

    def _definir_sujo(self, sujo):
        self._sujo = sujo
        self.bt_salvar.setEnabled(sujo); self.bt_descartar.setEnabled(sujo)
        if sujo:
            self.lb_estado.setText("● Alterações não salvas")
            self.lb_estado.setStyleSheet(f"color:{tema.cor('laranja')}; font-weight:600;")
        else:
            self.lb_estado.setText(f"Salvo em {regras.ARQ_REGRAS}" if regras.ARQ_REGRAS.is_file()
                                   else "Usando as regras padrão (ainda não salvas)")
            self.lb_estado.setStyleSheet(f"color:{tema.cor('suave')};")

    def tem_alteracoes(self) -> bool:
        return self._sujo

    def salvar(self) -> bool:
        avisos = self._coletar()
        if avisos and QMessageBox.question(self, "Salvar regras", "\n".join(avisos) + "\n\nSalvar mesmo assim?") \
                != QMessageBox.Yes:
            return False
        try:
            regras.salvar(self.dados)
        except OSError as e:
            QMessageBox.warning(self, "Salvar regras", f"Não foi possível gravar {regras.ARQ_REGRAS}:\n{e}")
            return False
        self.dados = copy.deepcopy(regras.carregar())
        self._preencher_tudo()
        self.salvo.emit()
        return True

    def descartar(self):
        self.dados = copy.deepcopy(regras.carregar())
        self._preencher_tudo()

    def _restaurar(self):
        caixa = QMessageBox(self)
        caixa.setWindowTitle("Restaurar padrão")
        caixa.setIcon(QMessageBox.Question)
        caixa.setText("O que você quer restaurar?<br><br><b>Regras padrão</b>: volta as regras que vêm com o app "
                      "(as criadas pela equipe continuam).<br><b>Tudo</b>: regras, mapa, municípios, NCM e configuração "
                      "voltam ao padrão (as regras criadas pela equipe são apagadas).<br><br>Nada é gravado até "
                      "clicar em “Salvar alterações”.")
        b_reg = caixa.addButton("Regras padrão", QMessageBox.AcceptRole)
        b_tudo = caixa.addButton("Tudo", QMessageBox.DestructiveRole)
        caixa.addButton("Cancelar", QMessageBox.RejectRole)
        caixa.exec()
        if caixa.clickedButton() is b_reg:
            self._coletar()
            pad = {r["id"]: r for r in regras.padrao()["regras"]}
            atuais = [pad.pop(r["id"], r) if r.get("padrao") else r for r in self.dados["regras"]]
            self.dados["regras"] = list(pad.values()) + atuais
        elif caixa.clickedButton() is b_tudo:
            self.dados = regras.padrao()
        else:
            return
        self._preencher_tudo(); self._definir_sujo(True)

    def _importar(self):
        caminho, _ = QFileDialog.getOpenFileName(self, "Importar regras", "", "Regras (*.json)")
        if not caminho:
            return
        try:
            self.dados = regras.importar(caminho)
        except Exception as e:
            QMessageBox.warning(self, "Importar regras", f"Não foi possível importar:\n{e}")
            return
        self._preencher_tudo(); self._definir_sujo(True)
        QMessageBox.information(self, "Importar regras", "Regras carregadas. Confira e clique em “Salvar alterações”.")

    def _exportar(self):
        caminho, _ = QFileDialog.getSaveFileName(self, "Exportar regras", "regras_liberacao_pin.json", "Regras (*.json)")
        if not caminho:
            return
        self._coletar()
        try:
            regras.exportar(self.dados, caminho)
        except OSError as e:
            QMessageBox.warning(self, "Exportar regras", str(e)); return
        QMessageBox.information(self, "Exportar regras", f"Regras exportadas para:\n{caminho}")

    def aplicar_tema(self):
        r = self.t_regras.currentRow()
        self._preencher_regras(r)
        self._definir_sujo(self._sujo)
        for lb in self.findChildren(QLabel):
            if lb.property("suave"):
                lb.setStyleSheet(f"color:{tema.cor('suave')};")
