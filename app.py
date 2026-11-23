"""
Liberação de PIN — painel local para acompanhar as notas do SIMNAC/SUFRAMA por empresa.

    python app.py

Abas:
  • Painel da empresa — indicadores, notas com prioridade por prazo de vistoria, detalhe e ações
  • Visão geral      — todas as empresas lado a lado
  • Empresas         — cadastro (Inscricoes_Suframa.json)
  • Log              — o que o robô fez na última atualização
"""
from __future__ import annotations

import getpass
import sys
import traceback
from datetime import datetime

from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication, QIcon, QKeySequence, QPainter, QPen, QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QGraphicsOpacityEffect, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListView, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSplitter,
    QStyle, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

import storage as st
import tema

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
            salvas, faltando = BaixadorXML(log=self.log.emit, cancelado=lambda: self._cancelar,
                                           headless=self.headless).baixar(emp, chaves)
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
        return {c: le.text().strip() for c, le in self.campos.items()}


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
    COLS = ["Prioridade", "Dias p/ vistoria", "Data limite", "Nº NF", "Remetente", "UF", "Valor (R$)",
            "Emissão", "PIN", "Transporte", "Situação no portal", "Status interno", "Responsável"]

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
        self.abas.addTab(self._aba_log(), "Log")
        raiz.addWidget(self.abas, 1)

        # troca de tema: canto direito da linha das abas (sempre visível)
        self.bt_tema = QPushButton(); self.bt_tema.setObjectName("tema"); self.bt_tema.setCursor(Qt.PointingHandCursor)
        self.bt_tema.setToolTip("Alternar entre tema claro e escuro (Ctrl+Shift+T)")
        self.bt_tema.clicked.connect(self._alternar_tema)
        self._texto_bt_tema()
        self.abas.setCornerWidget(self.bt_tema, Qt.TopRightCorner)

        self.barra_prog = QProgressBar(); self.barra_prog.setVisible(False); self.barra_prog.setMaximumHeight(16)
        self.statusBar().addPermanentWidget(self.barra_prog, 1)

        atalho = QShortcut(QKeySequence("Ctrl+Shift+T"), self)
        atalho.activated.connect(self._alternar_tema)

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
        for c in (self.c_total, self.c_crit, self.c_aten, self.c_transp, self.c_pend):
            c.aplicar_tema()
        self.aviso_vazio.setStyleSheet(f"color:{tema.cor('suave')}; font-size:12pt; padding:30px;")
        self.a_hist.setStyleSheet(f"color:{tema.cor('suave')};font-size:8.5pt")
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
        self.c_transp = Cartao("Transporte não informado", lambda: tema.cor("laranja"))
        self.c_pend = Cartao("Sem ação da equipe", lambda: tema.cor("azul"))
        for c in (self.c_total, self.c_crit, self.c_aten, self.c_transp, self.c_pend):
            cards.addWidget(c)
        lay.addLayout(cards)

        filtros = QHBoxLayout()
        self.f_busca = QLineEdit(); self.f_busca.setPlaceholderText("Buscar NF, remetente, CNPJ, PIN, chave…")
        self.f_prior = lista_suspensa(["Todas as prioridades"] + [v[2] for v in CORES.values()])
        self.f_status = lista_suspensa(["Todos os status"] + st.STATUS_INTERNOS)
        self.f_fora = QCheckBox("Mostrar notas que saíram do portal")
        for x in (self.f_busca, self.f_prior, self.f_status, self.f_fora):
            (x.textChanged if isinstance(x, QLineEdit) else
             x.toggled if isinstance(x, QCheckBox) else x.currentIndexChanged).connect(self._preencher_tabela)
        filtros.addWidget(self.f_busca, 2); filtros.addWidget(self.f_prior); filtros.addWidget(self.f_status)
        filtros.addWidget(self.f_fora)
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
        hh.setSectionResizeMode(4, QHeaderView.Interactive)
        hh.resizeSection(4, 260)
        self.tabela.setItemDelegate(DelegadoLinhaSelecionada(self.tabela))
        self.tabela.verticalHeader().setDefaultSectionSize(28)  # espaço para a fonte maior da linha selecionada
        self.tabela.itemSelectionChanged.connect(self._selecionar_nota)
        split.addWidget(self.tabela)
        split.addWidget(self._painel_detalhe())
        split.setSizes([980, 500])
        lay.addWidget(split, 1)
        return w

    def _painel_detalhe(self):
        sc = QScrollArea(); sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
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

        # ---- XML da NF-e
        gx = QGroupBox("XML da NF-e"); hx = QHBoxLayout(gx)
        self.x_info = QLabel(""); self.x_info.setWordWrap(True)
        self.bt_xml = QPushButton("Abrir XML"); self.bt_xml.clicked.connect(self._abrir_xml)
        self.bt_pasta_xml = QPushButton("Abrir pasta"); self.bt_pasta_xml.clicked.connect(self._abrir_pasta_xml)
        hx.addWidget(self.x_info, 1); hx.addWidget(self.bt_xml); hx.addWidget(self.bt_pasta_xml)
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
        self._habilitar_detalhe(False)
        return sc

    # ----------------------------------------------------------- visão geral
    def _aba_geral(self):
        w = QWidget(); lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Duplo clique numa empresa para abrir o painel dela."))
        self.t_geral = QTableWidget(0, 8)
        self.t_geral.setHorizontalHeaderLabels(["Empresa", "Inscrição Suframa", "Notas no portal", "Críticas/vencidas",
                                                "Atenção", "Transporte pendente", "Valor total (R$)", "Última atualização"])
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
        self.t_emp = QTableWidget(0, 4)
        self.t_emp.setHorizontalHeaderLabels(["Empresa", "Inscrição Suframa", "Login", "Senha"])
        self.t_emp.verticalHeader().setVisible(False)
        self.t_emp.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_emp.setSelectionMode(QAbstractItemView.SingleSelection)
        self.t_emp.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.t_emp.cellDoubleClicked.connect(lambda *_: self._editar_empresa())
        lay.addWidget(self.t_emp)
        bts = QHBoxLayout()
        b1 = QPushButton("+ Nova empresa"); b1.setObjectName("primario"); b1.clicked.connect(self._nova_empresa)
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
        self.c_transp.definir(transp)
        self.c_pend.definir(sem_acao, "status “Pendente”")

        # filtros
        busca = self.f_busca.text().strip().lower()
        prior_txt = self.f_prior.currentText()
        prior_sel = next((k for k, v in CORES.items() if v[2] == prior_txt), None)
        status_sel = self.f_status.currentText() if self.f_status.currentIndex() > 0 else None
        mostrar_fora = self.f_fora.isChecked()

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
                if c == 9 and st.transporte_pendente(n):
                    it.setForeground(QColor(tema.cor("laranja")))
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

    def _selecionar_nota(self):
        linhas = self.tabela.selectionModel().selectedRows()
        if not linhas:
            return
        nid = self.tabela.item(linhas[0].row(), 0).data(Qt.UserRole + 1)
        nota = next((n for n in self._notas() if n.get("id") == nid), None)
        self._mostrar_detalhe(nota)

    def _habilitar_detalhe(self, on):
        for w in (self.a_status, self.a_resp, self.a_obs, self.a_salvar, self.bt_copiar):
            w.setEnabled(on)

    def _mostrar_detalhe(self, nota):
        self.nota_atual = nota
        while self.d_grid.count():
            it = self.d_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.d_itens.clear(); self.d_itens.setRowCount(0); self.d_itens.setColumnCount(0)
        self.d_info.clear()
        self._atualizar_xml(nota)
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
        for i, (k, v) in enumerate(campos):
            lk = QLabel(k + ":"); lk.setStyleSheet(f"color:{tema.cor('suave')};")
            if k == "Nº Chave de Acesso" and v:
                lv = self._campo_chave(v)
            else:
                lv = QLabel(v or "—"); lv.setWordWrap(True); lv.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.d_grid.addWidget(lk, i, 0, Qt.AlignTop); self.d_grid.addWidget(lv, i, 1)
        if nota.get("erro_detalhe"):
            le = QLabel("⚠ Detalhe não lido: " + nota["erro_detalhe"]); le.setStyleSheet(f"color:{tema.cor('erro')};")
            le.setWordWrap(True); self.d_grid.addWidget(le, len(campos), 0, 1, 2)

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
        """Mostra se o XML da nota já está na pasta da empresa e quando foi baixado."""
        emp = self._empresa_sel()
        caminho, em = (None, None)
        chave = st.so_digitos((nota or {}).get("detalhe", {}).get("Nº Chave de Acesso"))
        if nota and emp and chave:
            caminho, em = st.xml_da_nota(emp, chave)
        self.xml_atual = caminho
        if not nota:
            self.x_info.setText(""); self.x_info.setStyleSheet("")
        elif caminho:
            self.x_info.setText(f"✔ Baixado em {st.formatar_data_hora(em)}")
            self.x_info.setStyleSheet(f"color:{tema.cor('destaque')}; font-weight:600;")
            self.x_info.setToolTip(str(caminho))
        else:
            self.x_info.setText("XML ainda não baixado — será baixado na próxima atualização da empresa."
                                if chave else "Sem chave de acesso: não é possível baixar o XML.")
            self.x_info.setStyleSheet(f"color:{tema.cor('suave')};")
            self.x_info.setToolTip("")
        self.bt_xml.setEnabled(caminho is not None)
        self.bt_pasta_xml.setEnabled(bool(nota and emp))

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
            r = self.t_geral.rowCount(); self.t_geral.insertRow(r)
            itens = [Item(e["Empresa"]), Item(e["Inscricao Suframa"]),
                     Item(len(ativas), len(ativas), Qt.AlignCenter), Item(crit, crit, Qt.AlignCenter),
                     Item(pr.count("atencao"), pr.count("atencao"), Qt.AlignCenter),
                     Item(sum(map(st.transporte_pendente, ativas)), sum(map(st.transporte_pendente, ativas)),
                          Qt.AlignCenter),
                     Item(st.float_para_br(val), val, Qt.AlignRight),
                     Item(st.formatar_data_hora(d.get("ultima_atualizacao")), d.get("ultima_atualizacao") or "")]
            if crit:
                itens[3].setForeground(QColor(tema.prioridade("critica")[0]))
                f = itens[3].font(); f.setBold(True); itens[3].setFont(f)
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
        for b in (self.bt_atualizar, self.bt_todas, self.bt_abrir, self.combo):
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
        self.erros = []
        self.thread = QThread()
        self.worker = Worker(empresas, self.chk_oculto.isChecked())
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
        self.barra_prog.setRange(0, max(total, 1)); self.barra_prog.setValue(atual)
        self.barra_prog.setFormat(f"Nota {atual} de {total}")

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
            self.abas.setCurrentIndex(3)
            QMessageBox.warning(self, "Atualização com erros", "\n".join(self.erros))
        else:
            self.statusBar().showMessage("Atualização concluída.", 5000)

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
        cab = ["Prioridade", "Dias p/ vistoria"] + cg + cd + ["No portal", "Status interno", "Responsável", "Observação"]
        ws.append(cab)
        fills = {k: PatternFill("solid", fgColor=v[1].lstrip("#")) for k, v in CORES.items()}
        ws_i = wb.create_sheet("Itens")
        cab_i = None
        for n in self._notas():
            g, d = n.get("grid", {}), n.get("detalhe", {})
            a = acomp.get(n.get("id"), {})
            p = st.prioridade(n)
            linha = [CORES[p][2], st.dias_restantes(n)] + [g.get(c, "") for c in cg] + [d.get(c, "") for c in cd] + \
                    ["Sim" if n.get("presente_no_portal", True) else "Não", a.get("status", "Pendente"),
                     a.get("responsavel", ""), a.get("observacao", "")]
            linha[2 + cg.index("Valor da Nota")] = st.br_para_float(g.get("Valor da Nota"))
            ws.append(linha)
            for cel in ws[ws.max_row]:
                cel.fill = fills[p]
            for it in n.get("itens", []):
                if cab_i is None:
                    cab_i = ["Nº Nota Fiscal", "PIN", "Nº Chave de Acesso"] + list(it.keys())
                    ws_i.append(cab_i)
                ws_i.append([g.get("Nº Nota Fiscal"), g.get("PIN"), d.get("Nº Chave de Acesso")] + list(it.values()))
        for sh in (ws, ws_i):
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
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
