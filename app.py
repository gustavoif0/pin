"""
Liberação de PIN — painel local para acompanhar as notas do SIMNAC/SUFRAMA por empresa.

    python app.py

Abas:
  • Painel da empresa — indicadores, notas com prioridade por prazo de vistoria, conferência do XML, detalhe e ações
  • Visão geral      — todas as empresas lado a lado
  • Empresas         — cadastro (Inscricoes_Suframa.json)
  • Materiais        — cadastro de materiais: identifica os itens do XML e define a finalidade (materiais.py)
  • Regras           — regras de conferência do XML e mapa dos incentivos fiscais (editáveis; regras.py/tela_regras.py)
  • Log              — o que o robô fez na última atualização
"""
from __future__ import annotations

import getpass
import html
import re
import sys
import traceback
from datetime import datetime

from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication, QIcon, QKeySequence, QPainter, QPen, QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QGraphicsOpacityEffect, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListView, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSplitter,
    QStyle, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

import ajuda
import materiais
import nfe_xml
import regras
import storage as st
import tela_materiais
import tela_regras
import tema
import tutorial

VERDE = tema.VERDE
# Rótulos e cores das prioridades no Excel exportado (sempre claras). Na tela, as cores vêm de tema.prioridade().
CORES = {
    "vencida": ("#7f1d1d", "#fecaca", "Vencida"),
    "critica": ("#b91c1c", "#fde2e2", "Crítica (< 30 dias)"),
    "atencao": ("#a16207", "#fef3c7", "Atenção (< 60 dias)"),
    "normal": ("#166534", "#ffffff", "No prazo"),
    "fora": ("#6b7280", "#f3f4f6", "Saiu do portal"),
}
ORDEM_PRIOR = {"vencida": 0, "critica": 1, "atencao": 2, "normal": 3, "fora": 4}

# Cores e estilos da interface: ver tema.py (tema claro/escuro).


def icone_copiar(cor=None):
    """Ícone de copiar (duas folhas sobrepostas) desenhado na hora — não depende de arquivo/fonte."""
    pm = QPixmap(18, 18); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(cor or tema.cor("icone")), 1.6)); p.setBrush(QColor(tema.cor("superficie")))
    p.drawRoundedRect(2.5, 2.5, 9, 10, 1.5, 1.5)
    p.drawRoundedRect(6.5, 5.5, 9, 10, 1.5, 1.5)
    p.end()
    return QIcon(pm)


class ListaSuspensa(QComboBox):
    """Lista que nunca corta o texto das opções: alarga o popup até caber a maior."""

    def showPopup(self):
        v = self.view()
        v.setMinimumWidth(max(self.width(), v.sizeHintForColumn(0) + 40))
        super().showPopup()


def lista_suspensa(itens=()):
    """QComboBox com lista própria: abre abaixo do campo mostrando todas as opções
    (o padrão do estilo Fusion cobre o campo e deixa a opção sob o mouse branca/apagada)."""
    cb = ListaSuspensa()
    cb.setView(QListView())
    cb.setMaxVisibleItems(15)
    cb.addItems(list(itens))
    return cb


# ============================================================ itens de tabela
class Item(QTableWidgetItem):
    """Item que ordena por uma chave própria (números, datas)."""

    def __init__(self, texto, chave=None, alinhar=None):
        super().__init__(str(texto))
        self.setData(Qt.UserRole, texto if chave is None else chave)
        self.setFlags(self.flags() & ~Qt.ItemIsEditable)
        if alinhar:
            self.setTextAlignment(alinhar | Qt.AlignVCenter)

    def __lt__(self, other):
        a, b = self.data(Qt.UserRole), other.data(Qt.UserRole)
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)


class DelegadoLinhaSelecionada(QStyledItemDelegate):
    """Destaca a linha selecionada sem trocar a cor de fundo (que indica a prioridade):
    texto em negrito e maior, e borda verde contornando a linha."""

    def initStyleOption(self, opt, index):
        super().initStyleOption(opt, index)
        if opt.state & QStyle.State_Selected:
            f = QFont(opt.font); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 1)
            opt.font = f
            opt.state &= ~(QStyle.State_Selected | QStyle.State_HasFocus)

    def sizeHint(self, option, index):
        """Reserva largura para o texto em negrito/maior, para a linha selecionada não ficar cortada."""
        tam = super().sizeHint(option, index)
        txt = str(index.data() or "")
        f = QFont(option.font); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 1)
        extra = QFontMetrics(f).horizontalAdvance(txt) - option.fontMetrics.horizontalAdvance(txt)
        tam.setWidth(tam.width() + max(extra, 0) + 4)
        return tam

    def paint(self, painter, option, index):
        selecionada = bool(option.state & QStyle.State_Selected)
        super().paint(painter, option, index)
        if not selecionada:
            return
        r = option.rect
        tabela = self.parent()
        ultima = max((c for c in range(index.model().columnCount()) if not tabela.isColumnHidden(c)), default=0)
        painter.save()
        painter.setPen(QPen(QColor(tema.cor("destaque")), 2))
        painter.drawLine(r.left(), r.top() + 1, r.right(), r.top() + 1)
        painter.drawLine(r.left(), r.bottom(), r.right(), r.bottom())
        if index.column() == 0:
            painter.drawLine(r.left() + 1, r.top(), r.left() + 1, r.bottom())
        if index.column() == ultima:
            painter.drawLine(r.right(), r.top(), r.right(), r.bottom())
        painter.restore()


def _uf_emit(emit):
    e = emit.get("enderEmit", {}) if isinstance(emit, dict) else {}
    return e.get("UF", "") if isinstance(e, dict) else ""


def chave_data(txt):
    d = st.br_para_data(txt)
    return d.toordinal() if d else 0


# ================================================================ worker robô
class Worker(QObject):
    log = Signal(str)
    progresso = Signal(int, int)
    empresa_iniciada = Signal(str)
    empresa_concluida = Signal(dict, dict)  # empresa, dados salvos
    empresa_erro = Signal(dict, str)
    terminou = Signal()

    def __init__(self, empresas, headless):
        super().__init__()
        self.empresas = empresas
        self.headless = headless
        self._cancelar = False

    def cancelar(self):
        self._cancelar = True

    def rodar(self):
        from simnac_scraper import Cancelado, SimnacRobo
        for emp in self.empresas:
            if self._cancelar:
                break
            self.empresa_iniciada.emit(emp["Empresa"])
            self.log.emit(f"\n===== {emp['Empresa']} (Inscrição {emp['Inscricao Suframa']}) — "
                          f"{datetime.now():%d/%m/%Y %H:%M:%S} =====")
            robo = None
            try:
                robo = SimnacRobo(log=self.log.emit, cancelado=lambda: self._cancelar,
                                  progresso=self.progresso.emit, headless=self.headless)
                info, notas = robo.executar_empresa(emp)
                dados = st.salvar_extracao(emp, info, notas)
                self.log.emit(f"✔ {len(notas)} nota(s) salvas em {st.arquivo_dados_empresa(emp)}")
                self.empresa_concluida.emit(emp, dados)
                robo.fechar(); robo = None
                self._baixar_xmls(emp, dados)
            except Cancelado as e:
                self.log.emit(f"✖ {e}")
                self.empresa_erro.emit(emp, str(e))
                break
            except Exception as e:
                self.log.emit(f"✖ Erro: {e}\n{traceback.format_exc(limit=3)}")
                self.empresa_erro.emit(emp, str(e).splitlines()[0] if str(e) else type(e).__name__)
            finally:
                if robo:
                    robo.fechar()
        self.terminou.emit()

    def _baixar_xmls(self, emp, dados):
        """Baixa o XML das notas que ainda não têm o arquivo na pasta da empresa."""
        from simnac_scraper import Cancelado, carregar_config
        if not carregar_config().get("baixar_xml", True):
            return
        chaves = st.chaves_sem_xml(emp, dados)
        if not chaves:
            self.log.emit("✔ XML: todas as notas já têm o XML na pasta da empresa.")
            return
        from xml_downloader import BaixadorXML
        try:
            robo = BaixadorXML(log=self.log.emit, cancelado=lambda: self._cancelar, headless=self.headless)
            salvas, faltando = robo.baixar(emp, chaves)
        except Cancelado:
            raise
        except Exception as e:
            msg = str(e).splitlines()[0] if str(e) else type(e).__name__
            self.log.emit(f"✖ XML: {msg}\n{traceback.format_exc(limit=3)}")
            self.empresa_erro.emit(emp, f"download dos XML — {msg}")
            return
        self.log.emit(f"✔ XML: {len(salvas)} baixado(s) em {st.pasta_xml(emp)}")
        if faltando:
            self.log.emit(f"⚠ XML não encontrado para {len(faltando)} nota(s) (tenta de novo na próxima atualização):\n   "
                          + "\n   ".join(faltando))
            self.empresa_erro.emit(emp, f"{len(faltando)} XML não baixado(s) — veja a aba Log")
        if robo.adiadas:
            self.log.emit(f"ℹ XML: {len(robo.adiadas)} nota(s) além do limite de {robo.limite} ficam para a próxima "
                          f"atualização (ou use “XML pendentes”).")
        self.empresa_concluida.emit(emp, st.carregar_dados_empresa(emp))


class WorkerAbrir(QObject):
    log = Signal(str)
    terminou = Signal(str)

    def __init__(self, empresa):
        super().__init__()
        self.empresa = empresa

    def rodar(self):
        from simnac_scraper import abrir_simnac_logado
        try:
            abrir_simnac_logado(self.empresa, log=self.log.emit)
            self.terminou.emit("")
        except Exception as e:
            self.terminou.emit(str(e).splitlines()[0] if str(e) else type(e).__name__)


class WorkerXML(QObject):
    """Consulta o XML no consultadanfe.com (Envio em Lote, 20 chaves por vez; por nota = lote de 1)
    e importa todos os campos. Mesmos sinais do Worker, para reaproveitar a barra/log/erros."""
    log = Signal(str)
    progresso = Signal(int, int)
    empresa_iniciada = Signal(str)
    empresa_concluida = Signal(dict, dict)
    empresa_erro = Signal(dict, str)
    terminou = Signal()

    def __init__(self, empresa, chaves, headless, descricao):
        super().__init__()
        self.empresa, self.chaves, self.headless, self.descricao = empresa, chaves, headless, descricao
        self._cancelar = False

    def cancelar(self):
        self._cancelar = True

    def rodar(self):
        from simnac_scraper import Cancelado
        from xml_downloader import BaixadorXML
        emp = self.empresa
        self.empresa_iniciada.emit(emp["Empresa"])
        self.log.emit(f"\n===== XML — {self.descricao} — {emp['Empresa']} — {datetime.now():%d/%m/%Y %H:%M:%S} =====")
        try:
            robo = BaixadorXML(log=self.log.emit, cancelado=lambda: self._cancelar, headless=self.headless)
            salvas, faltando = robo.baixar(emp, self.chaves, progresso=self.progresso.emit)
            enviadas = len(self.chaves) - len(robo.adiadas)
            self.log.emit(f"✔ XML: {len(salvas)} de {enviadas} baixado(s) e importado(s) em {st.pasta_xml(emp)}")
            if faltando:
                self.log.emit("⚠ XML não encontrado no consultadanfe.com:\n   " + "\n   ".join(faltando))
                self.empresa_erro.emit(emp, f"{len(faltando)} XML não encontrado(s) — veja a aba Log")
            if robo.adiadas:
                self.log.emit(f"ℹ {len(robo.adiadas)} nota(s) além do limite de {robo.limite} ficam para a próxima consulta.")
        except Cancelado as e:
            self.log.emit(f"✖ {e}")
            self.empresa_erro.emit(emp, str(e))
        except Exception as e:
            self.log.emit(f"✖ XML: {e}\n{traceback.format_exc(limit=3)}")
            self.empresa_erro.emit(emp, f"consulta do XML — {str(e).splitlines()[0] if str(e) else type(e).__name__}")
        finally:
            self.empresa_concluida.emit(emp, st.carregar_dados_empresa(emp))
            self.terminou.emit()


# ============================================================ janela da NF-e
COLS_NUMERICAS_XML = {"Qtd.", "Valor unit.", "Valor produto", "Desconto", "Frete", "BC ICMS", "Alíq. ICMS",
                      "Valor ICMS", "ICMS desonerado", "BC ICMS ST", "Valor ICMS ST", "Alíq. IPI", "Valor IPI",
                      "Valor PIS", "Valor COFINS", "Valor IBS", "Valor CBS"}


def _float(txt):
    try:
        return float(txt)
    except (TypeError, ValueError):
        return None


class DialogoNFe(QDialog):
    """Todos os dados da NF-e lidos do XML: resumo, itens com impostos e a árvore com todos os campos."""

    def __init__(self, parent, dados: dict, caminho_xml=None):
        super().__init__(parent)
        self.dados, self.caminho_xml = dados, caminho_xml
        a = dados.get("arvore", {})
        ide, emit = a.get("ide", {}), a.get("emit", {})
        self.setWindowTitle(f"NF-e {ide.get('nNF', '')} — {emit.get('xNome', '')}")
        tela = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(1200, tela.width() - 40), min(780, tela.height() - 60))
        lay = QVBoxLayout(self)

        topo = QLabel(f"<b>Chave:</b> {dados.get('chave', '')} &nbsp;·&nbsp; <b>Leiaute:</b> {dados.get('versao', '')}"
                      f" &nbsp;·&nbsp; <b>Importado em:</b> {st.formatar_data_hora(dados.get('importado_em'))}")
        topo.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(topo)

        abas = QTabWidget()
        abas.addTab(self._aba_resumo(), "Resumo")
        itens = dados.get("itens", [])
        abas.addTab(self._aba_itens(itens), f"Itens ({len(itens)})")
        abas.addTab(self._aba_campos(), f"Todos os campos ({len(nfe_xml.todos_os_campos(a))})")
        lay.addWidget(abas, 1)

        bts = QHBoxLayout()
        b_xml = QPushButton("Abrir XML"); b_xml.setEnabled(bool(caminho_xml))
        b_xml.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho_xml))))
        b_ch = QPushButton("Copiar chave")
        b_ch.clicked.connect(lambda: QGuiApplication.clipboard().setText(dados.get("chave", "")))
        b_ok = QPushButton("Fechar"); b_ok.setObjectName("primario"); b_ok.clicked.connect(self.accept)
        bts.addWidget(b_xml); bts.addWidget(b_ch); bts.addStretch(); bts.addWidget(b_ok)
        lay.addLayout(bts)

    def _aba_resumo(self):
        sc = QScrollArea(); sc.setWidgetResizable(True)
        w = QWidget(); sc.setWidget(w)
        grade = QGridLayout(w)
        secoes = list(self.dados.get("resumo", {}).items())
        # duas colunas: identificação/protocolo/totais à esquerda, pessoas/transporte à direita
        esquerda = {"Identificação", "Protocolo", "Totais", "IBS / CBS (Reforma Tributária)", "Cobrança e pagamento"}
        col_l = QVBoxLayout(); col_r = QVBoxLayout()
        for nome, linhas in secoes:
            g = QGroupBox(nome); f = QFormLayout(g)
            for k, v in linhas:
                lv = QLabel(v); lv.setWordWrap(True); lv.setTextInteractionFlags(Qt.TextSelectableByMouse)
                lk = QLabel(k + ":"); lk.setStyleSheet(f"color:{tema.cor('suave')};")
                f.addRow(lk, lv)
            (col_l if nome in esquerda else col_r).addWidget(g)
        col_l.addStretch(); col_r.addStretch()
        grade.addLayout(col_l, 0, 0); grade.addLayout(col_r, 0, 1)
        grade.setColumnStretch(0, 1); grade.setColumnStretch(1, 1)
        return sc

    def _aba_itens(self, itens):
        cols = [c for c, _ in nfe_xml.COLUNAS_ITENS if any(it.get(c) for it in itens)]
        t = QTableWidget(len(itens), len(cols))
        t.setHorizontalHeaderLabels(cols); t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers); t.setSelectionBehavior(QAbstractItemView.SelectRows)
        for r, it in enumerate(itens):
            for c, col in enumerate(cols):
                bruto = it.get("_bruto", {}).get(col, "")
                num = _float(bruto) if col in COLS_NUMERICAS_XML or col == "Item" else None
                t.setItem(r, c, Item(it.get(col, ""), num if num is not None else it.get(col, ""),
                                     Qt.AlignRight if col in COLS_NUMERICAS_XML else None))
        t.setSortingEnabled(True)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        if "Descrição" in cols:
            i = cols.index("Descrição")
            t.horizontalHeader().setSectionResizeMode(i, QHeaderView.Interactive); t.setColumnWidth(i, 320)
        return t

    def _aba_campos(self):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 6, 0, 0)
        self.busca = QLineEdit(); self.busca.setPlaceholderText("Filtrar campos (nome, tag ou valor)…")
        self.arvore = QTreeWidget(); self.arvore.setColumnCount(3)
        self.arvore.setHeaderLabels(["Campo", "Valor", "Tag"])
        self.arvore.setAlternatingRowColors(True)
        raiz = QTreeWidgetItem(["NF-e (infNFe)", "", "infNFe"]); self.arvore.addTopLevelItem(raiz)
        self._montar(raiz, self.dados.get("arvore", {}))
        if self.dados.get("protocolo"):
            rp = QTreeWidgetItem([nfe_xml.rotulo("infProt"), "", "infProt"]); self.arvore.addTopLevelItem(rp)
            self._montar(rp, self.dados["protocolo"])
        self.arvore.expandToDepth(1)
        self.arvore.header().setSectionResizeMode(0, QHeaderView.Interactive); self.arvore.setColumnWidth(0, 330)
        self.arvore.setColumnWidth(1, 560)
        self.busca.textChanged.connect(self._filtrar)
        lay.addWidget(self.busca); lay.addWidget(self.arvore, 1)
        return w

    def _montar(self, pai, no):
        for k in nfe_xml.ordenar(no):
            v = no[k]
            if k == "#texto":
                continue
            elementos = v if isinstance(v, list) else [v]
            for i, el in enumerate(elementos, 1):
                nome = nfe_xml.rotulo(k)
                if isinstance(v, list) or k == "det":
                    n_item = el.get("@nItem") or el.get("nItem") if isinstance(el, dict) else ""
                    nome += f" {n_item or i}"
                if isinstance(el, dict):
                    it = QTreeWidgetItem([nome, "", k]); pai.addChild(it); self._montar(it, el)
                else:
                    it = QTreeWidgetItem([nome, nfe_xml.formatar(k, el), k]); pai.addChild(it)
                    it.setToolTip(1, el)

    def _filtrar(self, txt):
        txt = txt.strip().lower()

        def visivel(it, pai_casou=False):
            casou = not txt or any(txt in it.text(c).lower() for c in range(3))
            filhos = [visivel(it.child(i), pai_casou or casou) for i in range(it.childCount())]
            mostrar = casou or pai_casou or any(filhos)
            it.setHidden(not mostrar)
            return casou or any(filhos)

        for i in range(self.arvore.topLevelItemCount()):
            visivel(self.arvore.topLevelItem(i))
        if txt:
            self.arvore.expandAll()
        else:
            self.arvore.collapseAll(); self.arvore.expandToDepth(1)


# ============================================================ diálogo empresa
class DialogoEmpresa(QDialog):
    def __init__(self, parent=None, empresa=None):
        super().__init__(parent)
        self.setWindowTitle("Editar empresa" if empresa else "Nova empresa")
        self.setMinimumWidth(420)
        empresa = empresa or {}
        lay = QFormLayout(self)
        self.campos = {}
        for c in st.CAMPOS_EMPRESA:
            le = QLineEdit(empresa.get(c, ""))
            if c == "Senha":
                le.setEchoMode(QLineEdit.Password)
                ver = QCheckBox("mostrar")
                ver.toggled.connect(lambda on, e=le: e.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
                linha = QHBoxLayout(); linha.addWidget(le); linha.addWidget(ver)
                lay.addRow(c + ":", linha)
            else:
                lay.addRow(("Inscrição Suframa" if c == "Inscricao Suframa" else c) + ":", le)
            self.campos[c] = le
        padrao = regras.carregar()["config"].get("finalidade_padrao", "")
        self.finalidade = lista_suspensa([f"Padrão das regras ({padrao})"] + regras.FINALIDADES)
        if empresa.get("Finalidade") in regras.FINALIDADES:
            self.finalidade.setCurrentText(empresa["Finalidade"])
        self.finalidade.setToolTip("Finalidade das entradas desta empresa no mapa dos incentivos fiscais.\n"
                                   "Ex.: comércio = Comercialização; geração de energia = Uso e consumo.\n"
                                   "Pode ser ajustada nota a nota no painel.")
        lay.addRow("Finalidade:", self.finalidade)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._validar)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def _validar(self):
        faltando = [c for c, le in self.campos.items() if not le.text().strip()]
        if faltando:
            QMessageBox.warning(self, "Campos obrigatórios", "Preencha: " + ", ".join(faltando))
            return
        self.accept()

    def valores(self):
        v = {c: le.text().strip() for c, le in self.campos.items()}
        v["Finalidade"] = self.finalidade.currentText() if self.finalidade.currentIndex() > 0 else ""
        return v


# ================================================================== cartões
class Cartao(QFrame):
    def __init__(self, titulo, cor):
        """cor: função que devolve a cor de destaque do cartão no tema atual."""
        super().__init__()
        self.setObjectName("cartao")
        self._cor = cor
        lay = QVBoxLayout(self); lay.setContentsMargins(12, 8, 12, 8)
        self.t = QLabel(titulo)
        self.v = QLabel("—")
        self.s = QLabel("")
        lay.addWidget(self.t); lay.addWidget(self.v); lay.addWidget(self.s)
        self.aplicar_tema()

    def aplicar_tema(self):
        cor, suave = self._cor(), tema.cor("suave")
        self.setStyleSheet(f"QFrame#cartao {{ background: {tema.cor('superficie')}; border: 1px solid {tema.cor('borda_suave')};"
                           f" border-left: 5px solid {cor}; border-radius: 6px; }}"
                           f" QLabel {{ border: none; background: transparent; }}")
        self.t.setStyleSheet(f"color:{suave}; font-size:9pt;")
        self.v.setStyleSheet(f"color:{cor}; font-size:18pt; font-weight:700;")
        self.s.setStyleSheet(f"color:{suave}; font-size:8.5pt;")

    def definir(self, valor, sub=""):
        self.v.setText(str(valor)); self.s.setText(sub)


# ================================================================ janela
class Janela(QMainWindow):
    COLS = ["Prioridade", "Dias p/ vistoria", "Conferência XML", "Material", "Data limite", "Nº NF", "Remetente",
            "UF", "Valor (R$)", "Emissão", "PIN", "Transporte", "Situação no portal", "Status interno", "Responsável"]
    COL_CONF, COL_MATERIAL, COL_REMETENTE, COL_TRANSPORTE = 2, 3, 6, 11
    SEM_MATERIAL = "Sem material cadastrado"
    FILTROS_CONF = {"Nota errada": {"erro"}, "Com alerta": {"alerta"}, "OK": {"ok"},
                    "Sem XML": {"sem_xml", "sem_chave", "xml_erro"}}

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Liberação de PIN — SIMNAC/SUFRAMA")
        self.resize(1500, 900)
        tela = QGuiApplication.primaryScreen().availableGeometry()
        if tela.width() < 1500 or tela.height() < 900:      # tela menor: abre maximizada, sem cortar o topo
            self.setWindowState(Qt.WindowMaximized)
        st.garantir_estrutura()
        self.empresas = st.carregar_empresas()
        self.dados_emp = {}
        self.conf = {}            # conferência do XML de cada nota da empresa escolhida (regras.py)
        self.nota_atual = None
        self.xml_atual = None
        self.thread = None
        self.worker = None
        self.usuario = getpass.getuser()
        self._veu = None          # "foto" da tela antiga durante a troca de tema
        self._anim_tema = None

        central = QWidget(); self.setCentralWidget(central)
        raiz = QVBoxLayout(central); raiz.setContentsMargins(10, 8, 10, 8)
        raiz.addWidget(self._barra_topo())

        self.abas = QTabWidget()
        self.abas.addTab(self._aba_painel(), "Painel da empresa")
        self.abas.addTab(self._aba_geral(), "Visão geral")
        self.abas.addTab(self._aba_empresas(), "Empresas")
        self.aba_materiais = tela_materiais.AbaMateriais(self._itens_empresa)
        self.aba_materiais.salvo.connect(self._materiais_alterados)
        self.abas.addTab(self.aba_materiais, "Materiais")
        self.aba_regras = tela_regras.AbaRegras()
        self.aba_regras.salvo.connect(self._regras_alteradas)
        self.abas.addTab(self.aba_regras, "Regras")
        self.w_log = self._aba_log()
        self.abas.addTab(self.w_log, "Log")
        raiz.addWidget(self.abas, 1)

        # ajuda e troca de tema: canto direito da linha das abas (sempre visíveis)
        canto = QWidget(); hc = QHBoxLayout(canto); hc.setContentsMargins(0, 0, 0, 0); hc.setSpacing(6)
        self.bt_ajuda = QPushButton("❓ Ajuda"); self.bt_ajuda.setObjectName("tema")
        self.bt_ajuda.setCursor(Qt.PointingHandCursor)
        self.bt_ajuda.setToolTip("Manual rápido: como usar cada parte do app (F1)")
        self.bt_ajuda.clicked.connect(lambda: self._abrir_ajuda(self._pagina_ajuda_contexto()))
        self.bt_tema = QPushButton(); self.bt_tema.setObjectName("tema"); self.bt_tema.setCursor(Qt.PointingHandCursor)
        self.bt_tema.setToolTip("Alternar entre tema claro e escuro (Ctrl+Shift+T)")
        self.bt_tema.clicked.connect(self._alternar_tema)
        self._texto_bt_tema()
        hc.addWidget(self.bt_ajuda); hc.addWidget(self.bt_tema)
        self.abas.setCornerWidget(canto, Qt.TopRightCorner)

        self.barra_prog = QProgressBar(); self.barra_prog.setVisible(False); self.barra_prog.setMaximumHeight(16)
        self.statusBar().addPermanentWidget(self.barra_prog, 1)

        atalho = QShortcut(QKeySequence("Ctrl+Shift+T"), self)
        atalho.activated.connect(self._alternar_tema)
        atalho_ajuda = QShortcut(QKeySequence("F1"), self)
        atalho_ajuda.activated.connect(lambda: self._abrir_ajuda(self._pagina_ajuda_contexto()))

        self._recarregar_combo()
        if not self.empresas:
            self.abas.setCurrentIndex(2)
            QMessageBox.information(self, "Nenhuma empresa cadastrada",
                                    "Não há empresa cadastrada em Inscricoes_Suframa.json.\n"
                                    "Cadastre a primeira na aba Empresas.")

    # ----------------------------------------------------------- topo
    def _barra_topo(self):
        w = QFrame(); w.setStyleSheet(f"QFrame#topo {{ background:{VERDE}; border-radius:6px; }}")
        w.setObjectName("topo")
        lay = QHBoxLayout(w); lay.setContentsMargins(12, 8, 12, 8)
        tit = QLabel("Liberação de PIN"); tit.setStyleSheet("color:white; font-size:14pt; font-weight:700;")
        lay.addWidget(tit); lay.addSpacing(20)
        lb = QLabel("Empresa:"); lb.setStyleSheet("color:white;"); lay.addWidget(lb)
        self.combo = lista_suspensa(); self.combo.setMinimumWidth(260)
        self.combo.currentIndexChanged.connect(self._trocar_empresa)
        lay.addWidget(self.combo)
        self.lb_atualizacao = QLabel(""); self.lb_atualizacao.setStyleSheet("color:#fdc302; font-weight:600;")
        self.lb_atualizacao.setWordWrap(True)          # quebra em 2 linhas em telas menores
        lay.addWidget(self.lb_atualizacao); lay.addStretch()

        self.chk_oculto = QCheckBox("Navegador oculto"); self.chk_oculto.setStyleSheet("color:white;")
        lay.addWidget(self.chk_oculto)
        self.bt_atualizar = QPushButton("⟳ Atualizar empresa"); self.bt_atualizar.setObjectName("primario")
        self.bt_atualizar.setStyleSheet("QPushButton{background:#fdc302;color:#1f2937;border:none;font-weight:700}")
        self.bt_atualizar.clicked.connect(lambda: self._atualizar([self._empresa_sel()]))
        self.bt_todas = QPushButton("⟳ Atualizar todas")
        self.bt_todas.clicked.connect(lambda: self._atualizar(list(self.empresas)))
        self.bt_cancelar = QPushButton("Cancelar"); self.bt_cancelar.setObjectName("perigo")
        self.bt_cancelar.setVisible(False); self.bt_cancelar.clicked.connect(self._cancelar)
        self.bt_abrir = QPushButton("Abrir no SIMNAC"); self.bt_abrir.clicked.connect(self._abrir_simnac)
        self.bt_excel = QPushButton("Exportar Excel"); self.bt_excel.clicked.connect(self._exportar)
        for b in (self.bt_atualizar, self.bt_todas, self.bt_cancelar, self.bt_abrir, self.bt_excel):
            lay.addWidget(b)
        return w

    # ----------------------------------------------------------- ajuda
    def _pagina_ajuda_contexto(self) -> int:
        """Página da ajuda ligada à aba aberta (a ajuda já abre no assunto, com os tutoriais dele)."""
        atual = self.abas.currentWidget()
        paginas = {self.abas.widget(0): "📋 Painel da empresa", self.abas.widget(1): "🗂 Visão geral",
                   self.abas.widget(2): "🏢 Empresas", self.aba_materiais: "📦 Materiais",
                   self.aba_regras: "✅ Conferência e regras", self.w_log: "🧾 Log"}
        return ajuda.indice_pagina(paginas.get(atual, "👋 Boas-vindas"))

    def _abrir_ajuda(self, topico: int = 0):
        dlg = ajuda.DialogoAjuda(self, topico)
        dlg.exec()
        if dlg.pediu_tutorial:
            QTimer.singleShot(150, lambda: self.iniciar_tutorial(dlg.tutorial_id))

    def iniciar_tutorial(self, tutorial_id="resumo"):
        """Abre um tutorial guiado. tutorial_id: "resumo", "completo", "topico:<id>" ou "sub:<id>:<n>"."""
        if self.thread:
            QMessageBox.information(self, "Tutorial", "Aguarde a atualização em andamento terminar.")
            return
        if getattr(self, "_tutorial", None):
            return
        aba_antes = self.abas.currentIndex()

        def fim():
            self._tutorial = None
            self.abas.setCurrentIndex(aba_antes if aba_antes != self.abas.indexOf(self.w_log) else 0)
        nome, seguinte = "", None
        partes = str(tutorial_id).split(":")
        if partes[0] == "completo":
            passos = tutorial.passos_completo(self)
        elif partes[0] == "topico" and len(partes) == 2:
            passos = tutorial.passos_topico(self, partes[1])
            nome = tutorial.titulo_topico(partes[1])
            prox = tutorial.proximo_topico(partes[1])
            if prox:
                seguinte = (tutorial.titulo_topico(prox), lambda: self.iniciar_tutorial(f"topico:{prox}"))
        elif partes[0] == "sub" and len(partes) == 3:
            passos = tutorial.passos_subtopico(self, partes[1], int(partes[2]))
            nome = tutorial.titulo_topico(partes[1])
            subs = next((e[4] for e in tutorial.ESTRUTURA if e[0] == partes[1]), [])
            n = int(partes[2])
            if n < len(subs):
                nome += f" › {subs[n]}"
            if n + 1 < len(subs):
                seguinte = (subs[n + 1], lambda: self.iniciar_tutorial(f"sub:{partes[1]}:{n + 1}"))
        else:
            passos = tutorial.passos_resumo(self)
        if not passos:
            return
        self._tutorial = tutorial.Tutorial(self, passos, ao_terminar=fim, nome=nome, seguinte=seguinte)
        self._tutorial.iniciar()

    def boas_vindas(self):
        """Primeira abertura: sugere o tutorial guiado. Depois, abre a ajuda só se o usuário pediu."""
        cfg = QSettings("Bemol", "LiberacaoPIN")
        if not cfg.value("tutorial_sugerido", False, type=bool):
            cfg.setValue("tutorial_sugerido", True)
            QTimer.singleShot(400, self._sugerir_tutorial)
        elif ajuda.deve_mostrar_ao_abrir():
            QTimer.singleShot(300, self._abrir_ajuda)

    def _sugerir_tutorial(self):
        caixa = QMessageBox(self)
        caixa.setWindowTitle("Bem-vindo ao Liberação de PIN")
        caixa.setIcon(QMessageBox.Information)
        caixa.setText("<b>Bem-vindo!</b><br><br>Quer fazer um <b>tutorial guiado</b>? O app destaca, passo a passo, "
                      "onde clicar e explica cada parte. O resumo leva cerca de 2 minutos e nada é executado de "
                      "verdade.<br><br>Depois, pela <b>❓ Ajuda</b> (F1), você faz o tutorial por tópico: painel, "
                      "conferência do XML, materiais, regras…")
        b_tut = caixa.addButton("▶ Fazer o tutorial", QMessageBox.AcceptRole)
        b_ajuda = caixa.addButton("Ver a ajuda", QMessageBox.ActionRole)
        caixa.addButton("Agora não", QMessageBox.RejectRole)
        caixa.setDefaultButton(b_tut)
        caixa.exec()
        if caixa.clickedButton() is b_tut:
            self.iniciar_tutorial("resumo")
        elif caixa.clickedButton() is b_ajuda:
            self._abrir_ajuda()

    # ----------------------------------------------------------- tema
    def _texto_bt_tema(self):
        self.bt_tema.setText("🌙 Escuro" if tema.atual() == "claro" else "☀ Claro")

    def _alternar_tema(self):
        """Troca claro/escuro com transição suave: uma foto da tela antiga fica por cima
        e vai sumindo aos poucos, revelando o novo tema por baixo."""
        if self._anim_tema is not None:          # clicou de novo no meio da transição
            self._anim_tema.stop(); self._fim_transicao()
        veu = QLabel(self); veu.setPixmap(self.grab()); veu.setGeometry(self.rect())
        veu.setAttribute(Qt.WA_TransparentForMouseEvents); veu.show(); veu.raise_()
        self._veu = veu

        novo = tema.outro()
        tema.aplicar(QApplication.instance(), novo)
        tema.salvar_preferencia(novo)
        self._aplicar_tema_janela()

        efeito = QGraphicsOpacityEffect(veu); efeito.setOpacity(1.0); veu.setGraphicsEffect(efeito)
        anim = QPropertyAnimation(efeito, b"opacity", self)
        anim.setDuration(650); anim.setStartValue(1.0); anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.InOutCubic)
        anim.finished.connect(self._fim_transicao)
        self._anim_tema = anim
        anim.start()

    def _fim_transicao(self):
        if self._veu is not None:
            self._veu.deleteLater(); self._veu = None
        self._anim_tema = None

    def _aplicar_tema_janela(self):
        """Recolore o que tem cor própria (cartões, rótulos, linhas das tabelas)."""
        self._texto_bt_tema()
        for c in (self.c_total, self.c_crit, self.c_aten, self.c_errada, self.c_transp, self.c_pend):
            c.aplicar_tema()
        self.aviso_vazio.setStyleSheet(f"color:{tema.cor('suave')}; font-size:12pt; padding:30px;")
        self.a_hist.setStyleSheet(f"color:{tema.cor('suave')};font-size:8.5pt")
        self.cf_info.setStyleSheet(f"color:{tema.cor('suave')};")
        self.aba_regras.aplicar_tema()
        self.aba_materiais.aplicar_tema()
        self.m_info.setStyleSheet(f"color:{tema.cor('suave')};")
        self._preencher_tabela()
        self._preencher_geral()

    # ----------------------------------------------------------- painel
    def _aba_painel(self):
        w = QWidget(); lay = QVBoxLayout(w)

        self.aviso_vazio = QLabel(); self.aviso_vazio.setAlignment(Qt.AlignCenter)
        self.aviso_vazio.setStyleSheet(f"color:{tema.cor('suave')}; font-size:12pt; padding:30px;")
        lay.addWidget(self.aviso_vazio)

        cards = QHBoxLayout()
        self.c_total = Cartao("Notas aguardando confirmação", lambda: tema.cor("destaque"))
        self.c_crit = Cartao("Críticas / vencidas (< 30 dias)", lambda: tema.prioridade("critica")[0])
        self.c_aten = Cartao("Atenção (30 a 59 dias)", lambda: tema.prioridade("atencao")[0])
        self.c_errada = Cartao("Notas erradas (conferência XML)", lambda: tema.cor("erro"))
        self.c_transp = Cartao("Transporte não informado", lambda: tema.cor("laranja"))
        self.c_pend = Cartao("Sem ação da equipe", lambda: tema.cor("azul"))
        for c in (self.c_total, self.c_crit, self.c_aten, self.c_errada, self.c_transp, self.c_pend):
            cards.addWidget(c)
        lay.addLayout(cards)

        filtros = QHBoxLayout()
        self.f_busca = QLineEdit(); self.f_busca.setPlaceholderText("Buscar NF, remetente, CNPJ, PIN, chave…")
        self.f_prior = lista_suspensa(["Todas as prioridades"] + [v[2] for v in CORES.values()])
        self.f_status = lista_suspensa(["Todos os status"] + st.STATUS_INTERNOS)
        self.f_conf = lista_suspensa(["Todas as conferências"] + list(self.FILTROS_CONF))
        self.f_conf.setToolTip("Resultado da conferência do XML pelas regras (aba Regras)")
        self.f_mat = lista_suspensa()
        self.f_mat.setToolTip("Notas com o material escolhido (aba Materiais)")
        self._atualizar_filtro_materiais()
        self.f_fora = QCheckBox("Mostrar notas que saíram do portal")
        for x in (self.f_busca, self.f_prior, self.f_status, self.f_conf, self.f_mat, self.f_fora):
            (x.textChanged if isinstance(x, QLineEdit) else
             x.toggled if isinstance(x, QCheckBox) else x.currentIndexChanged).connect(self._preencher_tabela)
        filtros.addWidget(self.f_busca, 2); filtros.addWidget(self.f_prior); filtros.addWidget(self.f_status)
        filtros.addWidget(self.f_conf); filtros.addWidget(self.f_mat); filtros.addWidget(self.f_fora)
        self.bt_xml_lote = QPushButton("⬇ XML pendentes")
        self.bt_xml_lote.setToolTip("Consulta no consultadanfe.com (Envio em Lote, 20 chaves por vez) o XML das notas\n"
                                    "da empresa que ainda não têm XML, e importa todos os campos.")
        self.bt_xml_lote.clicked.connect(self._consultar_xml_lote)
        filtros.addWidget(self.bt_xml_lote)
        lay.addLayout(filtros)

        split = QSplitter(Qt.Horizontal)
        self.tabela = QTableWidget(0, len(self.COLS))
        self.tabela.setHorizontalHeaderLabels(self.COLS)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.setSortingEnabled(True)
        self.tabela.horizontalHeader().setSortIndicator(1, Qt.AscendingOrder)  # mais urgentes primeiro
        hh = self.tabela.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(self.COL_REMETENTE, QHeaderView.Interactive)
        hh.resizeSection(self.COL_REMETENTE, 260)
        self.tabela.setItemDelegate(DelegadoLinhaSelecionada(self.tabela))
        self.tabela.verticalHeader().setDefaultSectionSize(28)  # espaço para a fonte maior da linha selecionada
        self.tabela.itemSelectionChanged.connect(self._selecionar_nota)
        self.tabela.cellDoubleClicked.connect(lambda *_: self._ver_nfe())
        split.addWidget(self.tabela)
        split.addWidget(self._painel_detalhe())
        split.setSizes([980, 500])
        lay.addWidget(split, 1)
        return w

    def _painel_detalhe(self):
        sc = QScrollArea(); sc.setWidgetResizable(True); self.sc_detalhe = sc
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)   # chave de 44 dígitos não fica cortada
        w = QWidget(); sc.setWidget(w)
        lay = QVBoxLayout(w)

        self.d_titulo = QLabel("Selecione uma nota"); self.d_titulo.setWordWrap(True)
        self.d_titulo.setStyleSheet("font-size:12pt; font-weight:700;")
        self.d_badge = QLabel(""); self.d_badge.setAlignment(Qt.AlignLeft)
        lay.addWidget(self.d_titulo); lay.addWidget(self.d_badge)

        # ---- ação da equipe
        g = QGroupBox("Ação da equipe"); fl = QFormLayout(g)
        self.a_status = lista_suspensa(st.STATUS_INTERNOS)
        self.a_resp = QLineEdit()
        self.a_obs = QPlainTextEdit(); self.a_obs.setFixedHeight(70)
        self.a_salvar = QPushButton("Salvar ação"); self.a_salvar.setObjectName("primario")
        self.a_salvar.clicked.connect(self._salvar_acao)
        self.a_hist = QLabel(""); self.a_hist.setWordWrap(True); self.a_hist.setStyleSheet(f"color:{tema.cor('suave')};font-size:8.5pt")
        fl.addRow("Status:", self.a_status); fl.addRow("Responsável:", self.a_resp)
        fl.addRow("Observação:", self.a_obs)
        bts = QHBoxLayout()
        self.bt_copiar = QPushButton("Copiar chave"); self.bt_copiar.clicked.connect(self._copiar_chave)
        bts.addWidget(self.a_salvar); bts.addWidget(self.bt_copiar)
        fl.addRow(bts); fl.addRow(self.a_hist)
        lay.addWidget(g)
        self.grupo_acao = g

        # ---- materiais da nota (cadastro de materiais → finalidade de cada item)
        gm = QGroupBox("Materiais da nota (finalidade de cada item)"); vm = QVBoxLayout(gm); self.grupo_mat = gm
        self.m_tab = QTableWidget(0, 6)
        self.m_tab.setHorizontalHeaderLabels(["Item", "Descrição", "NCM", "Valor unit.", "Material", "Finalidade"])
        self.m_tab.verticalHeader().setVisible(False)
        self.m_tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.m_tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.m_tab.setSelectionMode(QAbstractItemView.SingleSelection)
        self.m_tab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.m_tab.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.m_tab.setMinimumHeight(110); self.m_tab.setMaximumHeight(190)
        self.m_tab.cellDoubleClicked.connect(lambda *_: self._cadastrar_material_item())
        self.m_info = QLabel(""); self.m_info.setWordWrap(True)
        self.m_info.setStyleSheet(f"color:{tema.cor('suave')};")
        self.bt_mat_item = QPushButton("Cadastrar material do item selecionado")
        self.bt_mat_item.setToolTip("Abre um material novo com o NCM, o código e a descrição do item.\n"
                                    "Ao salvar, a finalidade passa a valer para este e para os próximos itens iguais.")
        self.bt_mat_item.clicked.connect(self._cadastrar_material_item)
        hm = QHBoxLayout(); hm.addWidget(self.bt_mat_item); hm.addStretch()
        vm.addWidget(self.m_tab); vm.addWidget(self.m_info); vm.addLayout(hm)
        lay.addWidget(gm)

        # ---- conferência do XML (regras + mapa dos incentivos)
        gc = QGroupBox("Conferência do XML (regras e mapa dos incentivos)"); vc = QVBoxLayout(gc); self.grupo_conf = gc
        self.cf_estado = QLabel(""); self.cf_estado.setWordWrap(True)
        hf = QHBoxLayout(); hf.setSpacing(6)
        hf.addWidget(QLabel("Finalidade da entrada:"))
        self.cf_finalidade = lista_suspensa()
        self.cf_finalidade.setToolTip("Finalidade desta nota no mapa dos incentivos.\n“Automática” usa o material de "
                                      "cada item e, sem material, a finalidade da empresa.\nEscolher uma finalidade "
                                      "aqui vale para todos os itens desta nota.")
        self.cf_finalidade.currentIndexChanged.connect(self._finalidade_nota_mudou)
        hf.addWidget(self.cf_finalidade, 1)
        self.cf_info = QLabel(""); self.cf_info.setWordWrap(True)
        self.cf_info.setStyleSheet(f"color:{tema.cor('suave')};")
        self.cf_lista = QLabel(""); self.cf_lista.setWordWrap(True); self.cf_lista.setTextFormat(Qt.RichText)
        self.cf_lista.setTextInteractionFlags(Qt.TextSelectableByMouse)
        hb = QHBoxLayout()
        self.bt_nota_errada = QPushButton("Registrar como Nota errada")
        self.bt_nota_errada.setToolTip("Grava em “Ação da equipe” o status “Nota errada — solicitar carta de correção”\n"
                                       "com os problemas encontrados na observação.")
        self.bt_nota_errada.clicked.connect(self._registrar_nota_errada)
        self.bt_carta = QPushButton("Texto da carta de correção")
        self.bt_carta.setToolTip("Monta o texto para pedir a carta de correção ao fornecedor (para copiar no e-mail)")
        self.bt_carta.clicked.connect(self._carta_correcao)
        hb.addWidget(self.bt_nota_errada); hb.addWidget(self.bt_carta)
        vc.addWidget(self.cf_estado); vc.addLayout(hf); vc.addWidget(self.cf_info); vc.addWidget(self.cf_lista)
        vc.addLayout(hb)
        lay.addWidget(gc)

        # ---- XML da NF-e
        gx = QGroupBox("XML da NF-e"); vx = QVBoxLayout(gx); self.grupo_xml = gx
        self.x_info = QLabel(""); self.x_info.setWordWrap(True)
        hx = QGridLayout(); hx.setHorizontalSpacing(6); hx.setVerticalSpacing(6)
        self.bt_ver_nfe = QPushButton("Ver NF-e completa"); self.bt_ver_nfe.setObjectName("primario")
        self.bt_ver_nfe.setToolTip("Resumo, itens com impostos e todos os campos lidos do XML (ou duplo clique na nota)")
        self.bt_ver_nfe.clicked.connect(self._ver_nfe)
        self.bt_consultar_xml = QPushButton("Consultar XML")
        self.bt_consultar_xml.setToolTip("Consulta o XML desta nota no consultadanfe.com e importa os campos")
        self.bt_consultar_xml.clicked.connect(self._consultar_xml_nota)
        self.bt_xml = QPushButton("Abrir XML"); self.bt_xml.clicked.connect(self._abrir_xml)
        self.bt_pasta_xml = QPushButton("Abrir pasta"); self.bt_pasta_xml.clicked.connect(self._abrir_pasta_xml)
        for n, b in enumerate((self.bt_ver_nfe, self.bt_consultar_xml, self.bt_xml, self.bt_pasta_xml)):
            hx.addWidget(b, n // 2, n % 2)
        self.x_resumo = QLabel(""); self.x_resumo.setWordWrap(True); self.x_resumo.setTextFormat(Qt.RichText)
        self.x_resumo.setTextInteractionFlags(Qt.TextSelectableByMouse)
        vx.addWidget(self.x_info); vx.addLayout(hx); vx.addWidget(self.x_resumo)
        lay.addWidget(gx)

        # ---- dados da nota
        g2 = QGroupBox("Dados da NF-e (Visualizar Itens)")
        self.d_grid = QGridLayout(g2); self.d_grid.setColumnStretch(1, 1)
        lay.addWidget(g2)

        g3 = QGroupBox("Informações complementares")
        l3 = QVBoxLayout(g3)
        self.d_info = QPlainTextEdit(); self.d_info.setReadOnly(True); self.d_info.setFixedHeight(110)
        l3.addWidget(self.d_info)
        lay.addWidget(g3)

        g4 = QGroupBox("Itens da nota")
        l4 = QVBoxLayout(g4)
        self.d_itens = QTableWidget(0, 0); self.d_itens.verticalHeader().setVisible(False)
        self.d_itens.setEditTriggers(QAbstractItemView.NoEditTriggers); self.d_itens.setMinimumHeight(140)
        l4.addWidget(self.d_itens)
        lay.addWidget(g4)
        lay.addStretch()
        for grupo in w.findChildren(QGroupBox):      # cada grupo mantém a altura que precisa: o painel rola
            grupo.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self._habilitar_detalhe(False)
        return sc

    # ----------------------------------------------------------- visão geral
    def _aba_geral(self):
        w = QWidget(); lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Duplo clique numa empresa para abrir o painel dela."))
        self.t_geral = QTableWidget(0, 9)
        self.t_geral.setHorizontalHeaderLabels(["Empresa", "Inscrição Suframa", "Notas no portal", "Críticas/vencidas",
                                                "Atenção", "Notas erradas (XML)", "Transporte pendente",
                                                "Valor total (R$)", "Última atualização"])
        self.t_geral.verticalHeader().setVisible(False)
        self.t_geral.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_geral.setSortingEnabled(True)
        self.t_geral.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.t_geral.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.t_geral.cellDoubleClicked.connect(self._abrir_da_geral)
        lay.addWidget(self.t_geral)
        return w

    # ----------------------------------------------------------- cadastro
    def _aba_empresas(self):
        w = QWidget(); lay = QVBoxLayout(w)
        lay.addWidget(QLabel(f"Cadastro salvo em: {st.ARQ_INSCRICOES}"))
        self.t_emp = QTableWidget(0, 5)
        self.t_emp.setHorizontalHeaderLabels(["Empresa", "Inscrição Suframa", "Login", "Senha", "Finalidade"])
        self.t_emp.verticalHeader().setVisible(False)
        self.t_emp.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_emp.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t_emp.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.t_emp.cellDoubleClicked.connect(lambda *_: self._editar_empresa())
        lay.addWidget(self.t_emp)
        bts = QHBoxLayout()
        b1 = QPushButton("+ Nova empresa"); b1.setObjectName("primario"); b1.clicked.connect(self._nova_empresa)
        self.bt_nova_emp = b1
        b2 = QPushButton("Editar"); b2.clicked.connect(self._editar_empresa)
        b3 = QPushButton("Excluir"); b3.setObjectName("perigo"); b3.clicked.connect(self._excluir_empresa)
        bts.addWidget(b1); bts.addWidget(b2); bts.addWidget(b3); bts.addStretch()
        lay.addLayout(bts)
        return w

    def _aba_log(self):
        w = QWidget(); lay = QVBoxLayout(w)
        self.t_log = QPlainTextEdit(); self.t_log.setReadOnly(True)
        self.t_log.setFont(QFont("Consolas", 9))
        lay.addWidget(self.t_log)
        return w

    # =========================================================== dados/tela
    def _empresa_sel(self):
        i = self.combo.currentIndex()
        return self.empresas[i] if 0 <= i < len(self.empresas) else None

    def _recarregar_combo(self, manter=None):
        manter = manter or (self._empresa_sel() or {}).get("Inscricao Suframa")
        self.combo.blockSignals(True); self.combo.clear()
        for e in self.empresas:
            self.combo.addItem(f"{e['Empresa']}  ·  {e['Inscricao Suframa']}")
        idx = next((i for i, e in enumerate(self.empresas) if e["Inscricao Suframa"] == manter), 0)
        self.combo.setCurrentIndex(idx if self.empresas else -1)
        self.combo.blockSignals(False)
        self._preencher_cadastro()
        self._trocar_empresa()
        self._preencher_geral()

    def _trocar_empresa(self, *_):
        emp = self._empresa_sel()
        tem = emp is not None
        for b in (self.bt_atualizar, self.bt_abrir, self.bt_excel):
            b.setEnabled(tem and self.thread is None)
        self.bt_todas.setEnabled(bool(self.empresas) and self.thread is None)
        if not tem:
            self.dados_emp = {}
            self.lb_atualizacao.setText("")
            self.aviso_vazio.setText("Nenhuma empresa cadastrada — cadastre na aba Empresas.")
            self.aviso_vazio.setVisible(True)
        else:
            self.dados_emp = st.carregar_dados_empresa(emp)
            ult = self.dados_emp.get("ultima_atualizacao")
            self.lb_atualizacao.setText(f"Última atualização: {st.formatar_data_hora(ult)}")
            if not ult:
                self.aviso_vazio.setText("Esta empresa ainda não foi consultada — clique em “Atualizar empresa”.")
            self.aviso_vazio.setVisible(not ult)
        self._preencher_tabela()

    def _notas(self):
        return self.dados_emp.get("notas", []) if self.dados_emp else []

    def _preencher_tabela(self, *_):
        acomp = st.carregar_acompanhamento()
        notas = self._notas()
        ativas = [n for n in notas if n.get("presente_no_portal", True)]
        emp_sel = self._empresa_sel()
        self.conf = regras.conferir_empresa(emp_sel, notas, acomp) if emp_sel and notas else {}

        # cartões
        pr = [st.prioridade(n) for n in ativas]
        crit = sum(p in ("critica", "vencida") for p in pr)
        aten = pr.count("atencao")
        val = sum(st.br_para_float(n["grid"].get("Valor da Nota")) for n in ativas)
        val_crit = sum(st.br_para_float(n["grid"].get("Valor da Nota")) for n, p in zip(ativas, pr)
                       if p in ("critica", "vencida"))
        transp = sum(st.transporte_pendente(n) for n in ativas)
        sem_acao = sum(acomp.get(n.get("id"), {}).get("status", "Pendente") == "Pendente" for n in ativas)
        self.c_total.definir(len(ativas), f"R$ {st.float_para_br(val)}")
        self.c_crit.definir(crit, f"R$ {st.float_para_br(val_crit)}")
        self.c_aten.definir(aten)
        estados = [self.conf.get(n.get("id"), {}).get("estado") for n in ativas]
        sem_xml = sum(e in ("sem_xml", "sem_chave", "xml_erro") for e in estados)
        self.c_errada.definir(estados.count("erro"), f"{estados.count('alerta')} com alerta · {sem_xml} sem XML")
        self.c_transp.definir(transp)
        self.c_pend.definir(sem_acao, "status “Pendente”")

        # filtros
        busca = self.f_busca.text().strip().lower()
        prior_txt = self.f_prior.currentText()
        prior_sel = next((k for k, v in CORES.items() if v[2] == prior_txt), None)
        status_sel = self.f_status.currentText() if self.f_status.currentIndex() > 0 else None
        conf_sel = self.FILTROS_CONF.get(self.f_conf.currentText()) if self.f_conf.currentIndex() > 0 else None
        mat_sel = self.f_mat.currentText() if self.f_mat.currentIndex() > 0 else None
        mostrar_fora = self.f_fora.isChecked()

        pend = len(st.chaves_sem_xml(emp_sel, self.dados_emp)) if emp_sel and self.dados_emp else 0
        self.bt_xml_lote.setText(f"⬇ XML pendentes ({pend})")
        self.bt_xml_lote.setEnabled(pend > 0 and self.thread is None)

        id_sel = self.nota_atual.get("id") if self.nota_atual else None
        self.tabela.setSortingEnabled(False)
        self.tabela.setRowCount(0)
        for n in notas:
            p = st.prioridade(n)
            if p == "fora" and not mostrar_fora and prior_sel != "fora":
                continue
            if prior_sel and p != prior_sel:
                continue
            a = acomp.get(n.get("id"), {})
            status = a.get("status", "Pendente")
            if status_sel and status != status_sel:
                continue
            cf = self.conf.get(n.get("id"), {})
            if conf_sel and cf.get("estado") not in conf_sel:
                continue
            if mat_sel and not ((mat_sel == self.SEM_MATERIAL and cf.get("sem_material")) or
                                mat_sel in cf.get("materiais", [])):
                continue
            g, d = n.get("grid", {}), n.get("detalhe", {})
            if busca:
                alvo = " ".join([*g.values(), d.get("Nº Chave de Acesso", ""), st.so_digitos(g.get("CNPJ do remetente"))]).lower()
                if busca not in alvo:
                    continue
            dias = st.dias_restantes(n)
            r = self.tabela.rowCount(); self.tabela.insertRow(r)
            (cor_txt, cor_fundo), rotulo = tema.prioridade(p), CORES[p][2]
            valores = [
                Item(rotulo, ORDEM_PRIOR[p]),
                Item("" if dias is None else dias, 99999 if dias is None else dias, Qt.AlignCenter),
                Item(regras.rotulo_estado(cf), regras.ordem_estado(cf)),
                Item(regras.rotulo_materiais(cf)),
                Item(g.get("Data Limite da Vistoria", ""), chave_data(g.get("Data Limite da Vistoria")), Qt.AlignCenter),
                Item(g.get("Nº Nota Fiscal", ""), int(st.so_digitos(g.get("Nº Nota Fiscal")) or 0)),
                Item(g.get("Razão Social", "")),
                Item(g.get("UF", ""), alinhar=Qt.AlignCenter),
                Item(g.get("Valor da Nota", ""), st.br_para_float(g.get("Valor da Nota")), Qt.AlignRight),
                Item(g.get("Data de Emissão", ""), chave_data(g.get("Data de Emissão")), Qt.AlignCenter),
                Item(g.get("PIN", "")),
                Item("Pendente" if st.transporte_pendente(n) else (g.get("Dados de Transporte") or "OK")),
                Item(d.get("Situação", "") or ("⚠ " + n.get("erro_detalhe", "") if n.get("erro_detalhe") else "")),
                Item(status),
                Item(a.get("responsavel", "")),
            ]
            for c, it in enumerate(valores):
                it.setBackground(QColor(cor_fundo))
                if c in (0, 1):
                    it.setForeground(QColor(cor_txt)); f = it.font(); f.setBold(True); it.setFont(f)
                if c == self.COL_TRANSPORTE and st.transporte_pendente(n):
                    it.setForeground(QColor(tema.cor("laranja")))
                if c == self.COL_CONF:
                    self._colorir_conf(it, cf)
                if c == self.COL_MATERIAL and "itens_info" in cf:
                    cor = tema.cor("laranja") if not cf.get("materiais") else tema.cor("texto")
                    it.setForeground(QColor(cor))
                    it.setToolTip("\n".join(f"Item {i['n']}: {i['xProd'][:40]} → {i['material'] or 'sem material'}"
                                            f" · {i['finalidade']}" for i in cf["itens_info"][:15]))
                if p == "fora":
                    f = it.font(); f.setItalic(True); it.setFont(f)
                self.tabela.setItem(r, c, it)
            valores[0].setData(Qt.UserRole + 1, n.get("id"))
        self.tabela.setSortingEnabled(True)

        # mantém a seleção
        self.nota_atual = None
        for r in range(self.tabela.rowCount()):
            if self.tabela.item(r, 0).data(Qt.UserRole + 1) == id_sel:
                self.tabela.selectRow(r)
                break
        if self.nota_atual is None:
            self._mostrar_detalhe(None)
        if self.abas.currentWidget() is self.aba_materiais:
            self.aba_materiais.atualizar_itens()

    def _cor_conf(self, estado):
        return {"erro": tema.cor("erro"), "alerta": tema.cor("laranja"), "xml_erro": tema.cor("laranja"),
                "ok": tema.cor("destaque")}.get(estado, tema.cor("suave"))

    def _colorir_conf(self, it, cf):
        it.setForeground(QColor(self._cor_conf(cf.get("estado"))))
        if cf.get("estado") in ("erro", "alerta"):
            f = it.font(); f.setBold(True); it.setFont(f)
            it.setToolTip(regras.resumo_ocorrencias(cf))

    def _selecionar_nota(self):
        linhas = self.tabela.selectionModel().selectedRows()
        if not linhas:
            return
        nid = self.tabela.item(linhas[0].row(), 0).data(Qt.UserRole + 1)
        nota = next((n for n in self._notas() if n.get("id") == nid), None)
        self._mostrar_detalhe(nota)

    def _habilitar_detalhe(self, on):
        for w in (self.a_status, self.a_resp, self.a_obs, self.a_salvar, self.bt_copiar, self.cf_finalidade,
                  self.bt_mat_item):
            w.setEnabled(on)
        if not on:
            self.bt_nota_errada.setEnabled(False); self.bt_carta.setEnabled(False)

    def _mostrar_detalhe(self, nota):
        self.nota_atual = nota
        while self.d_grid.count():
            it = self.d_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.d_itens.clear(); self.d_itens.setRowCount(0); self.d_itens.setColumnCount(0)
        self.d_info.clear()
        self._atualizar_xml(nota)
        self._mostrar_materiais(nota)
        self._mostrar_conferencia(nota)
        if not nota:
            self.d_titulo.setText("Selecione uma nota"); self.d_badge.setText(""); self.a_hist.setText("")
            self._habilitar_detalhe(False)
            return
        self._habilitar_detalhe(True)
        g, d = nota.get("grid", {}), nota.get("detalhe", {})
        p = st.prioridade(nota); dias = st.dias_restantes(nota)
        (cor_txt, cor_fundo), rot = tema.prioridade(p), CORES[p][2]
        self.d_titulo.setText(f"NF {g.get('Nº Nota Fiscal', '')} — {g.get('Razão Social', '')}")
        extra = f" · {dias} dia(s) para a vistoria (limite {g.get('Data Limite da Vistoria', '')})" if dias is not None else ""
        if p == "fora":
            extra = f" · saiu do portal em {st.formatar_data_hora(nota.get('saiu_do_portal_em'))}"
        self.d_badge.setText(f"{rot}{extra}")
        self.d_badge.setStyleSheet(f"background:{cor_fundo}; color:{cor_txt}; font-weight:600; padding:5px 8px;"
                                   f" border:1px solid {cor_txt}; border-radius:4px;")

        a = st.carregar_acompanhamento().get(nota.get("id"), {})
        self.a_status.setCurrentText(a.get("status", "Pendente"))
        self.a_resp.setText(a.get("responsavel", "") or self.usuario)
        self.a_obs.setPlainText(a.get("observacao", ""))
        hist = a.get("historico", [])[-4:]
        self.a_hist.setText("Histórico: " + " | ".join(
            f"{st.formatar_data_hora(h['em'])} {h['status']} ({h['responsavel']})" for h in reversed(hist))
            if hist else "Sem ações registradas.")

        campos = [
            ("PIN", g.get("PIN")),
            ("Nº Chave de Acesso", st.so_digitos(d.get("Nº Chave de Acesso"))),
            ("Situação", d.get("Situação")), ("CNPJ Remetente", g.get("CNPJ do remetente")),
            ("UF Origem", d.get("UF Origem") or g.get("UF")),
            ("Data de Emissão", g.get("Data de Emissão")), ("Valor Total Nota", g.get("Valor da Nota")),
            ("Data Limite de Vistoria", g.get("Data Limite da Vistoria")),
            ("Data Desembaraço Sefaz Destino", d.get("Data Desembaraço Sefaz Destino")),
            ("Setor", g.get("Setor")), ("Qtde de Itens", g.get("Qtd de Itens")),
            ("Dados de Transporte", g.get("Dados de Transporte")),
            ("Carta de Correção (Inscrição)", g.get("Carta de Correção Eletrônica da Inscrição Cadastral")),
            ("Inscrição Suframa Destinatário", d.get("Número de Inscrição na Suframa do Destinatário")),
            ("ICMS Desonerado (total)", d.get("Indicação do Valor Total do ICMS Desonerado")),
            ("ICMS Desonerado 7-Suframa", d.get('Indicação do Valor do ICMS Desonerado pelo Motivo "7-Suframa"')),
            ("Extraído em", st.formatar_data_hora(nota.get("atualizado_em"))),
        ]
        i = 0
        for k, v in campos:
            lk = QLabel(k + ":"); lk.setStyleSheet(f"color:{tema.cor('suave')};")
            if k == "Nº Chave de Acesso" and v:           # 44 dígitos: linha própria, para não alargar o painel
                self.d_grid.addWidget(lk, i, 0, 1, 2); i += 1
                self.d_grid.addWidget(self._campo_chave(v), i, 0, 1, 2); i += 1
                continue
            lv = QLabel(v or "—"); lv.setWordWrap(True); lv.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.d_grid.addWidget(lk, i, 0, Qt.AlignTop); self.d_grid.addWidget(lv, i, 1); i += 1
        if nota.get("erro_detalhe"):
            le = QLabel("⚠ Detalhe não lido: " + nota["erro_detalhe"]); le.setStyleSheet(f"color:{tema.cor('erro')};")
            le.setWordWrap(True); self.d_grid.addWidget(le, i, 0, 1, 2)

        info = d.get("Informações Complementares de Interesse do Contribuinte", "")
        fisco = d.get("Informações Adicionais de Interesse do Fisco", "")
        texto = info.replace("$$", "\n").strip()
        if fisco:
            texto = "FISCO:\n" + fisco.replace("$$", "\n") + "\n\nCONTRIBUINTE:\n" + texto
        self.d_info.setPlainText(texto)

        itens = nota.get("itens", [])
        if itens:
            cols = list(itens[0].keys())
            self.d_itens.setColumnCount(len(cols)); self.d_itens.setHorizontalHeaderLabels(cols)
            self.d_itens.setRowCount(len(itens))
            for r, it in enumerate(itens):
                for c, k in enumerate(cols):
                    self.d_itens.setItem(r, c, QTableWidgetItem(it.get(k, "")))
            self.d_itens.resizeColumnsToContents()

    def _atualizar_xml(self, nota):
        """Mostra se o XML da nota já está na pasta, quando foi baixado e um resumo dos campos importados."""
        emp = self._empresa_sel()
        caminho, em = (None, None)
        chave = st.so_digitos((nota or {}).get("detalhe", {}).get("Nº Chave de Acesso"))
        if nota and emp and chave:
            caminho, em = st.xml_da_nota(emp, chave)
        self.xml_atual = caminho
        self.dados_xml_atual = st.dados_xml(emp, chave) if caminho else None
        livre = self.thread is None
        if not nota:
            self.x_info.setText(""); self.x_info.setStyleSheet("")
        elif caminho:
            self.x_info.setText(f"✔ Baixado em {st.formatar_data_hora(em)}")
            self.x_info.setStyleSheet(f"color:{tema.cor('destaque')}; font-weight:600;")
            self.x_info.setToolTip(str(caminho))
        else:
            self.x_info.setText("XML ainda não baixado — clique em “Consultar XML” (ou ele é baixado na próxima "
                                "atualização da empresa)." if chave else "Sem chave de acesso: não é possível baixar o XML.")
            self.x_info.setStyleSheet(f"color:{tema.cor('suave')};")
            self.x_info.setToolTip("")
        self.bt_consultar_xml.setText("Consultar de novo" if caminho else "Consultar XML")
        self.bt_consultar_xml.setEnabled(bool(nota and emp and len(chave) == 44 and livre))
        self.bt_ver_nfe.setEnabled(bool(self.dados_xml_atual and not self.dados_xml_atual.get("erro")))
        self.bt_xml.setEnabled(caminho is not None)
        self.bt_pasta_xml.setEnabled(bool(nota and emp))
        self.x_resumo.setText(self._html_resumo_xml(self.dados_xml_atual))
        self.x_resumo.setVisible(bool(self.dados_xml_atual))

    def _html_resumo_xml(self, d):
        """Principais campos do XML, para conferir sem abrir a janela da NF-e."""
        if not d:
            return ""
        if d.get("erro"):
            return f"<span style='color:{tema.cor('erro')}'>⚠ {html.escape(d['erro'])}</span>"
        a = d.get("arvore", {}); ide, emit, dest = a.get("ide", {}), a.get("emit", {}), a.get("dest", {})
        tot = a.get("total", {}).get("ICMSTot", {}) if isinstance(a.get("total"), dict) else {}
        prot = d.get("protocolo", {})
        itens = d.get("itens", [])
        cfops = sorted({it.get("CFOP", "") for it in itens if it.get("CFOP")})
        ncms = sorted({it.get("NCM", "") for it in itens if it.get("NCM")})
        linhas = [
            ("Emitente", f"{emit.get('xNome', '')} — {nfe_xml.formatar('CNPJ', emit.get('CNPJ') or emit.get('CPF', ''))}"
                         f" — IE {emit.get('IE', '')} ({_uf_emit(emit)})"),
            ("Destinatário", f"{dest.get('xNome', '')} — SUFRAMA {dest.get('ISUF', '—')}"),
            ("NF / série", f"{ide.get('nNF', '')} / {ide.get('serie', '')} — emitida em "
                           f"{nfe_xml.formatar('dhEmi', ide.get('dhEmi', ''))}"),
            ("Natureza", ide.get("natOp", "")),
            ("CFOP / NCM", f"{', '.join(cfops)} / {', '.join(ncms[:6])}{' …' if len(ncms) > 6 else ''}"),
            ("Itens", str(len(itens))),
            ("Valor da NF-e", "R$ " + nfe_xml.formatar("vNF", tot.get("vNF", ""))),
            ("ICMS / desonerado", f"R$ {nfe_xml.formatar('vICMS', tot.get('vICMS', '0.00'))} / "
                                  f"R$ {nfe_xml.formatar('vICMSDeson', tot.get('vICMSDeson', '0.00'))}"),
            ("Frete", nfe_xml.formatar("modFrete", a.get("transp", {}).get("modFrete", "") if isinstance(a.get("transp"), dict) else "")),
            ("Protocolo", f"{prot.get('nProt', '')} — {prot.get('xMotivo', '')}" if prot else ""),
        ]
        suave = tema.cor("suave")
        corpo = "".join(f"<tr><td style='color:{suave}; padding-right:8px; white-space:nowrap'>{html.escape(k)}:</td>"
                        f"<td>{html.escape(v)}</td></tr>" for k, v in linhas if v and v.strip(" —/"))
        return f"<table cellspacing='0' cellpadding='1'>{corpo}</table>"

    # ----------------------------------------------------------- conferência do XML
    def _mostrar_conferencia(self, nota):
        """Resultado das regras para a nota: estado, enquadramento no mapa e cada ocorrência com a ação sugerida."""
        emp = self._empresa_sel()
        cf = self.conf.get(nota.get("id"), {}) if nota else {}
        self.cf_finalidade.blockSignals(True)
        self.cf_finalidade.clear()
        if not nota or not emp:
            self.cf_finalidade.blockSignals(False)
            self.cf_estado.setText(""); self.cf_info.setText(""); self.cf_lista.setText("")
            self.bt_nota_errada.setEnabled(False); self.bt_carta.setEnabled(False)
            return
        dados = regras.carregar()
        fin_emp, fonte = regras.finalidade_efetiva(emp, "", {}, dados)
        self.cf_finalidade.addItem(f"Automática (material do item; sem material: {fin_emp}"
                                   f"{' — padrão das regras' if fonte == 'padrão' else ' — da empresa'})", "")
        for f in regras.FINALIDADES:
            self.cf_finalidade.addItem(f, f)
        propria = st.carregar_acompanhamento().get(nota.get("id"), {}).get("finalidade", "")
        self.cf_finalidade.setCurrentIndex(max(self.cf_finalidade.findData(propria), 0))
        self.cf_finalidade.blockSignals(False)

        estado = cf.get("estado")
        erros = [o for o in cf.get("ocorrencias", []) if o["resultado"] == "erro"]
        alertas = [o for o in cf.get("ocorrencias", []) if o["resultado"] == "alerta"]
        textos = {
            "erro": f"✖ Nota errada — {len(erros)} problema(s): solicitar carta de correção ao fornecedor"
                    + (f" · {len(alertas)} alerta(s)" if alertas else ""),
            "alerta": f"⚠ {len(alertas)} alerta(s) para verificar",
            "ok": "✔ XML conferido: nenhuma regra apontou problema",
            "sem_xml": "Sem XML: baixe o XML (“Consultar XML”) para conferir a nota",
            "sem_chave": "Sem chave de acesso: não é possível conferir o XML",
            "xml_erro": f"⚠ {cf.get('erro', 'XML não pôde ser lido')}",
        }
        cor = self._cor_conf(estado)
        self.cf_estado.setText(textos.get(estado, ""))
        fundo = tema.prioridade("critica")[1] if estado == "erro" else tema.cor("alternada")
        self.cf_estado.setStyleSheet(f"color:{cor}; font-weight:700; background:{fundo}; padding:5px 8px;"
                                     f" border:1px solid {cor}; border-radius:4px;")
        if cf.get("localidade"):
            loc = regras.NOMES_LOCALIDADE.get(cf["localidade"], cf["localidade"])
            self.cf_info.setText(f"Destinatário: {loc} · operação {'interestadual' if cf.get('interestadual') == 'Sim' else 'interna'}"
                                 f" · SUFRAMA no XML: {cf.get('isuf') or '—'} · enquadramento: "
                                 f"{', '.join(cf.get('enquadramento', [])) or '—'}")
        else:
            self.cf_info.setText(f"Finalidade usada: {cf.get('finalidade', fin_emp)}")
        partes = []
        for o in cf.get("ocorrencias", []):
            c = tema.cor("erro") if o["resultado"] == "erro" else tema.cor("laranja")
            marca = "✖" if o["resultado"] == "erro" else "⚠"
            dets = "".join(f"<div style='margin-left:14px'>• {html.escape(d)}</div>" for d in o["detalhes"][:12])
            if len(o["detalhes"]) > 12:
                dets += f"<div style='margin-left:14px'>… e mais {len(o['detalhes']) - 12} item(ns)</div>"
            acao = (f"<div style='margin-left:14px; color:{c}'><i>→ {html.escape(o['acao'])}</i></div>"
                    if o.get("acao") else "")
            partes.append(f"<div style='margin-top:4px'><b style='color:{c}'>{marca} {html.escape(o['nome'])}</b>"
                          f"</div>{dets}{acao}")
        self.cf_lista.setText("".join(partes))
        self.cf_lista.setVisible(bool(partes))
        self.bt_nota_errada.setEnabled(estado == "erro")
        self.bt_carta.setEnabled(estado == "erro")

    def _finalidade_nota_mudou(self, *_):
        if not self.nota_atual:
            return
        st.salvar_finalidade_nota(self.nota_atual["id"], self.cf_finalidade.currentData() or "")
        self.statusBar().showMessage("Finalidade da nota salva — conferência refeita.", 3000)
        self._preencher_tabela()
        self._preencher_geral()

    def _registrar_nota_errada(self):
        """Ação da equipe = Nota errada, com os problemas da conferência na observação."""
        if not self.nota_atual:
            return
        cf = self.conf.get(self.nota_atual.get("id"), {})
        problemas = regras.resumo_ocorrencias(cf, so_erros=True)
        obs = self.a_obs.toPlainText().strip()
        bloco = f"Conferência do XML ({datetime.now():%d/%m/%Y}):\n{problemas}"
        if problemas and problemas not in obs:
            obs = f"{obs}\n\n{bloco}".strip()
        self.a_status.setCurrentText(st.STATUS_NOTA_ERRADA)
        self.a_obs.setPlainText(obs)
        if not self.a_resp.text().strip():
            self.a_resp.setText(self.usuario)
        self._salvar_acao()
        self.statusBar().showMessage("Nota registrada como “Nota errada — solicitar carta de correção”.", 5000)

    def _carta_correcao(self):
        if not self.nota_atual:
            return
        cf = self.conf.get(self.nota_atual.get("id"), {})
        texto = regras.texto_carta_correcao(cf, getattr(self, "dados_xml_atual", None), self.nota_atual)
        dlg = QDialog(self); dlg.setWindowTitle("Pedido de carta de correção")
        dlg.resize(820, 560)
        v = QVBoxLayout(dlg)
        v.addWidget(QLabel("Texto para enviar ao fornecedor (pode editar antes de copiar):"))
        ed = QPlainTextEdit(texto); v.addWidget(ed, 1)
        h = QHBoxLayout()
        b_cp = QPushButton("Copiar texto"); b_cp.setObjectName("primario")
        b_cp.clicked.connect(lambda: self._copiar_texto(ed.toPlainText(), "Texto copiado") or
                             b_cp.setText("✔ Copiado"))
        b_f = QPushButton("Fechar"); b_f.clicked.connect(dlg.accept)
        h.addStretch(); h.addWidget(b_cp); h.addWidget(b_f); v.addLayout(h)
        dlg.exec()

    # ----------------------------------------------------------- materiais
    def _itens_empresa(self) -> list[dict]:
        """Itens dos XML da empresa escolhida (alimenta a aba Materiais)."""
        itens = []
        for n in self._notas():
            cf = self.conf.get(n.get("id"), {})
            for i in cf.get("itens_info", []):
                itens.append({**i, "nf": n.get("grid", {}).get("Nº Nota Fiscal", "")})
        return itens

    def _atualizar_filtro_materiais(self):
        atual = self.f_mat.currentText()
        self.f_mat.blockSignals(True)
        self.f_mat.clear()
        self.f_mat.addItems(["Todos os materiais", self.SEM_MATERIAL] +
                            [m["nome"] for m in materiais.carregar() if m.get("ativo", True)])
        i = self.f_mat.findText(atual)
        self.f_mat.setCurrentIndex(i if i >= 0 else 0)
        self.f_mat.blockSignals(False)

    def _mostrar_materiais(self, nota):
        cf = self.conf.get(nota.get("id"), {}) if nota else {}
        itens = cf.get("itens_info", [])
        self.m_tab.setRowCount(0)
        fontes = {"material": "pelo material", "nota": "escolhida na nota", "empresa": "da empresa",
                  "padrão": "padrão das regras"}
        for i in itens:
            r = self.m_tab.rowCount(); self.m_tab.insertRow(r)
            v = materiais.numero(i.get("vUnCom"))
            mt = Item(i["material"] or "Não cadastrado")
            mt.setForeground(QColor(tema.cor("destaque") if i["material"] else tema.cor("laranja")))
            fin = Item(i["finalidade"])
            fin.setToolTip(f"Finalidade {fontes.get(i['fonte'], '')}" +
                           (f" — {i['motivo_material']}" if i.get("motivo_material") else ""))
            if i["fonte"] == "material":
                f = fin.font(); f.setBold(True); fin.setFont(f)
            desc = Item(i["xProd"]); desc.setToolTip(f"{i['xProd']}\nCódigo: {i['cProd']}")
            celulas = [Item(i["n"], alinhar=Qt.AlignCenter), desc, Item(i["NCM"]),
                       Item(materiais.moeda(v), alinhar=Qt.AlignRight), mt, fin]
            for c, it in enumerate(celulas):
                self.m_tab.setItem(r, c, it)
            self.m_tab.item(r, 0).setData(Qt.UserRole, i)
        if itens:
            self.m_tab.selectRow(next((r for r, i in enumerate(itens) if not i["material"]), 0))
        if not nota:
            self.m_info.setText("")
        elif not itens:
            self.m_info.setText("Os materiais aparecem quando a nota tem XML.")
        else:
            sem = cf.get("sem_material", 0)
            self.m_info.setText((f"{sem} item(ns) sem material: a finalidade vem da empresa. " if sem else
                                 "Todos os itens têm material cadastrado. ") +
                                "Duplo clique num item (ou o botão) cadastra o material.")
        self.bt_mat_item.setEnabled(bool(itens))
        altura = self.m_tab.horizontalHeader().height() + 4 + sum(self.m_tab.rowHeight(r) for r in range(min(len(itens), 5)))
        self.m_tab.setFixedHeight(max(110, min(190, altura + 2)))

    def _cadastrar_material_item(self):
        r = self.m_tab.currentRow()
        if r < 0:
            QMessageBox.information(self, "Materiais", "Selecione um item da nota.")
            return
        item = self.m_tab.item(r, 0).data(Qt.UserRole)
        if item.get("material"):
            if QMessageBox.question(self, "Materiais", f"Este item já é “{item['material']}”. Cadastrar outro material "
                                    "para ele (o primeiro da lista na aba Materiais é o que vale)?") != QMessageBox.Yes:
                return
        if self.aba_materiais.cadastrar_do_item(item, self):
            self.statusBar().showMessage("Material cadastrado — conferência refeita.", 5000)

    def _materiais_alterados(self):
        regras.limpar_cache()
        self._atualizar_filtro_materiais()
        self._preencher_tabela()
        self._preencher_geral()
        self.aba_materiais.atualizar_itens()
        self.statusBar().showMessage("Materiais salvos — finalidade dos itens e conferência refeitas.", 5000)

    def _regras_alteradas(self):
        regras.limpar_cache()
        self._preencher_tabela()
        self._preencher_geral()
        self.statusBar().showMessage("Regras salvas — conferência refeita em todas as notas.", 5000)

    def _ver_nfe(self):
        d = getattr(self, "dados_xml_atual", None)
        if not self.nota_atual:
            return
        if not d:
            QMessageBox.information(self, "NF-e", "O XML desta nota ainda não foi baixado.\n"
                                                  "Use “Consultar XML” no painel da nota.")
            return
        if d.get("erro"):
            QMessageBox.warning(self, "NF-e", d["erro"])
            return
        DialogoNFe(self, d, self.xml_atual).exec()

    def _consultar_xml_nota(self):
        """Consulta por nota: envia só a chave desta nota (lote de 1)."""
        emp = self._empresa_sel()
        chave = st.so_digitos((self.nota_atual or {}).get("detalhe", {}).get("Nº Chave de Acesso"))
        if emp and len(chave) == 44:
            nf = (self.nota_atual or {}).get("grid", {}).get("Nº Nota Fiscal", "")
            self._rodar_xml(emp, [chave], f"nota {nf}".strip())

    def _consultar_xml_lote(self):
        """Consulta em lote: todas as notas da empresa ainda sem XML, 20 chaves por envio."""
        emp = self._empresa_sel()
        if not emp:
            return
        chaves = st.chaves_sem_xml(emp, self.dados_emp)
        if not chaves:
            QMessageBox.information(self, "XML", "Todas as notas desta empresa já têm o XML na pasta.")
            return
        from simnac_scraper import carregar_config
        from xml_downloader import LIMITE_PADRAO, TAMANHO_LOTE
        limite = int(carregar_config().get("limite_xml_consulta", LIMITE_PADRAO))
        agora = min(len(chaves), limite)
        lotes = (agora + TAMANHO_LOTE - 1) // TAMANHO_LOTE
        texto = (f"Consultar o XML de {agora} nota(s) no consultadanfe.com "
                 f"({lotes} lote(s) de até {TAMANHO_LOTE} chaves)?")
        if len(chaves) > limite:
            texto += (f"\n\nHá {len(chaves)} pendentes; o limite é {limite} por consulta. Vão as {limite} mais "
                      f"urgentes (menos dias para a vistoria) e as outras {len(chaves) - limite} ficam para a próxima.")
        if QMessageBox.question(self, "Consultar XML em lote", texto) != QMessageBox.Yes:
            return
        self._rodar_xml(emp, chaves[:limite], f"lote de {agora} nota(s)")

    def _rodar_xml(self, emp, chaves, descricao):
        if self.thread:
            return
        self._msg_fim = f"XML: consulta concluída ({descricao})."
        self._fmt_prog = "Lote {a} de {t}"
        self._iniciar_worker(WorkerXML(emp, chaves, self.chk_oculto.isChecked(), descricao))
        self.statusBar().showMessage(f"Consultando XML — {descricao}…")

    def _abrir_xml(self):
        if self.xml_atual and self.xml_atual.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.xml_atual)))
        else:
            QMessageBox.warning(self, "XML", "O arquivo XML não foi encontrado na pasta da empresa.")
            self._atualizar_xml(self.nota_atual)

    def _abrir_pasta_xml(self):
        emp = self._empresa_sel()
        if emp:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(st.pasta_xml(emp))))

    def _campo_chave(self, chave):
        """Chave de acesso (44 dígitos, sem espaço) com botão de copiar ao lado."""
        w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(4)
        lv = QLabel(chave); lv.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lv.setStyleSheet("font-family: Consolas, 'Courier New', monospace;")
        bt = QToolButton(); bt.setIcon(icone_copiar()); bt.setAutoRaise(True); bt.setCursor(Qt.PointingHandCursor)
        bt.setToolTip("Copiar chave de acesso")
        bt.clicked.connect(lambda: self._copiar_texto(chave, "Chave copiada"))
        h.addWidget(lv); h.addWidget(bt); h.addStretch()
        return w

    def _copiar_texto(self, texto, msg):
        QGuiApplication.clipboard().setText(texto)
        self.statusBar().showMessage(f"{msg}: {texto}", 3000)

    def _salvar_acao(self):
        if not self.nota_atual:
            return
        st.salvar_acompanhamento_nota(self.nota_atual["id"], self.a_status.currentText(),
                                      self.a_resp.text().strip(), self.a_obs.toPlainText().strip())
        self.statusBar().showMessage("Ação salva.", 3000)
        self._preencher_tabela()
        self._preencher_geral()

    def _copiar_chave(self):
        if self.nota_atual:
            ch = st.so_digitos(self.nota_atual.get("detalhe", {}).get("Nº Chave de Acesso"))
            if ch:
                self._copiar_texto(ch, "Chave copiada")

    # ----------------------------------------------------------- visão geral
    def _preencher_geral(self):
        self.t_geral.setSortingEnabled(False); self.t_geral.setRowCount(0)
        for e in self.empresas:
            d = st.carregar_dados_empresa(e)
            ativas = [n for n in d.get("notas", []) if n.get("presente_no_portal", True)]
            pr = [st.prioridade(n) for n in ativas]
            crit = sum(p in ("critica", "vencida") for p in pr)
            val = sum(st.br_para_float(n["grid"].get("Valor da Nota")) for n in ativas)
            erradas = sum(c.get("estado") == "erro" for c in regras.conferir_empresa(e, ativas).values())
            r = self.t_geral.rowCount(); self.t_geral.insertRow(r)
            itens = [Item(e["Empresa"]), Item(e["Inscricao Suframa"]),
                     Item(len(ativas), len(ativas), Qt.AlignCenter), Item(crit, crit, Qt.AlignCenter),
                     Item(pr.count("atencao"), pr.count("atencao"), Qt.AlignCenter),
                     Item(erradas, erradas, Qt.AlignCenter),
                     Item(sum(map(st.transporte_pendente, ativas)), sum(map(st.transporte_pendente, ativas)),
                          Qt.AlignCenter),
                     Item(st.float_para_br(val), val, Qt.AlignRight),
                     Item(st.formatar_data_hora(d.get("ultima_atualizacao")), d.get("ultima_atualizacao") or "")]
            for i_col, qtd, cor in ((3, crit, tema.prioridade("critica")[0]), (5, erradas, tema.cor("erro"))):
                if qtd:
                    itens[i_col].setForeground(QColor(cor))
                    f = itens[i_col].font(); f.setBold(True); itens[i_col].setFont(f)
            itens[0].setData(Qt.UserRole + 1, e["Inscricao Suframa"])
            for c, it in enumerate(itens):
                self.t_geral.setItem(r, c, it)
        self.t_geral.setSortingEnabled(True)

    def _abrir_da_geral(self, r, _c):
        insc = self.t_geral.item(r, 0).data(Qt.UserRole + 1)
        i = next((i for i, e in enumerate(self.empresas) if e["Inscricao Suframa"] == insc), -1)
        if i >= 0:
            self.combo.setCurrentIndex(i); self.abas.setCurrentIndex(0)

    # ----------------------------------------------------------- cadastro
    def _preencher_cadastro(self):
        self.t_emp.setRowCount(0)
        for e in self.empresas:
            r = self.t_emp.rowCount(); self.t_emp.insertRow(r)
            for c, k in enumerate(st.CAMPOS_EMPRESA):
                self.t_emp.setItem(r, c, Item("••••••••" if k == "Senha" else e[k]))
            self.t_emp.setItem(r, len(st.CAMPOS_EMPRESA), Item(e.get("Finalidade") or "Padrão das regras"))

    def _nova_empresa(self):
        dlg = DialogoEmpresa(self)
        if dlg.exec():
            nova = dlg.valores()
            if any(st.so_digitos(e["Inscricao Suframa"]) == st.so_digitos(nova["Inscricao Suframa"]) for e in self.empresas):
                QMessageBox.warning(self, "Duplicada", "Já existe empresa com essa Inscrição Suframa.")
                return
            self.empresas.append(nova); st.salvar_empresas(self.empresas)
            self._recarregar_combo(manter=nova["Inscricao Suframa"])

    def _editar_empresa(self):
        r = self.t_emp.currentRow()
        if r < 0:
            QMessageBox.information(self, "Editar", "Selecione uma empresa na lista."); return
        antiga = self.empresas[r]
        dlg = DialogoEmpresa(self, antiga)
        if dlg.exec():
            nova = dlg.valores()
            if any(i != r and st.so_digitos(e["Inscricao Suframa"]) == st.so_digitos(nova["Inscricao Suframa"])
                   for i, e in enumerate(self.empresas)):
                QMessageBox.warning(self, "Duplicada", "Já existe empresa com essa Inscrição Suframa."); return
            st.renomear_dados_empresa(antiga, nova)
            self.empresas[r] = nova; st.salvar_empresas(self.empresas)
            self._recarregar_combo(manter=nova["Inscricao Suframa"])

    def _excluir_empresa(self):
        r = self.t_emp.currentRow()
        if r < 0:
            return
        e = self.empresas[r]
        if QMessageBox.question(self, "Excluir", f"Excluir {e['Empresa']} do cadastro?\n"
                                "(O histórico de notas e os XML continuam guardados na pasta dados/empresas.)"
                                ) == QMessageBox.Yes:
            del self.empresas[r]; st.salvar_empresas(self.empresas); self._recarregar_combo()

    # ----------------------------------------------------------- robô
    def _ocupado(self, on):
        for b in (self.bt_atualizar, self.bt_todas, self.bt_abrir, self.combo, self.bt_xml_lote,
                  self.bt_consultar_xml):
            b.setEnabled(not on)
        self.bt_cancelar.setVisible(on)
        self.barra_prog.setVisible(on)
        if not on:
            self._trocar_empresa()

    def _atualizar(self, empresas):
        empresas = [e for e in empresas if e]
        if not empresas or self.thread:
            return
        self.t_log.clear()
        self._msg_fim = "Atualização concluída."
        self._fmt_prog = "Nota {a} de {t}"
        self._iniciar_worker(Worker(empresas, self.chk_oculto.isChecked()))

    def _iniciar_worker(self, worker):
        self.erros = []
        self.thread = QThread()
        self.worker = worker
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.rodar)
        self.worker.log.connect(self._log)
        self.worker.progresso.connect(self._progresso)
        self.worker.empresa_iniciada.connect(lambda n: self.statusBar().showMessage(f"Consultando {n}…"))
        self.worker.empresa_concluida.connect(self._empresa_ok)
        self.worker.empresa_erro.connect(lambda e, m: self.erros.append(f"{e['Empresa']}: {m}"))
        self.worker.terminou.connect(self._fim)
        self.barra_prog.setRange(0, 0)
        self._ocupado(True)
        self.thread.start()

    def _cancelar(self):
        if self.worker:
            self.worker.cancelar()
            self.statusBar().showMessage("Cancelando após a nota atual…")

    def _log(self, msg):
        self.t_log.appendPlainText(msg)

    def _progresso(self, atual, total):
        self.barra_prog.setFormat(getattr(self, "_fmt_prog", "Nota {a} de {t}").format(a=atual, t=total))
        self.barra_prog.setRange(0, max(total, 1)); self.barra_prog.setValue(atual)

    def _empresa_ok(self, emp, dados):
        if (self._empresa_sel() or {}).get("Inscricao Suframa") == emp["Inscricao Suframa"]:
            self._trocar_empresa()
        self._preencher_geral()

    def _fim(self):
        self.thread.quit(); self.thread.wait()
        self.thread = None; self.worker = None
        self._ocupado(False)
        self._preencher_geral()
        if self.erros:
            self.abas.setCurrentWidget(self.w_log)
            QMessageBox.warning(self, "Atualização com erros", "\n".join(self.erros))
        else:
            self.statusBar().showMessage(getattr(self, "_msg_fim", "Atualização concluída."), 5000)

    def _abrir_simnac(self):
        emp = self._empresa_sel()
        if not emp:
            return
        self.statusBar().showMessage("Abrindo o SIMNAC no navegador…")
        self._t_abrir = QThread(); self._w_abrir = WorkerAbrir(emp)
        self._w_abrir.moveToThread(self._t_abrir)
        self._t_abrir.started.connect(self._w_abrir.rodar)
        self._w_abrir.log.connect(self._log)

        def fim(erro):
            self._t_abrir.quit()
            if erro:
                QMessageBox.warning(self, "SIMNAC", f"Não foi possível abrir: {erro}")
            else:
                self.statusBar().showMessage("SIMNAC aberto no navegador.", 5000)
        self._w_abrir.terminou.connect(fim)
        self._t_abrir.start()

    # ----------------------------------------------------------- excel
    def _exportar(self):
        emp = self._empresa_sel()
        if not emp or not self._notas():
            QMessageBox.information(self, "Exportar", "Sem dados para exportar — atualize a empresa primeiro.")
            return
        nome = f"SIMNAC_{st.chave_empresa(emp)}_{datetime.now():%Y%m%d_%H%M}.xlsx"
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar Excel", str(st.pasta_base() / nome), "Excel (*.xlsx)")
        if not caminho:
            return
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter

        acomp = st.carregar_acompanhamento()
        wb = Workbook(); ws = wb.active; ws.title = "Notas"
        cg = ["Data Limite da Vistoria", "UF", "CNPJ do remetente", "Razão Social", "Nº Nota Fiscal", "Valor da Nota",
              "Data de Emissão", "Setor", "PIN", "Qtd de Itens", "Dados de Transporte",
              "Carta de Correção Eletrônica da Inscrição Cadastral"]
        cd = ["Nº Chave de Acesso", "Situação", "Data Desembaraço Sefaz Destino",
              "Número de Inscrição na Suframa do Destinatário", "Indicação do Valor Total do ICMS Desonerado",
              'Indicação do Valor do ICMS Desonerado pelo Motivo "7-Suframa"',
              "Informações Complementares de Interesse do Contribuinte"]
        cab = ["Prioridade", "Dias p/ vistoria"] + cg + cd + ["No portal", "Status interno", "Responsável", "Observação",
                                                          "Conferência XML", "Finalidade", "Materiais", "Ocorrências",
                                                          "Ação sugerida"]
        ws.append(cab)
        conf = regras.conferir_empresa(emp, self._notas(), acomp)
        ws_c = wb.create_sheet("Conferência")
        ws_c.append(["Nº Nota Fiscal", "PIN", "Chave de acesso", "Remetente", "Dias p/ vistoria", "Resultado", "Regra",
                     "Nível", "Itens", "Detalhe", "Ação sugerida", "Base / observação"])
        ws_m = wb.create_sheet("Materiais")
        ws_m.append(["Nº Nota Fiscal", "PIN", "Chave de acesso", "Remetente", "Item", "Código", "Descrição", "NCM",
                     "Quantidade", "Valor unitário", "Valor total", "Material", "Finalidade", "Origem da finalidade",
                     "Regra de valor"])
        fills = {k: PatternFill("solid", fgColor=v[1].lstrip("#")) for k, v in CORES.items()}
        ws_i = wb.create_sheet("Itens")
        cab_i = None
        for n in self._notas():
            g, d = n.get("grid", {}), n.get("detalhe", {})
            a = acomp.get(n.get("id"), {})
            p = st.prioridade(n)
            cf = conf.get(n.get("id"), {})
            acoes = list(dict.fromkeys(o["acao"] for o in cf.get("ocorrencias", []) if o.get("acao")))
            linha = [CORES[p][2], st.dias_restantes(n)] + [g.get(c, "") for c in cg] + [d.get(c, "") for c in cd] + \
                    ["Sim" if n.get("presente_no_portal", True) else "Não", a.get("status", "Pendente"),
                     a.get("responsavel", ""), a.get("observacao", ""),
                     regras.rotulo_estado(cf), cf.get("finalidade", ""), regras.rotulo_materiais(cf),
                     regras.resumo_ocorrencias(cf), "\n".join(acoes)]
            for i in cf.get("itens_info", []):
                ws_m.append([g.get("Nº Nota Fiscal"), g.get("PIN"), st.so_digitos(d.get("Nº Chave de Acesso")),
                             g.get("Razão Social"), i["n"], i["cProd"], i["xProd"], i["NCM"], materiais.numero(i["qCom"]),
                             materiais.numero(i["vUnCom"]), materiais.numero(i["vProd"]), i["material"] or "Não cadastrado",
                             i["finalidade"], i["fonte"], i.get("motivo_material", "")])
            for o in cf.get("ocorrencias", []):
                for det in o["detalhes"]:
                    ws_c.append([g.get("Nº Nota Fiscal"), g.get("PIN"), st.so_digitos(d.get("Nº Chave de Acesso")),
                                 g.get("Razão Social"), st.dias_restantes(n), regras.RESULTADOS.get(o["resultado"], ""),
                                 o["nome"], regras.NIVEIS.get(o["nivel"], ""), ", ".join(o.get("itens", [])), det,
                                 o.get("acao", ""), o.get("base", "")])
            linha[2 + cg.index("Valor da Nota")] = st.br_para_float(g.get("Valor da Nota"))
            ws.append(linha)
            for cel in ws[ws.max_row]:
                cel.fill = fills[p]
            for it in n.get("itens", []):
                if cab_i is None:
                    cab_i = ["Nº Nota Fiscal", "PIN", "Nº Chave de Acesso"] + list(it.keys())
                    ws_i.append(cab_i)
                ws_i.append([g.get("Nº Nota Fiscal"), g.get("PIN"), d.get("Nº Chave de Acesso")] + list(it.values()))
        ws_x = wb.create_sheet("Itens XML")
        cols_x = [c for c, _ in nfe_xml.COLUNAS_ITENS]
        ws_x.append(["Nº Nota Fiscal", "PIN", "Chave de acesso", "Emitente", "CNPJ emitente", "UF emitente",
                     "Emissão", "Natureza da operação", "Valor da NF-e"] + cols_x)
        for n in self._notas():
            g, d = n.get("grid", {}), n.get("detalhe", {})
            dx = st.dados_xml(emp, d.get("Nº Chave de Acesso"))
            if not dx or dx.get("erro"):
                continue
            a = dx.get("arvore", {}); ide, emit = a.get("ide", {}), a.get("emit", {})
            vnf = _float(a.get("total", {}).get("ICMSTot", {}).get("vNF")) if isinstance(a.get("total"), dict) else None
            for it in dx.get("itens", []):
                br = it.get("_bruto", {})
                ws_x.append([g.get("Nº Nota Fiscal"), g.get("PIN"), dx.get("chave"), emit.get("xNome"),
                             nfe_xml.formatar("CNPJ", emit.get("CNPJ") or emit.get("CPF", "")), _uf_emit(emit),
                             nfe_xml.formatar("dhEmi", ide.get("dhEmi", "")), ide.get("natOp"), vnf]
                            + [(_float(br.get(c)) if c in COLS_NUMERICAS_XML and _float(br.get(c)) is not None
                                else it.get(c, "")) for c in cols_x])
        for i, c in enumerate(["Valor da NF-e"] + cols_x, 9):
            if c in COLS_NUMERICAS_XML or c == "Valor da NF-e":
                for cel in ws_x[get_column_letter(i)][1:]:
                    cel.number_format = "#,##0.00##"
        vermelho = PatternFill("solid", fgColor="FDE2E2"); amarelo = PatternFill("solid", fgColor="FEF3C7")
        for linha_c in ws_c.iter_rows(min_row=2):
            preenchimento = vermelho if linha_c[5].value == regras.RESULTADOS["erro"] else amarelo
            for cel in linha_c:
                cel.fill = preenchimento
        for col in ("J", "K"):
            for cel in ws_m[col][1:]:
                cel.number_format = "#,##0.00"
        for sh in (ws, ws_i, ws_x, ws_c, ws_m):
            for cel in sh[1]:
                cel.font = Font(bold=True, color="FFFFFF"); cel.fill = PatternFill("solid", fgColor=VERDE.lstrip("#"))
            for i, col in enumerate(sh.columns, 1):
                larg = max((len(str(c.value or "")) for c in col), default=10)
                sh.column_dimensions[get_column_letter(i)].width = min(max(larg + 2, 10), 60)
            sh.freeze_panes = "A2"; sh.auto_filter.ref = sh.dimensions
        for c in ws[get_column_letter(3 + cg.index("Valor da Nota"))][1:]:
            c.number_format = "#,##0.00"
        wb.save(caminho)
        self.statusBar().showMessage(f"Excel salvo: {caminho}", 6000)

    def closeEvent(self, ev):
        for aba, nome in ((self.aba_materiais, "Materiais"), (self.aba_regras, "Regras")):
            if not aba.tem_alteracoes():
                continue
            caixa = QMessageBox(self); caixa.setWindowTitle("Sair"); caixa.setIcon(QMessageBox.Question)
            caixa.setText(f"Há alterações não salvas na aba {nome}. Salvar antes de sair?")
            b_salvar = caixa.addButton("Salvar", QMessageBox.AcceptRole)
            caixa.addButton("Sair sem salvar", QMessageBox.DestructiveRole)
            b_cancelar = caixa.addButton("Cancelar", QMessageBox.RejectRole)
            caixa.exec()
            if caixa.clickedButton() is b_cancelar or (caixa.clickedButton() is b_salvar and not aba.salvar()):
                ev.ignore(); return
        if self.thread:
            if QMessageBox.question(self, "Sair", "Há uma atualização em andamento. Cancelar e sair?") != QMessageBox.Yes:
                ev.ignore(); return
            self.worker.cancelar(); self.thread.quit(); self.thread.wait(15000)
        ev.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    tema.aplicar(app, tema.preferencia_salva())   # claro por padrão; não depende do modo do Windows
    j = Janela(); j.show()
    j.boas_vindas()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
