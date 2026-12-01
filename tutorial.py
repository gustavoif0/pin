"""
tutorial.py — tutorial guiado com efeito de holofote, organizado em tópicos e subtópicos.

A tela escurece e só a área do passo atual fica iluminada (com borda pulsando). Um balão explica o que é
aquilo e o tutorial espera o usuário clicar na área destacada para seguir. Em botões que executariam algo
(atualizar, exportar, consultar…), o clique só avança o tutorial — nada é executado. Navegar entre abas e
selecionar uma nota funcionam de verdade.

Organização (ESTRUTURA): cada tópico tem uma tela de abertura (o que vem nele) e subtópicos com os passos.
O balão mostra sempre onde o usuário está: "Tópico › Subtópico", passo n de N e uma barra de progresso.
Dá para fazer o tutorial completo, um tópico inteiro ou só um subtópico (página "🎓 Tutoriais" da Ajuda; nas
outras páginas, o botão "▶ Tutorial deste assunto" mostra só os do assunto); no fim de um tópico, o balão
oferece o próximo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QRect, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

import tema

MARGEM = 6          # folga do recorte em volta do alvo
ESCURO_MAX = 165    # opacidade do fundo escurecido (0–255)


@dataclass
class Passo:
    titulo: str
    texto: str
    alvo: Callable[[], QRect | None]            # retângulo do alvo em coordenadas da janela (None = pula)
    executa: bool = False                        # True: o clique passa para o app (abas, seleção de nota)
    preparar: Callable[[], None] | None = None   # ex.: rolar o painel para o alvo aparecer
    topico: str = ""                             # preenchido pelo roteiro (ícone + título do tópico)
    subtopico: str = ""                          # preenchido pelo roteiro
    intro: bool = False                          # tela de abertura do tópico (sem área destacada)
    etapa: str = ""                              # ex.: "Tópico 4 de 7" (só na abertura)


@dataclass
class Subtopico:
    titulo: str
    passos: list[Passo] = field(default_factory=list)


@dataclass
class Topico:
    id: str
    icone: str
    titulo: str
    descricao: str
    subtopicos: list[Subtopico] = field(default_factory=list)

    @property
    def nome(self) -> str:
        return f"{self.icone} {self.titulo}"


# Índice dos tutoriais (sem depender da janela): id, ícone, título, descrição e subtópicos.
# A ajuda monta o menu a partir daqui; roteiro() preenche os passos de cada subtópico na mesma ordem.
ESTRUTURA = [
    ("inicio", "🚀", "Primeiros passos",
     "Escolher a empresa, trazer as notas do SIMNAC e cadastrar as empresas acompanhadas.",
     ["Escolher e atualizar a empresa", "Cadastrar empresas"]),
    ("painel", "📋", "Painel da empresa",
     "O dia a dia: resumo da empresa, filtros, lista de notas por prioridade e o detalhe de cada nota.",
     ["Resumo e filtros", "Lista de notas", "Detalhe da nota"]),
    ("conferencia", "✅", "Conferência do XML",
     "Como o app confere cada nota pelo XML e o que fazer quando ela sai como “Nota errada”.",
     ["Resultado da conferência", "Nota errada e carta de correção"]),
    ("materiais", "📦", "Materiais",
     "O cadastro de materiais define a finalidade de cada item (ex.: gás natural = uso e consumo; equipamento "
     "de tecnologia acima de R$ 1.200,00 = ativo imobilizado). Veja onde o material aparece e como cadastrar.",
     ["Materiais na nota", "Cadastro de materiais", "Regra de valor e ordem"]),
    ("regras", "⚖️", "Regras e mapa dos incentivos",
     "Criar e editar as regras de conferência e o mapa dos incentivos fiscais (ZFM, ALC e Amazônia Ocidental).",
     ["Regras de conferência", "Mapa dos incentivos"]),
    ("relatorios", "📊", "Relatórios e acompanhamento",
     "Planilha Excel, visão geral de todas as empresas e o registro da última atualização.",
     ["Excel e visão geral", "Log da atualização"]),
    ("ajuda", "❓", "Ajuda e preferências",
     "Onde encontrar a ajuda, refazer os tutoriais e trocar o tema.",
     ["Ajuda e tema"]),
]


def rect_de(janela: QWidget, *widgets: QWidget) -> QRect | None:
    """Retângulo (coordenadas da janela) que cobre os widgets visíveis informados."""
    r = QRect()
    for w in widgets:
        if w is not None and w.isVisible():
            r = r.united(QRect(w.mapTo(janela, QPoint(0, 0)), w.size()))
    return r if not r.isNull() else None


def rect_aba(janela: QWidget, abas, indice: int) -> QRect | None:
    barra = abas.tabBar()
    if not barra.isVisible() or indice < 0 or indice >= barra.count():
        return None
    tr = barra.tabRect(indice)
    return QRect(barra.mapTo(janela, tr.topLeft()), tr.size())


def uniao(*rects) -> QRect | None:
    """Junta retângulos (ignora os vazios); None se não sobrar nenhum."""
    r = QRect()
    for x in rects:
        if x is not None and not x.isNull():
            r = r.united(x)
    return None if r.isNull() else r


def rect_coluna(janela: QWidget, tabela, coluna: int, linhas: int = 8) -> QRect | None:
    """Cabeçalho + primeiras linhas visíveis de uma coluna da tabela."""
    if not tabela.isVisible():
        return None
    hh = tabela.horizontalHeader()
    x, larg = hh.sectionViewportPosition(coluna), hh.sectionSize(coluna)
    if x + larg <= 0 or x >= tabela.viewport().width():
        return None
    corpo = sum(tabela.rowHeight(r) for r in range(min(tabela.rowCount(), linhas)))
    altura = hh.height() + min(corpo, tabela.viewport().height())
    return QRect(hh.mapTo(janela, QPoint(max(x, 0), 0)), QSize(larg, altura))


# ====================================================================== balão
class _Balao(QFrame):
    pular = Signal()
    entendi = Signal()
    de_novo = Signal()
    comecar = Signal()
    pular_topico = Signal()
    seguinte = Signal()

    def __init__(self, pai):
        super().__init__(pai)
        self.setObjectName("balao")
        self.setFixedWidth(390)
        lay = QVBoxLayout(self); lay.setContentsMargins(16, 12, 16, 12); lay.setSpacing(6)
        self.l_trilha = QLabel(); self.l_trilha.setWordWrap(True)
        self.progresso = QProgressBar(); self.progresso.setTextVisible(False); self.progresso.setFixedHeight(5)
        self.l_passo = QLabel(); self.l_titulo = QLabel(); self.l_texto = QLabel(); self.l_dica = QLabel()
        self.l_texto.setTextFormat(Qt.RichText)
        for l in (self.l_titulo, self.l_texto, self.l_dica):
            l.setWordWrap(True)
        for w in (self.l_trilha, self.progresso, self.l_passo, self.l_titulo, self.l_texto, self.l_dica):
            lay.addWidget(w)
        bts = QHBoxLayout(); bts.setSpacing(8)
        self.b_pular = QPushButton("Sair do tutorial"); self.b_pular.clicked.connect(self.pular)
        self.b_pular_topico = QPushButton("Pular tópico"); self.b_pular_topico.clicked.connect(self.pular_topico)
        self.b_comecar = QPushButton("Começar ▶"); self.b_comecar.setObjectName("primario")
        self.b_comecar.clicked.connect(self.comecar)
        self.b_novo = QPushButton("Fazer novamente"); self.b_novo.clicked.connect(self.de_novo)
        self.b_seguinte = QPushButton(); self.b_seguinte.setObjectName("primario"); self.b_seguinte.clicked.connect(self.seguinte)
        self.b_ok = QPushButton("Entendi"); self.b_ok.setObjectName("primario"); self.b_ok.clicked.connect(self.entendi)
        bts.addWidget(self.b_pular); bts.addStretch()
        for b in (self.b_pular_topico, self.b_comecar, self.b_novo, self.b_ok):
            bts.addWidget(b)
        lay.addWidget(self.b_seguinte)          # linha própria: o título do próximo tópico pode ser longo
        lay.addLayout(bts)
        self.estilizar()

    def estilizar(self):
        self.setStyleSheet(
            f"QFrame#balao {{ background:{tema.cor('superficie')}; border:2px solid {tema.cor('destaque')};"
            f" border-radius:10px; }} QFrame#balao QLabel {{ border:none; background:transparent; }}"
            f" QProgressBar {{ border:none; background:{tema.cor('borda_suave')}; border-radius:2px; }}"
            f" QProgressBar::chunk {{ background:{tema.cor('destaque')}; border-radius:2px; }}")
        self.l_trilha.setStyleSheet(f"color:{tema.cor('destaque')}; font-size:8.5pt; font-weight:600;")
        self.l_passo.setStyleSheet(f"color:{tema.cor('suave')}; font-size:8.5pt;")
        self.l_titulo.setStyleSheet(f"color:{tema.cor('destaque')}; font-size:12.5pt; font-weight:700;")
        self.l_texto.setStyleSheet(f"color:{tema.cor('texto')}; font-size:10pt;")
        self.l_dica.setStyleSheet(f"color:{tema.cor('laranja')}; font-size:9pt; font-weight:600;")

    def _botoes(self, *visiveis):
        for b in (self.b_pular, self.b_pular_topico, self.b_comecar, self.b_novo, self.b_seguinte, self.b_ok):
            b.setVisible(b in visiveis)

    def mostrar_passo(self, n, total, passo: Passo):
        trilha = " › ".join(x for x in (passo.topico, passo.subtopico) if x)
        self.l_trilha.setText(trilha); self.l_trilha.setVisible(bool(trilha))
        self.progresso.setRange(0, max(total, 1)); self.progresso.setValue(n); self.progresso.setVisible(total > 1)
        self.l_passo.setText(f"Passo {n} de {total}"); self.l_passo.setVisible(True)
        self.l_titulo.setText(passo.titulo); self.l_texto.setText(passo.texto)
        self.l_dica.setText("👆 Clique na área destacada para continuar." if not passo.executa
                            else "👆 Clique na área destacada (este clique funciona de verdade).")
        self.l_dica.setVisible(True)
        self._botoes(self.b_pular)
        self.adjustSize()

    def mostrar_intro(self, passo: Passo, feitos: int, total: int, ha_mais_topicos: bool):
        self.l_trilha.setText(passo.etapa); self.l_trilha.setVisible(bool(passo.etapa))
        self.progresso.setRange(0, max(total, 1)); self.progresso.setValue(feitos); self.progresso.setVisible(total > 1)
        self.l_passo.setVisible(False)
        self.l_titulo.setText(passo.titulo); self.l_texto.setText(passo.texto)
        self.l_dica.setVisible(False)
        self._botoes(self.b_pular, self.b_comecar, *( [self.b_pular_topico] if ha_mais_topicos else []))
        self.adjustSize()

    def mostrar_fim(self, titulo: str, texto: str, seguinte: str | None):
        for w in (self.l_trilha, self.l_passo, self.l_dica, self.progresso):
            w.setVisible(False)
        self.l_titulo.setText(titulo); self.l_texto.setText(texto)
        if seguinte:
            self.b_seguinte.setText(f"Próximo: {seguinte} ▶")
            self._botoes(self.b_novo, self.b_seguinte, self.b_ok)
            self.b_ok.setObjectName(""); self.b_ok.setText("Fechar")
        else:
            self._botoes(self.b_novo, self.b_ok)
            self.b_ok.setObjectName("primario"); self.b_ok.setText("Entendi")
        self.b_ok.style().unpolish(self.b_ok); self.b_ok.style().polish(self.b_ok)
        self.adjustSize()


# ==================================================================== tutorial
class Tutorial(QWidget):
    """Camada por cima da janela principal: escurece tudo, menos o alvo do passo atual."""
    terminou = Signal()

    def __init__(self, janela: QWidget, passos: list[Passo], ao_terminar: Callable[[], None] | None = None,
                 nome: str = "", seguinte: tuple[str, Callable[[], None]] | None = None):
        super().__init__(janela)
        self.janela, self.passos, self.ao_terminar = janela, passos, ao_terminar
        self.nome = nome                      # ex.: "📦 Materiais" (texto do fim)
        self.seguinte = seguinte              # (título, função) do próximo tópico, oferecido no fim
        self.i = -1
        self.buraco = QRect()          # área iluminada (coordenadas da janela = desta camada)
        self.alfa = 0
        self.fase = 0.0                # pulso da borda
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.StrongFocus)
        self.balao = _Balao(self)
        self.balao.pular.connect(self.encerrar)
        self.balao.entendi.connect(self.encerrar)
        self.balao.de_novo.connect(self.reiniciar)
        self.balao.comecar.connect(self._proximo)
        self.balao.pular_topico.connect(self._pular_topico)
        self.balao.seguinte.connect(self._ir_seguinte)
        self.total = sum(not p.intro for p in passos)

        self._anim = QVariantAnimation(self); self._anim.setDuration(380)
        self._anim.setEasingCurve(QEasingCurve.InOutCubic)
        self._anim.valueChanged.connect(self._mover_buraco)
        self._fade = QVariantAnimation(self); self._fade.setDuration(350)
        self._fade.setStartValue(0); self._fade.setEndValue(ESCURO_MAX)
        self._fade.valueChanged.connect(lambda v: (setattr(self, "alfa", int(v)), self.update()))
        self._pulso = QTimer(self); self._pulso.setInterval(60)
        self._pulso.timeout.connect(self._pulsar)
        self._clique_ativo = False

    # ------------------------------------------------------------------ ciclo
    def iniciar(self):
        self.setGeometry(self.janela.rect())
        self.janela.installEventFilter(self)                 # acompanha redimensionamento
        QApplication.instance().installEventFilter(self)     # cliques na área destacada
        self.show(); self.raise_(); self.setFocus()
        self._fade.start(); self._pulso.start()
        self.i = -1
        self._proximo()

    def reiniciar(self):
        self.buraco = QRect()
        self.i = -1
        self._proximo()

    def encerrar(self):
        QApplication.instance().removeEventFilter(self)
        self.janela.removeEventFilter(self)
        self._pulso.stop()
        self.hide()
        if self.ao_terminar:
            self.ao_terminar()
        self.terminou.emit()
        self.deleteLater()

    def _ir_seguinte(self):
        acao = self.seguinte[1] if self.seguinte else None
        self.encerrar()
        if acao:
            QTimer.singleShot(150, acao)

    def _numero(self, i: int) -> int:
        """Posição do passo i entre os passos com área destacada (as aberturas não contam)."""
        return sum(not p.intro for p in self.passos[:i + 1])

    def _intro_atual(self) -> bool:
        return 0 <= self.i < len(self.passos) and self.passos[self.i].intro

    def _pular_topico(self):
        topico = self.passos[self.i].topico if 0 <= self.i < len(self.passos) else ""
        while self.i + 1 < len(self.passos) and not self.passos[self.i + 1].intro \
                and self.passos[self.i + 1].topico == topico:
            self.i += 1
        self._proximo()

    def _proximo(self):
        self._clique_ativo = False
        while True:
            self.i += 1
            if self.i >= len(self.passos):
                self._fim(); return
            p = self.passos[self.i]
            if p.preparar:
                p.preparar()
            QApplication.processEvents()
            if p.intro:
                self._mostrar_intro(p); return
            alvo = p.alvo()
            if alvo is not None and alvo.isValid() and self.rect().intersects(alvo):
                break                                         # alvo não visível: pula o passo
        destino = alvo.adjusted(-MARGEM, -MARGEM, MARGEM, MARGEM).intersected(self.rect())
        self.balao.estilizar()
        self.balao.mostrar_passo(self._numero(self.i), self.total, p)
        self._anim.stop()
        self._anim.setStartValue(self.buraco if not self.buraco.isNull() else destino)
        self._anim.setEndValue(destino)
        self._anim.start()
        QTimer.singleShot(300, lambda: setattr(self, "_clique_ativo", True))

    def _centralizar_balao(self):
        self.balao.adjustSize()
        self.balao.move((self.width() - self.balao.width()) // 2, (self.height() - self.balao.height()) // 2)
        self.balao.show(); self.balao.raise_()

    def _mostrar_intro(self, p: Passo):
        self._anim.stop()
        self.buraco = QRect()
        self._atualizar_mascara()
        mais = any(q.intro for q in self.passos[self.i + 1:])
        self.balao.estilizar()
        self.balao.mostrar_intro(p, self._numero(self.i), self.total, mais)
        self._centralizar_balao()
        self.update()

    def _fim(self):
        self.buraco = QRect()
        self._atualizar_mascara()
        self.balao.estilizar()
        if self.nome:
            titulo = "✔ Tópico concluído"
            texto = (f"Você concluiu <b>{self.nome}</b>." +
                     (" Quer seguir para o próximo tópico?" if self.seguinte else
                      " Os outros tópicos ficam na página <b>🎓 Tutoriais</b> da <b>❓ Ajuda</b> (F1)."))
        else:
            titulo = "🎉 Pronto!"
            texto = ("Você conheceu as principais partes do app. Sempre que precisar, use o botão "
                     "<b>❓ Ajuda</b> (ou a tecla <b>F1</b>): lá ficam os tutoriais por tópico e subtópico.")
        self.balao.mostrar_fim(titulo, texto, self.seguinte[0] if self.seguinte else None)
        self._centralizar_balao()
        self.update()

    # ---------------------------------------------------------------- desenho
    def _mover_buraco(self, r):
        self.buraco = QRect(r)
        self._atualizar_mascara()
        self._posicionar_balao()
        self.update()

    def _atualizar_mascara(self):
        """O recorte fica fora da máscara: o clique ali chega ao app (o filtro decide se executa)."""
        regiao = QRegion(self.rect())
        if not self.buraco.isNull():
            regiao = regiao.subtracted(QRegion(self.buraco))
        self.setMask(regiao)

    def _posicionar_balao(self):
        b, r, W, H, esp = self.balao, self.buraco, self.width(), self.height(), 14
        b.adjustSize()
        if r.isNull():
            self._centralizar_balao(); return
        if r.bottom() + esp + b.height() < H:           # embaixo
            x, y = r.center().x() - b.width() // 2, r.bottom() + esp
        elif r.top() - esp - b.height() > 0:            # em cima
            x, y = r.center().x() - b.width() // 2, r.top() - esp - b.height()
        elif r.right() + esp + b.width() < W:           # à direita
            x, y = r.right() + esp, r.center().y() - b.height() // 2
        else:                                           # à esquerda
            x, y = r.left() - esp - b.width(), r.center().y() - b.height() // 2
        b.move(max(8, min(x, W - b.width() - 8)), max(8, min(y, H - b.height() - 8)))
        b.show(); b.raise_()

    def _pulsar(self):
        self.fase = (self.fase + 0.08) % 2.0
        if not self.buraco.isNull():
            self.update(self.buraco.adjusted(-12, -12, 12, 12))

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0, self.alfa))
        if not self.buraco.isNull():
            onda = abs(1.0 - self.fase)                 # 1 → 0 → 1
            cor = QColor(tema.cor("destaque")); cor.setAlpha(int(120 + 135 * onda))
            p.setPen(QPen(cor, 3 + 2 * onda)); p.setBrush(Qt.NoBrush)
            caminho = QPainterPath(); caminho.addRoundedRect(self.buraco.adjusted(-3, -3, 3, 3), 8, 8)
            p.drawPath(caminho)

    # ------------------------------------------------------------------ eventos
    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.encerrar()

    def mousePressEvent(self, ev):      # clique fora da área destacada: não faz nada
        ev.accept()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if obj is self.janela and t == QEvent.Resize:
            self.setGeometry(self.janela.rect())
            if self._intro_atual() or self.i >= len(self.passos):
                self._atualizar_mascara(); self._centralizar_balao()
            elif 0 <= self.i < len(self.passos):
                alvo = self.passos[self.i].alvo()
                if alvo is not None:
                    self.buraco = alvo.adjusted(-MARGEM, -MARGEM, MARGEM, MARGEM).intersected(self.rect())
                self._atualizar_mascara(); self._posicionar_balao()
            return False
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick) \
                and 0 <= self.i < len(self.passos) and not self.buraco.isNull() and not self._intro_atual():
            pos = self.mapFromGlobal(ev.globalPosition().toPoint())
            if not self.buraco.contains(pos) or not isinstance(obj, QWidget) or obj.window() is not self.janela:
                return False
            passo = self.passos[self.i]
            if t == QEvent.MouseButtonRelease and self._clique_ativo:
                self._clique_ativo = False
                QTimer.singleShot(200 if passo.executa else 100, self._proximo)
            return not passo.executa          # bloqueia o clique em botões que executariam algo
        if t in (QEvent.KeyPress, QEvent.Wheel) and isinstance(obj, QWidget) and obj.window() is self.janela \
                and obj is not self and not self.isAncestorOf(obj):
            if t == QEvent.KeyPress and ev.key() == Qt.Key_Escape:
                self.encerrar()
            return True                       # teclado/rolagem no app ficam parados durante o tutorial
        return False


# ===================================================================== roteiro
def roteiro(j) -> list[Topico]:
    """Tópicos → subtópicos → passos, na ordem de ESTRUTURA."""
    R = lambda *w: (lambda: rect_de(j, *w))
    aba = lambda w: (lambda: rect_aba(j, j.abas, j.abas.indexOf(w)))
    ir = lambda w: (lambda: j.abas.setCurrentWidget(w))
    painel = j.abas.widget(0)
    tem_notas = j.tabela.rowCount() > 0

    def rolar_para(w):
        return lambda: (j.abas.setCurrentWidget(painel), j.sc_detalhe.ensureWidgetVisible(w, 10, 10))

    def coluna(col):
        return lambda: rect_coluna(j, j.tabela, col)

    def selecionar_nota(estados=("erro",), depois=None, com_material=False):
        """Seleciona uma nota com a conferência pedida (para o detalhe ter o que mostrar)."""
        def f():
            j.abas.setCurrentWidget(painel)
            t = j.tabela
            linhas = [r for r in range(t.rowCount())
                      if j.conf.get(t.item(r, 0).data(Qt.UserRole + 1), {}).get("estado") in estados]
            if com_material:
                linhas = sorted(linhas, key=lambda r: not j.conf.get(t.item(r, 0).data(Qt.UserRole + 1),
                                                                     {}).get("materiais"))
            if linhas and t.currentRow() != linhas[0]:
                t.selectRow(linhas[0])
            QApplication.processEvents()
            if depois is not None:
                j.sc_detalhe.ensureWidgetVisible(depois, 10, 10)
        return f

    def nota_com_itens(depois=None):
        return selecionar_nota(("erro", "alerta", "ok"), depois, com_material=True)

    def ir_materiais():
        j.abas.setCurrentWidget(j.aba_materiais)

    def ir_regras(sub=0):
        return lambda: (j.abas.setCurrentWidget(j.aba_regras), j.aba_regras.sub.setCurrentIndex(sub))

    passos = {
        "inicio": [
            [Passo("Escolha a empresa", "Aqui você escolhe qual empresa acompanhar. Tudo no painel muda conforme "
                   "a empresa escolhida.", R(j.combo), preparar=ir(painel)),
             Passo("Atualizar a empresa", "Busca as notas atuais da empresa escolhida e, no final, baixa os XML que "
                   "faltam. A data da última atualização aparece ao lado da empresa.", R(j.bt_atualizar)),
             Passo("Atualizar todas", "Faz a mesma atualização para todas as empresas cadastradas, uma depois da "
                   "outra.", R(j.bt_todas)),
             Passo("Navegador oculto", "Marcado, a busca acontece sem abrir janela. Desmarque para acompanhar na "
                   "tela.", R(j.chk_oculto))],
            [Passo("Aba Empresas", "Clique nesta aba para ver o cadastro das empresas.", aba(j.abas.widget(2)),
                   executa=True),
             Passo("Cadastrar empresa", "Use “+ Nova empresa” para cadastrar: nome, Inscrição Suframa, login, senha e a "
                   "<b>finalidade</b> padrão das compras (ex.: geração de energia = Uso e consumo). "
                   "“Editar” e “Excluir” ficam ao lado.", R(j.bt_nova_emp), preparar=ir(j.abas.widget(2)))],
        ],
        "painel": [
            [Passo("Resumo da empresa", "Os cartões mostram quantas notas aguardam confirmação, quantas são críticas, "
                   "em atenção, erradas na conferência do XML, com transporte pendente e sem ação da equipe.",
                   R(j.c_total, j.c_crit, j.c_aten, j.c_errada, j.c_transp, j.c_pend), preparar=ir(painel)),
             Passo("Filtros e busca", "Procure por NF, remetente, CNPJ, PIN ou chave e filtre por prioridade, status, "
                   "resultado da conferência ou <b>material</b> (ex.: só gás natural, ou só itens sem material).",
                   R(j.f_busca, j.f_prior, j.f_status, j.f_conf, j.f_mat, j.f_fora))],
            [Passo("Lista de notas", ("Cada linha é uma nota. A cor indica a prioridade: vermelho é crítica, amarelo é "
                                      "atenção. Clique numa nota para ver os detalhes.") if tem_notas else
                   "Aqui aparecem as notas da empresa, coloridas pela prioridade, depois da primeira atualização.",
                   R(j.tabela), executa=tem_notas),
             Passo("XML pendentes", "Baixa de uma vez o XML das notas que ainda não têm, começando pelas mais "
                   "urgentes (até 200 por vez). Sem XML não há conferência nem material.", R(j.bt_xml_lote))],
            [Passo("Ação da equipe", "Registre o status da nota, quem está cuidando e uma observação. "
                   "“Salvar ação” guarda no histórico.", R(j.grupo_acao), preparar=rolar_para(j.grupo_acao)),
             Passo("XML da nota", "Resumo do XML da nota. “Ver NF-e completa” mostra tudo (itens, impostos e todos os "
                   "campos); “Consultar XML” baixa o XML só desta nota.", R(j.grupo_xml),
                   preparar=rolar_para(j.grupo_xml)),
             Passo("Abrir no SIMNAC", "Abre o acesso da empresa já na tela certa para confirmar o recebimento ou "
                   "recusar a nota. Depois, registre o que fez em “Ação da equipe”.", R(j.bt_abrir))],
        ],
        "conferencia": [
            [Passo("Coluna Conferência XML", "Resultado de cada nota: <b>✖ Nota errada</b> (vermelho), "
                   "<b>⚠ Alerta</b> (laranja) ou <b>✔ OK</b>. O cartão “Notas erradas” soma as erradas.",
                   coluna(j.COL_CONF), preparar=ir(painel)),
             Passo("Conferência no detalhe", "Mostra cada problema, em qual item e a ação sugerida. Regras padrão: "
                   "pedido de compra vazio, desoneração sem motivo 7 (SUFRAMA), inscrição SUFRAMA e o mapa dos "
                   "incentivos.", R(j.grupo_conf), preparar=selecionar_nota(("erro", "alerta"), j.grupo_conf)),
             Passo("Finalidade da entrada", "“Automática” usa o <b>material</b> de cada item e, sem material, a "
                   "finalidade da empresa. Escolher uma finalidade aqui vale para todos os itens só desta nota.",
                   R(j.cf_finalidade), preparar=rolar_para(j.cf_finalidade))],
            [Passo("Registrar como Nota errada", "Grava o status “Nota errada — solicitar carta de correção” com os "
                   "problemas na observação.", R(j.bt_nota_errada), preparar=selecionar_nota(("erro",), j.bt_nota_errada)),
             Passo("Texto da carta de correção", "Monta o e-mail para o fornecedor com os problemas e as correções, "
                   "pronto para copiar.", R(j.bt_carta), preparar=rolar_para(j.bt_carta))],
        ],
        "materiais": [
            [Passo("Coluna Material", "Mostra o material dos itens da nota e a finalidade (ex.: “Gás natural · Uso e "
                   "consumo”). “Não cadastrado” em laranja = item sem material: a finalidade vem da empresa.",
                   coluna(j.COL_MATERIAL), preparar=ir(painel)),
             Passo("Materiais da nota", "Cada item da nota com o material e a finalidade usada no mapa dos incentivos. "
                   "Em negrito: finalidade definida pelo material.", R(j.grupo_mat),
                   preparar=nota_com_itens(j.grupo_mat)),
             Passo("Cadastrar a partir do item", "Selecione um item sem material e clique aqui (ou dê duplo clique no "
                   "item): o cadastro abre com NCM, código e descrição preenchidos. Ao salvar, vale para os próximos "
                   "itens iguais.", R(j.bt_mat_item), preparar=rolar_para(j.bt_mat_item))],
            [Passo("Aba Materiais", "Clique nesta aba para ver o cadastro de materiais.", aba(j.aba_materiais),
                   executa=True),
             Passo("Lista de materiais", "Cada material diz como reconhecer o item (NCM, palavra na descrição ou "
                   "código) e a finalidade. Já vêm cadastrados: <b>Gás natural = Uso e consumo</b> e "
                   "<b>Equipamentos de tecnologia</b>. Duplo clique edita.", R(j.aba_materiais.t_mat),
                   preparar=ir_materiais),
             Passo("Novo material", "Cadastre um material: nome, como identificar (NCM, palavras, código) e a "
                   "finalidade. A prévia mostra quantos itens das notas ele pega.", R(j.aba_materiais.bt_novo),
                   preparar=ir_materiais),
             Passo("Itens das notas", "Itens dos XML da empresa escolhida. Com “Só itens sem material”, sobra o que "
                   "falta cadastrar; selecione e use “Cadastrar material com o item selecionado”.",
                   R(j.aba_materiais.grupo_itens), preparar=ir_materiais),
             Passo("Salvar alterações", "Nada vale até salvar. Ao salvar, a finalidade dos itens e a conferência são "
                   "refeitas em todas as notas.", R(j.aba_materiais.bt_salvar), preparar=ir_materiais)],
            [Passo("Regra de valor", "Um material pode mudar de finalidade pelo valor. Ex.: equipamentos de tecnologia "
                   "ficam em <b>Uso e consumo</b> até R$ 1.200,00 por unidade e viram <b>Ativo imobilizado</b> acima "
                   "disso. Configure em “Outra finalidade acima de um valor”.",
                   lambda: rect_coluna(j, j.aba_materiais.t_mat, 4, 4), preparar=ir_materiais),
             Passo("Ordem da lista", "Vale o <b>primeiro</b> material da lista que identificar o item. Use ▲ e ▼ para "
                   "colocar os mais específicos (ex.: um código de produto) acima dos mais gerais (ex.: um NCM).",
                   R(j.aba_materiais.bt_subir, j.aba_materiais.bt_descer), preparar=ir_materiais)],
        ],
        "regras": [
            [Passo("Aba Regras", "Clique nesta aba para ver e editar as regras de conferência do XML.",
                   aba(j.aba_regras), executa=True),
             Passo("Criar uma regra", "Use “+ Nova regra”: escolha o campo do XML (inclusive material e finalidade do "
                   "item), a condição e se o resultado é “Nota errada” ou “Alerta”.", R(j.aba_regras.bt_nova_regra),
                   preparar=ir_regras(0)),
             Passo("Salvar as regras", "Nada vale até clicar em “Salvar alterações”. Exportar/Importar compartilham as "
                   "regras com a equipe.", R(j.aba_regras.bt_salvar), preparar=ir_regras(0))],
            [Passo("Mapa de incentivos", "O que é isento (ICMS, IPI, PIS/COFINS, II) por localidade, origem e "
                   "finalidade — conforme o mapa da SUFRAMA. A finalidade de cada item vem do material.",
                   R(j.aba_regras.t_mapa), preparar=ir_regras(1)),
             Passo("Municípios e NCM", "Onde fica cada área (ZFM, ALC) e os produtos sem incentivo (nota 7 do mapa).",
                   lambda: uniao(rect_aba(j, j.aba_regras.sub, 2), rect_aba(j, j.aba_regras.sub, 3)),
                   preparar=ir_regras(1))],
        ],
        "relatorios": [
            [Passo("Exportar Excel", "Gera a planilha da empresa: notas, conferência, materiais (um item por linha), "
                   "itens e itens do XML.", R(j.bt_excel), preparar=ir(painel)),
             Passo("Visão geral", "Clique nesta aba para ver todas as empresas lado a lado.", aba(j.abas.widget(1)),
                   executa=True),
             Passo("Todas as empresas", "Cada linha resume uma empresa. Duplo clique abre o painel dela.",
                   R(j.t_geral), preparar=ir(j.abas.widget(1)))],
            [Passo("Log", "Clique nesta aba: ela mostra o passo a passo da última atualização e os erros, se houver.",
                   aba(j.w_log), executa=True)],
        ],
        "ajuda": [
            [Passo("De volta ao painel", "Clique para voltar ao painel da empresa.", aba(painel), executa=True),
             Passo("Ajuda", "O manual rápido fica aqui (ou na tecla F1) e abre no assunto da aba em que você está. "
                   "“▶ Tutorial deste assunto” mostra só os tutoriais daquele assunto; a página “🎓 Tutoriais” "
                   "tem todos.", R(j.bt_ajuda)),
             Passo("Tema", "Troca entre o visual claro e o escuro.", R(j.bt_tema))],
        ],
    }

    topicos = []
    for tid, icone, titulo, descricao, subs in ESTRUTURA:
        lista = passos[tid]
        assert len(lista) == len(subs), f"tutorial: {tid} tem {len(lista)} subtópicos, ESTRUTURA diz {len(subs)}"
        t = Topico(tid, icone, titulo, descricao)
        for titulo_sub, ps in zip(subs, lista):
            for p in ps:
                p.topico, p.subtopico = t.nome, titulo_sub
            t.subtopicos.append(Subtopico(titulo_sub, ps))
        topicos.append(t)
    return topicos


def _intro(t: Topico, numero: int, total: int, preparar=None) -> Passo:
    itens = "".join(f"<li>{s.titulo}</li>" for s in t.subtopicos)
    return Passo(t.nome, f"{t.descricao}<br><br><b>Nesta parte:</b><ol style='margin-top:2px'>{itens}</ol>",
                 lambda: None, preparar=preparar, topico=t.nome, intro=True, etapa=f"Tópico {numero} de {total}")


def _preparar_inicio(j, t: Topico):
    """Antes da tela de abertura: abre a aba do primeiro passo (ou o painel, se o 1º passo é clicar numa aba)."""
    primeiro = t.subtopicos[0].passos[0]
    if primeiro.preparar and not primeiro.executa:
        return primeiro.preparar
    return lambda: j.abas.setCurrentIndex(0)


def passos_topico(j, tid: str, com_intro: bool = True) -> list[Passo]:
    tops = roteiro(j)
    for n, t in enumerate(tops, 1):
        if t.id == tid:
            ps = [p for s in t.subtopicos for p in s.passos]
            return ([_intro(t, n, len(tops), _preparar_inicio(j, t))] if com_intro else []) + ps
    return []


def passos_subtopico(j, tid: str, indice: int) -> list[Passo]:
    for t in roteiro(j):
        if t.id == tid and 0 <= indice < len(t.subtopicos):
            return list(t.subtopicos[indice].passos)
    return []


def passos_completo(j) -> list[Passo]:
    tops = roteiro(j)
    saida = []
    for n, t in enumerate(tops, 1):
        saida.append(_intro(t, n, len(tops), _preparar_inicio(j, t)))
        saida += [p for s in t.subtopicos for p in s.passos]
    return saida


def titulo_topico(tid: str) -> str:
    return next((f"{ic} {ti}" for i, ic, ti, _, _ in ESTRUTURA if i == tid), tid)


def proximo_topico(tid: str) -> str | None:
    ids = [e[0] for e in ESTRUTURA]
    return ids[ids.index(tid) + 1] if tid in ids and ids.index(tid) + 1 < len(ids) else None


def passos_resumo(j) -> list[Passo]:
    """Apresentação curta das áreas principais do aplicativo."""
    R = lambda *w: (lambda: rect_de(j, *w))
    painel = j.abas.widget(0)
    ps = [
        Passo("Painel da empresa", "Escolha uma empresa e atualize as notas. Os cartões e a lista mostram o que precisa "
              "de atenção.", R(j.combo, j.bt_atualizar, j.c_total, j.tabela), preparar=lambda: j.abas.setCurrentWidget(painel)),
        Passo("Encontre o que precisa", "Use a busca e os filtros para localizar notas por número, remetente, PIN, "
              "prioridade, status, conferência ou material.", R(j.f_busca, j.f_prior, j.f_status, j.f_conf, j.f_mat)),
        Passo("Material de cada nota", "A coluna Material mostra o material dos itens e a finalidade (ex.: gás natural = "
              "uso e consumo). O cadastro fica na aba Materiais.", lambda: rect_coluna(j, j.tabela, j.COL_MATERIAL)),
        Passo("Acompanhe cada nota", "Selecione uma nota para consultar seus dados, materiais, XML e registrar a ação da "
              "equipe.", R(j.grupo_acao, j.grupo_mat)),
        Passo("Conferência do XML", "Cada nota é conferida pelo XML: pedido vazio ou motivo da desoneração diferente de 7 "
              "viram “Nota errada”, com a ação sugerida.", R(j.grupo_conf),
              preparar=lambda: (j.abas.setCurrentWidget(painel), j.sc_detalhe.ensureWidgetVisible(j.grupo_conf, 10, 10))),
        Passo("Outras áreas", "Visão geral, cadastro de empresas, materiais, regras de conferência e o log ficam nas abas.",
              lambda: uniao(rect_aba(j, j.abas, 1), rect_aba(j, j.abas, j.abas.count() - 1))),
        Passo("Ajuda e preferências", "A ajuda reúne os tutoriais por tópico e subtópico. O botão ao lado troca o tema.",
              R(j.bt_ajuda, j.bt_tema)),
    ]
    for p in ps:
        p.topico = "⚡ Resumo rápido"
    return ps
