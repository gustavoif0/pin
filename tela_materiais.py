"""
tela_materiais.py — aba "Materiais": cadastro que identifica os itens do XML e define a finalidade de cada um.

  • Lista de materiais — criar, editar, duplicar, excluir, ativar e ordenar (o primeiro que identificar o item vale)
  • Itens das notas    — itens dos XML da empresa escolhida, com o material que cada um pega; dá para cadastrar
                         um material a partir de um item (NCM, código e descrição já preenchidos)
Nada é gravado até clicar em "Salvar alterações" (dados/materiais.json).
"""
from __future__ import annotations

import copy
from typing import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget,
)

import materiais as mat
import tema
from tela_regras import _dica, _item, _selecionar, _tabela, combo


def _item_num(n):
    it = _item("")
    it.setData(Qt.DisplayRole, n)
    it.setTextAlignment(Qt.AlignCenter)
    return it


# ============================================================ diálogo
class DialogoMaterial(QDialog):
    """Cadastro/edição de um material. `itens` (opcional) alimenta a prévia: quantos itens das notas ele pega."""

    def __init__(self, parent, material: dict | None = None, itens: list[dict] | None = None, titulo: str = ""):
        super().__init__(parent)
        self.itens = itens or []
        self.material = copy.deepcopy(material) if material else {}
        self.material.setdefault("id", mat.novo_id())
        self.material.setdefault("padrao", False)
        self.setWindowTitle(titulo or ("Editar material" if material and material.get("nome") else "Novo material"))
        self.resize(760, 560)
        m = self.material
        lay = QVBoxLayout(self)

        f = QFormLayout()
        self.nome = QLineEdit(m.get("nome", "")); self.nome.setPlaceholderText("Ex.: Gás natural")
        self.ativo = QCheckBox("Ativo"); self.ativo.setChecked(m.get("ativo", True))
        h = QHBoxLayout(); h.addWidget(self.nome, 1); h.addWidget(self.ativo)
        f.addRow("Material:", h)
        lay.addLayout(f)

        g = QGroupBox("Como identificar o item no XML"); fg = QFormLayout(g)
        self.ncm = QLineEdit(m.get("ncm", ""))
        self.ncm.setPlaceholderText("Prefixos do NCM, separados por vírgula. Ex.: 2711.11, 8471")
        self.palavras = QLineEdit(m.get("palavras", ""))
        self.palavras.setPlaceholderText("Palavras na descrição do produto. Ex.: GAS NATURAL, NOTEBOOK")
        self.codigos = QLineEdit(m.get("codigos", ""))
        self.codigos.setPlaceholderText("Código do produto no fornecedor (cProd), separados por vírgula")
        self.criterio = combo([(k, v) for k, v in mat.CRITERIOS.items()])
        _selecionar(self.criterio, m.get("criterio", "qualquer"))
        fg.addRow("NCM:", self.ncm); fg.addRow("Descrição contém:", self.palavras); fg.addRow("Código do produto:", self.codigos)
        fg.addRow("Critério:", self.criterio)
        lay.addWidget(g)

        g2 = QGroupBox("Finalidade da entrada"); f2 = QFormLayout(g2)
        self.finalidade = combo(mat.FINALIDADES); _selecionar(self.finalidade, m.get("finalidade", "Uso e consumo"))
        f2.addRow("Finalidade:", self.finalidade)
        self.usa_valor = QCheckBox("Outra finalidade acima de um valor")
        self.usa_valor.setChecked(bool(str(m.get("valor_limite", "")).strip()))
        self.limite = QLineEdit(m.get("valor_limite", "") or "1.200,00"); self.limite.setMaximumWidth(120)
        self.base = combo([(k, v) for k, v in mat.BASES_VALOR.items()]); _selecionar(self.base, m.get("base_valor", "unitario"))
        self.acima = combo(mat.FINALIDADES); _selecionar(self.acima, m.get("finalidade_acima") or "Ativo imobilizado")
        hv = QHBoxLayout(); hv.addWidget(QLabel("Acima de R$")); hv.addWidget(self.limite); hv.addWidget(QLabel("no"))
        hv.addWidget(self.base); hv.addWidget(QLabel("→")); hv.addWidget(self.acima, 1)
        self.w_valor = QWidget(); self.w_valor.setLayout(hv); hv.setContentsMargins(0, 0, 0, 0)
        f2.addRow(self.usa_valor); f2.addRow(self.w_valor)
        f2.addRow(_dica("Ex.: equipamentos de tecnologia ficam em Uso e consumo até R$ 1.200,00 por unidade e viram "
                        "Ativo imobilizado acima disso."))
        lay.addWidget(g2)

        self.obs = QLineEdit(m.get("obs", "")); self.obs.setPlaceholderText("Observação (opcional)")
        f3 = QFormLayout(); f3.addRow("Observação:", self.obs); lay.addLayout(f3)

        self.previa = QLabel(); self.previa.setWordWrap(True); self.previa.setTextFormat(Qt.RichText)
        self.previa.setStyleSheet(f"background:{tema.cor('alternada')}; border:1px solid {tema.cor('borda_suave')};"
                                  f" border-radius:4px; padding:6px;")
        lay.addWidget(self.previa)
        lay.addStretch()

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("OK"); bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        for w in (self.ncm, self.palavras, self.codigos, self.limite):
            w.textChanged.connect(self._previa)
        for w in (self.criterio, self.finalidade, self.base, self.acima):
            w.currentIndexChanged.connect(self._previa)
        self.usa_valor.toggled.connect(self._previa)
        for w in (self.nome, self.ncm, self.palavras, self.codigos, self.obs):
            w.setCursorPosition(0)                # mostra o começo do texto, não o fim
        self._previa()

    def _valores(self) -> dict:
        m = dict(self.material)
        m.update(nome=self.nome.text().strip(), ativo=self.ativo.isChecked(), ncm=self.ncm.text().strip(),
                 palavras=self.palavras.text().strip(), codigos=self.codigos.text().strip(),
                 criterio=self.criterio.currentData(), finalidade=self.finalidade.currentData(),
                 valor_limite=self.limite.text().strip() if self.usa_valor.isChecked() else "",
                 finalidade_acima=self.acima.currentData() if self.usa_valor.isChecked() else "",
                 base_valor=self.base.currentData(), obs=self.obs.text().strip())
        return m

    def _previa(self, *_):
        self.w_valor.setEnabled(self.usa_valor.isChecked())
        m = {**self._valores(), "ativo": True}
        crit = mat.descrever_criterios(m) or "<i>nenhum critério preenchido</i>"
        txt = f"<b>Identifica:</b> {crit}<br><b>Finalidade:</b> {m['finalidade']}"
        if mat.descrever_valor(m):
            txt += f"; {mat.descrever_valor(m)}"
        if self.itens:
            pegos = [i for i in self.itens if mat.classificar(i["NCM"], i["xProd"], i["cProd"], i["vUnCom"],
                                                              i["vProd"], [m])]
            exemplos = ", ".join(f"{i['xProd'][:30]}" for i in pegos[:4]) + ("…" if len(pegos) > 4 else "")
            txt += (f"<br><b>Nas notas da empresa escolhida:</b> identifica {len(pegos)} de {len(self.itens)} item(ns)"
                    + (f" — {exemplos}" if pegos else ""))
        self.previa.setText(txt)

    def _ok(self):
        m = self._valores()
        erros = mat.validar(m)
        if erros:
            QMessageBox.warning(self, "Material incompleto", "\n".join(erros))
            return
        self.material = m
        self.accept()


def material_do_item(item: dict) -> dict:
    """Material novo já preenchido com os dados de um item do XML."""
    ncm = item.get("NCM", "")
    return {"nome": (item.get("xProd") or "").strip()[:60], "ncm": f"{ncm[:4]}.{ncm[4:6]}" if len(ncm) >= 6 else ncm,
            "palavras": "", "codigos": item.get("cProd", ""), "criterio": "qualquer", "finalidade": "Uso e consumo",
            "valor_limite": "", "finalidade_acima": "", "ativo": True, "padrao": False}


# ================================================================ aba
class AbaMateriais(QWidget):
    salvo = Signal()          # materiais gravados: o painel refaz a conferência

    COLS = ["Ativo", "Material", "Identifica", "Finalidade", "Regra de valor", "Observação"]
    COLS_ITENS = ["NCM", "Código", "Descrição", "Valor unit.", "Notas", "Material", "Finalidade"]

    def __init__(self, fonte_itens: Callable[[], list[dict]] | None = None, parent=None):
        super().__init__(parent)
        self.fonte_itens = fonte_itens or (lambda: [])
        self._carregando = False
        self._sujo = False
        self.dados = copy.deepcopy(mat.carregar())
        self._itens = []
        lay = QVBoxLayout(self)
        lay.addWidget(_dica("Cada material diz como reconhecer o item no XML (NCM, palavra na descrição ou código do "
                            "produto) e qual a finalidade da entrada. A finalidade do material vale para o item no mapa "
                            "dos incentivos (aba Regras) e aparece no painel. Ordem: o primeiro material da lista que "
                            "identificar o item é o que vale."))
        split = QSplitter(Qt.Vertical)

        topo = QWidget(); vt = QVBoxLayout(topo); vt.setContentsMargins(0, 0, 0, 0)
        self.t_mat = _tabela(self.COLS, esticar=2)
        self.t_mat.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t_mat.setWordWrap(True)
        self.t_mat.itemChanged.connect(self._ativo_mudou)
        self.t_mat.cellDoubleClicked.connect(lambda *_: self._editar())
        vt.addWidget(self.t_mat, 1)
        bts = QHBoxLayout()
        self.bt_novo = QPushButton("+ Novo material"); self.bt_novo.setObjectName("primario")
        self.bt_novo.clicked.connect(lambda: self._novo())
        b_ed = QPushButton("Editar"); b_ed.clicked.connect(self._editar)
        b_dup = QPushButton("Duplicar"); b_dup.clicked.connect(self._duplicar)
        b_exc = QPushButton("Excluir"); b_exc.setObjectName("perigo"); b_exc.clicked.connect(self._excluir)
        b_sob = QPushButton("▲"); b_sob.setToolTip("Subir (vale o primeiro material que identificar o item)")
        b_sob.clicked.connect(lambda: self._mover(-1))
        b_des = QPushButton("▼"); b_des.setToolTip("Descer"); b_des.clicked.connect(lambda: self._mover(1))
        self.bt_subir, self.bt_descer = b_sob, b_des
        for b in (self.bt_novo, b_ed, b_dup, b_exc, b_sob, b_des):
            bts.addWidget(b)
        bts.addStretch()
        vt.addLayout(bts)
        split.addWidget(topo)

        self.grupo_itens = QGroupBox("Itens das notas da empresa escolhida (XML)")
        vi = QVBoxLayout(self.grupo_itens)
        hf = QHBoxLayout()
        self.so_sem = QCheckBox("Só itens sem material"); self.so_sem.setChecked(True)
        self.so_sem.toggled.connect(self._preencher_itens)
        self.lb_itens = QLabel()
        hf.addWidget(self.so_sem); hf.addStretch(); hf.addWidget(self.lb_itens)
        vi.addLayout(hf)
        self.t_itens = _tabela(self.COLS_ITENS, esticar=2)
        self.t_itens.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t_itens.setSortingEnabled(True)
        self.t_itens.cellDoubleClicked.connect(lambda *_: self._novo_do_item())
        vi.addWidget(self.t_itens, 1)
        self.bt_do_item = QPushButton("Cadastrar material com o item selecionado")
        self.bt_do_item.setToolTip("Abre um material novo já com o NCM, o código e a descrição do item")
        self.bt_do_item.clicked.connect(self._novo_do_item)
        hb = QHBoxLayout(); hb.addWidget(self.bt_do_item); hb.addStretch(); vi.addLayout(hb)
        split.addWidget(self.grupo_itens)
        split.setStretchFactor(0, 3); split.setStretchFactor(1, 2)
        lay.addWidget(split, 1)

        barra = QHBoxLayout()
        self.lb_estado = QLabel(); self.lb_estado.setWordWrap(True)
        b_imp = QPushButton("Importar…"); b_imp.clicked.connect(self._importar)
        b_exp = QPushButton("Exportar…"); b_exp.clicked.connect(self._exportar)
        b_pad = QPushButton("Restaurar padrão…"); b_pad.clicked.connect(self._restaurar)
        self.bt_descartar = QPushButton("Descartar"); self.bt_descartar.clicked.connect(self.descartar)
        self.bt_salvar = QPushButton("Salvar alterações"); self.bt_salvar.setObjectName("primario")
        self.bt_salvar.clicked.connect(self.salvar)
        barra.addWidget(self.lb_estado, 1)
        for b in (b_imp, b_exp, b_pad, self.bt_descartar, self.bt_salvar):
            barra.addWidget(b)
        lay.addLayout(barra)
        self.t_mat.horizontalHeader().sectionResized.connect(lambda *_: self._ajustar_alturas())
        self._preencher()
        self._definir_sujo(False)

    # ------------------------------------------------------------ lista
    def _preencher(self, selecionar=None):
        self._carregando = True
        t = self.t_mat
        t.setRowCount(0)
        for m in self.dados:
            i = t.rowCount(); t.insertRow(i)
            nome = _item(m.get("nome", "") + ("" if m.get("padrao") else "  ✎"))
            f = nome.font(); f.setBold(True); nome.setFont(f)
            fin = _item(m.get("finalidade", ""))
            valor = _item(mat.descrever_valor(m) or "—")
            if mat.descrever_valor(m):
                valor.setForeground(QColor(tema.cor("destaque")))
            crit = _item(mat.descrever_criterios(m)); crit.setToolTip(crit.text())
            celulas = [_item("", checavel=m.get("ativo", True)), nome, crit, fin, valor, _item(m.get("obs", ""))]
            for c, it in enumerate(celulas):
                if not m.get("ativo", True) and c:
                    it.setForeground(QColor(tema.cor("desabilitado")))
                t.setItem(i, c, it)
            t.item(i, 0).setData(Qt.UserRole, m.get("id"))
        if selecionar is not None and 0 <= selecionar < t.rowCount():
            t.selectRow(selecionar)
        self._carregando = False
        self._ajustar_alturas()
        self._preencher_itens()

    def _ajustar_alturas(self):
        def ajustar():
            self.t_mat.resizeRowsToContents()
            for i in range(self.t_mat.rowCount()):
                self.t_mat.setRowHeight(i, self.t_mat.rowHeight(i) + 8)
        QTimer.singleShot(0, ajustar)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.atualizar_itens()
        self._ajustar_alturas()

    # ------------------------------------------------------------ itens das notas
    def atualizar_itens(self):
        """Relê os itens dos XML da empresa escolhida (chamado pelo painel)."""
        self._itens = self.fonte_itens() or []
        self._preencher_itens()

    def _agrupados(self) -> list[dict]:
        grupos = {}
        for i in self._itens:
            k = (i.get("NCM", ""), i.get("cProd", ""), i.get("xProd", ""))
            g = grupos.setdefault(k, {**i, "notas": set()})
            g["notas"].add(i.get("nf", ""))
            if (mat.numero(i.get("vUnCom")) or 0) > (mat.numero(g.get("vUnCom")) or 0):
                g["vUnCom"], g["vProd"] = i.get("vUnCom"), i.get("vProd")
        return list(grupos.values())

    def _preencher_itens(self, *_):
        t = self.t_itens
        t.setSortingEnabled(False)
        t.setRowCount(0)
        grupos = self._agrupados()
        sem = 0
        for g in grupos:
            cls = mat.classificar(g["NCM"], g["xProd"], g["cProd"], g["vUnCom"], g["vProd"], self.dados)
            if not cls:
                sem += 1
            if self.so_sem.isChecked() and cls:
                continue
            i = t.rowCount(); t.insertRow(i)
            v = mat.numero(g.get("vUnCom"))
            vit = _item(mat.moeda(v)); vit.setData(Qt.UserRole + 1, v)
            vit.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            mt = _item(cls["material"] if cls else "Não cadastrado")
            mt.setForeground(QColor(tema.cor("destaque") if cls else tema.cor("laranja")))
            fin = _item(cls["finalidade"] if cls else "")
            if cls and cls.get("motivo"):
                fin.setToolTip(cls["motivo"])
            for c, it in enumerate([_item(g["NCM"]), _item(g["cProd"]), _item(g["xProd"]), vit,
                                    _item_num(len(g["notas"])), mt, fin]):
                t.setItem(i, c, it)
            t.item(i, 0).setData(Qt.UserRole, g)
        t.setSortingEnabled(True)
        if not grupos:
            self.lb_itens.setText("Sem XML importado para a empresa escolhida.")
        else:
            self.lb_itens.setText(f"{len(grupos)} produto(s) diferente(s) · {sem} sem material")
        self.lb_itens.setStyleSheet(f"color:{tema.cor('laranja') if sem else tema.cor('suave')};")

    def itens_para_previa(self) -> list[dict]:
        return self._agrupados()

    # ------------------------------------------------------------ ações
    def _linha(self):
        r = self.t_mat.currentRow()
        if r < 0:
            QMessageBox.information(self, "Materiais", "Selecione um material na lista.")
        return r

    def _novo(self, base: dict | None = None, titulo: str = "") -> bool:
        dlg = DialogoMaterial(self, base, self.itens_para_previa(), titulo)
        if dlg.exec():
            self.dados.append(dlg.material)
            self._preencher(len(self.dados) - 1); self._sujar()
            return True
        return False

    def _novo_do_item(self):
        r = self.t_itens.currentRow()
        if r < 0:
            QMessageBox.information(self, "Materiais", "Selecione um item na lista de itens das notas.")
            return
        self._novo(material_do_item(self.t_itens.item(r, 0).data(Qt.UserRole)), "Novo material a partir do item")

    def cadastrar_do_item(self, item: dict, parent=None) -> bool:
        """Chamado pelo detalhe da nota: cadastra e já grava (se não houver outras alterações pendentes)."""
        self.atualizar_itens()
        pendente = self._sujo
        dlg = DialogoMaterial(parent or self, material_do_item(item), self.itens_para_previa(),
                              "Novo material a partir do item")
        if not dlg.exec():
            return False
        self.dados.append(dlg.material)
        self._preencher(len(self.dados) - 1)
        if pendente:
            self._sujar()
            QMessageBox.information(parent or self, "Materiais", "Material incluído. Há outras alterações pendentes na "
                                    "aba Materiais: clique em “Salvar alterações” lá para valer.")
            return False
        return self.salvar()

    def _editar(self):
        r = self._linha()
        if r < 0:
            return
        dlg = DialogoMaterial(self, self.dados[r], self.itens_para_previa())
        if dlg.exec():
            self.dados[r] = dlg.material
            self._preencher(r); self._sujar()

    def _duplicar(self):
        r = self._linha()
        if r < 0:
            return
        novo = copy.deepcopy(self.dados[r])
        novo.update(id=mat.novo_id(), nome=novo.get("nome", "") + " (cópia)", padrao=False)
        self.dados.insert(r + 1, novo)
        self._preencher(r + 1); self._sujar()

    def _excluir(self):
        r = self._linha()
        if r < 0:
            return
        m = self.dados[r]
        if QMessageBox.question(self, "Excluir material", f"Excluir o material “{m.get('nome')}”?") != QMessageBox.Yes:
            return
        del self.dados[r]
        self._preencher(min(r, len(self.dados) - 1)); self._sujar()

    def _mover(self, passo):
        r = self.t_mat.currentRow(); n = r + passo
        if r < 0 or not 0 <= n < len(self.dados):
            return
        self.dados[r], self.dados[n] = self.dados[n], self.dados[r]
        self._preencher(n); self._sujar()

    def _ativo_mudou(self, it):
        if self._carregando or it.column() != 0:
            return
        mid = it.data(Qt.UserRole)
        for m in self.dados:
            if m.get("id") == mid:
                m["ativo"] = it.checkState() == Qt.Checked
        linha = it.row()
        self._sujar()
        QTimer.singleShot(0, lambda: self._preencher(linha))

    # ------------------------------------------------------------ estado
    def _sujar(self, *_):
        self._definir_sujo(True)

    def _definir_sujo(self, sujo):
        self._sujo = sujo
        self.bt_salvar.setEnabled(sujo); self.bt_descartar.setEnabled(sujo)
        if sujo:
            self.lb_estado.setText("● Alterações não salvas")
            self.lb_estado.setStyleSheet(f"color:{tema.cor('laranja')}; font-weight:600;")
        else:
            self.lb_estado.setText(f"Salvo em {mat.ARQ_MATERIAIS}" if mat.ARQ_MATERIAIS.is_file()
                                   else "Usando os materiais padrão (ainda não salvos)")
            self.lb_estado.setStyleSheet(f"color:{tema.cor('suave')};")

    def tem_alteracoes(self) -> bool:
        return self._sujo

    def salvar(self) -> bool:
        try:
            mat.salvar(self.dados)
        except OSError as e:
            QMessageBox.warning(self, "Salvar materiais", f"Não foi possível gravar {mat.ARQ_MATERIAIS}:\n{e}")
            return False
        self.dados = copy.deepcopy(mat.carregar())
        self._preencher()
        self._definir_sujo(False)
        self.salvo.emit()
        return True

    def descartar(self):
        self.dados = copy.deepcopy(mat.carregar())
        self._preencher(); self._definir_sujo(False)

    def _restaurar(self):
        if QMessageBox.question(self, "Restaurar padrão",
                                "Voltar os materiais padrão (gás natural e equipamentos de tecnologia)?\n"
                                "Os materiais criados pela equipe continuam. Nada é gravado até “Salvar alterações”.") \
                != QMessageBox.Yes:
            return
        pad = {m["id"]: m for m in mat.padrao()}
        atuais = [pad.pop(m["id"], m) if m.get("padrao") else m for m in self.dados]
        self.dados = list(pad.values()) + atuais
        self._preencher(); self._sujar()

    def _importar(self):
        caminho, _ = QFileDialog.getOpenFileName(self, "Importar materiais", "", "Materiais (*.json)")
        if not caminho:
            return
        try:
            self.dados = mat.importar(caminho)
        except Exception as e:
            QMessageBox.warning(self, "Importar materiais", f"Não foi possível importar:\n{e}")
            return
        self._preencher(); self._sujar()

    def _exportar(self):
        caminho, _ = QFileDialog.getSaveFileName(self, "Exportar materiais", "materiais_liberacao_pin.json",
                                                 "Materiais (*.json)")
        if not caminho:
            return
        try:
            mat.exportar(self.dados, caminho)
        except OSError as e:
            QMessageBox.warning(self, "Exportar materiais", str(e)); return
        QMessageBox.information(self, "Exportar materiais", f"Materiais exportados para:\n{caminho}")

    def aplicar_tema(self):
        self._preencher(self.t_mat.currentRow())
        self._definir_sujo(self._sujo)
        for lb in self.findChildren(QLabel):
            if lb.property("suave"):
                lb.setStyleSheet(f"color:{tema.cor('suave')};")
