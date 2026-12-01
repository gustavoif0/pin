"""
tutorial.py — tutorial guiado com efeito de holofote.

A tela escurece e só a área do passo atual fica iluminada (com borda pulsando). Um balão explica o que é
aquilo e o tutorial espera o usuário clicar na área destacada para seguir. Em botões que executariam algo
(atualizar, exportar, consultar…), o clique só avança o tutorial — nada é executado. Navegar entre abas e
selecionar uma nota funcionam de verdade. No fim: "Entendi" ou "Fazer novamente".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QRect, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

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


def rect_de(janela: QWidget, *widgets: QWidget) -> QRect | None:
    """Retângulo (coordenadas da janela) que cobre os widgets visíveis informados."""
    r = QRect()
    for w in widgets:
        if w is not None and w.isVisible():
            r = r.united(QRect(w.mapTo(janela, QPoint(0, 0)), w.size()))
    return r if not r.isNull() else None


def rect_aba(janela: QWidget, abas, indice: int) -> QRect | None:
    barra = abas.tabBar()
    if not barra.isVisible() or indice >= barra.count():
        return None
    tr = barra.tabRect(indice)
    return QRect(barra.mapTo(janela, tr.topLeft()), tr.size())


class _Balao(QFrame):
    pular = Signal()
    entendi = Signal()
    de_novo = Signal()

    def __init__(self, pai):
        super().__init__(pai)
        self.setObjectName("balao")
        self.setFixedWidth(360)
        lay = QVBoxLayout(self); lay.setContentsMargins(16, 12, 16, 12); lay.setSpacing(6)
        self.l_passo = QLabel(); self.l_titulo = QLabel(); self.l_texto = QLabel(); self.l_dica = QLabel()
        for l in (self.l_titulo, self.l_texto, self.l_dica):
            l.setWordWrap(True)
        lay.addWidget(self.l_passo); lay.addWidget(self.l_titulo); lay.addWidget(self.l_texto); lay.addWidget(self.l_dica)
        bts = QHBoxLayout(); bts.setSpacing(8)
        self.b_pular = QPushButton("Pular tutorial"); self.b_pular.clicked.connect(self.pular)
        self.b_novo = QPushButton("Fazer novamente"); self.b_novo.clicked.connect(self.de_novo)
        self.b_ok = QPushButton("Entendi"); self.b_ok.setObjectName("primario"); self.b_ok.clicked.connect(self.entendi)
        bts.addWidget(self.b_pular); bts.addStretch(); bts.addWidget(self.b_novo); bts.addWidget(self.b_ok)
        lay.addLayout(bts)
        self.estilizar()

    def estilizar(self):
        self.setStyleSheet(
            f"QFrame#balao {{ background:{tema.cor('superficie')}; border:2px solid {tema.cor('destaque')};"
            f" border-radius:10px; }} QFrame#balao QLabel {{ border:none; background:transparent; }}")
        self.l_passo.setStyleSheet(f"color:{tema.cor('suave')}; font-size:8.5pt;")
        self.l_titulo.setStyleSheet(f"color:{tema.cor('destaque')}; font-size:12.5pt; font-weight:700;")
        self.l_texto.setStyleSheet(f"color:{tema.cor('texto')}; font-size:10pt;")
        self.l_dica.setStyleSheet(f"color:{tema.cor('laranja')}; font-size:9pt; font-weight:600;")

    def mostrar_passo(self, n, total, passo: Passo):
        self.l_passo.setText(f"Passo {n} de {total}")
        self.l_titulo.setText(passo.titulo); self.l_texto.setText(passo.texto)
        self.l_dica.setText("👆 Clique na área destacada para continuar." if not passo.executa
                            else "👆 Clique na área destacada (este clique funciona de verdade).")
        for w in (self.l_passo, self.l_dica, self.b_pular):
            w.setVisible(True)
        self.b_novo.setVisible(False); self.b_ok.setVisible(False)
        self.adjustSize()

    def mostrar_fim(self):
        self.l_passo.setVisible(False); self.l_dica.setVisible(False); self.b_pular.setVisible(False)
        self.l_titulo.setText("🎉 Pronto!")
        self.l_texto.setText("Você conheceu as principais partes do app. Sempre que precisar, use o botão "
                             "<b>❓ Ajuda</b> (ou a tecla <b>F1</b>) — o tutorial também pode ser refeito por lá.")
        self.b_novo.setVisible(True); self.b_ok.setVisible(True)
        self.adjustSize()


class Tutorial(QWidget):
    """Camada por cima da janela principal: escurece tudo, menos o alvo do passo atual."""
    terminou = Signal()

    def __init__(self, janela: QWidget, passos: list[Passo], ao_terminar: Callable[[], None] | None = None):
        super().__init__(janela)
        self.janela, self.passos, self.ao_terminar = janela, passos, ao_terminar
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
            alvo = p.alvo()
            if alvo is not None and alvo.isValid() and self.rect().intersects(alvo):
                break                                         # alvo não visível: pula o passo
        destino = alvo.adjusted(-MARGEM, -MARGEM, MARGEM, MARGEM).intersected(self.rect())
        self.balao.estilizar()
        self.balao.mostrar_passo(self.i + 1, len(self.passos), p)
        self._anim.stop()
        self._anim.setStartValue(self.buraco if not self.buraco.isNull() else destino)
        self._anim.setEndValue(destino)
        self._anim.start()
        QTimer.singleShot(300, lambda: setattr(self, "_clique_ativo", True))

    def _fim(self):
        self.buraco = QRect()
        self._atualizar_mascara()
        self.balao.estilizar()
        self.balao.mostrar_fim()
        self.balao.move((self.width() - self.balao.width()) // 2, (self.height() - self.balao.height()) // 2)
        self.balao.show(); self.balao.raise_()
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
            if 0 <= self.i < len(self.passos):
                alvo = self.passos[self.i].alvo()
                if alvo is not None:
                    self.buraco = alvo.adjusted(-MARGEM, -MARGEM, MARGEM, MARGEM).intersected(self.rect())
                self._atualizar_mascara(); self._posicionar_balao()
            elif self.i >= len(self.passos):
                self._fim()
            return False
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick) \
                and 0 <= self.i < len(self.passos) and not self.buraco.isNull():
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


def passos_padrao(j) -> list[Passo]:
    """Passos detalhados, cada um disponível como tutorial independente."""
    R = lambda *w: (lambda: rect_de(j, *w))
    aba = lambda i: (lambda: rect_aba(j, j.abas, i))
    ir = lambda i: (lambda: j.abas.setCurrentIndex(i))
    tem_notas = j.tabela.rowCount() > 0

    def rolar_para(w):
        return lambda: (j.abas.setCurrentIndex(0), j.sc_detalhe.ensureWidgetVisible(w, 10, 10))

    return [
        Passo("Escolha a empresa", "Aqui você escolhe qual empresa acompanhar. Tudo no painel muda conforme "
              "a empresa escolhida.", R(j.combo), preparar=ir(0)),
        Passo("Atualizar a empresa", "Busca as notas atuais da empresa escolhida e, no final, baixa os XML que "
              "faltam. A data da última atualização aparece ao lado da empresa.", R(j.bt_atualizar)),
        Passo("Atualizar todas", "Faz a mesma atualização para todas as empresas cadastradas, uma depois da outra.",
              R(j.bt_todas)),
        Passo("Navegador oculto", "Marcado, a busca acontece sem abrir janela. Desmarque para acompanhar na tela.",
              R(j.chk_oculto)),
        Passo("Resumo da empresa", "Os cartões mostram quantas notas aguardam confirmação, quantas são críticas, "
              "em atenção, erradas na conferência do XML, com transporte pendente e sem ação da equipe.",
              R(j.c_total, j.c_crit, j.c_aten, j.c_errada, j.c_transp, j.c_pend)),
        Passo("Filtros e busca", "Procure por NF, remetente, CNPJ, PIN ou chave e filtre por prioridade, status ou "
              "resultado da conferência do XML (ex.: só as notas erradas).",
              R(j.f_busca, j.f_prior, j.f_status, j.f_conf, j.f_fora)),
        Passo("XML pendentes", "Baixa de uma vez o XML das notas que ainda não têm, começando pelas mais urgentes "
              "(até 200 por vez).", R(j.bt_xml_lote)),
        Passo("Lista de notas", ("Cada linha é uma nota. A cor indica a prioridade: vermelho é crítica, amarelo é "
                                 "atenção. Clique numa nota para ver os detalhes.") if tem_notas else
              "Aqui aparecem as notas da empresa, coloridas pela prioridade, depois da primeira atualização.",
              R(j.tabela), executa=tem_notas),
        Passo("Ação da equipe", "Registre o status da nota, quem está cuidando e uma observação. "
              "“Salvar ação” guarda no histórico.", R(j.grupo_acao), preparar=rolar_para(j.grupo_acao)),
        Passo("Conferência do XML", "O app confere o XML da nota pelas regras: pedido de compra vazio, motivo da "
              "desoneração diferente de 7 e o mapa dos incentivos. “Nota errada” traz a ação sugerida; use "
              "“Texto da carta de correção” para pedir a correção ao fornecedor.", R(j.grupo_conf),
              preparar=rolar_para(j.grupo_conf)),
        Passo("XML da nota", "Resumo do XML da nota. “Ver NF-e completa” mostra tudo (itens, impostos e todos os "
              "campos); “Consultar XML” baixa o XML só desta nota.", R(j.grupo_xml), preparar=rolar_para(j.grupo_xml)),
        Passo("Abrir no SIMNAC", "Abre o acesso da empresa já na tela certa para confirmar o recebimento ou recusar "
              "a nota. Depois, registre o que fez em “Ação da equipe”.", R(j.bt_abrir)),
        Passo("Exportar Excel", "Gera uma planilha da empresa com as notas, os itens e os itens do XML.",
              R(j.bt_excel)),
        Passo("Visão geral", "Clique nesta aba para ver todas as empresas lado a lado.", aba(1), executa=True),
        Passo("Todas as empresas", "Cada linha resume uma empresa. Duplo clique abre o painel dela.",
              R(j.t_geral), preparar=ir(1)),
        Passo("Empresas", "Clique nesta aba para ver o cadastro das empresas.", aba(2), executa=True),
        Passo("Cadastrar empresa", "Use “+ Nova empresa” para cadastrar; “Editar” e “Excluir” ficam ao lado.",
              R(j.bt_nova_emp), preparar=ir(2)),
        Passo("Regras", "Clique nesta aba para ver e editar as regras de conferência do XML e o mapa dos incentivos.",
              aba(j.abas.indexOf(j.aba_regras)), executa=True),
        Passo("Criar uma regra", "Use “+ Nova regra” para criar a sua: escolha o campo do XML, a condição e se o "
              "resultado é “Nota errada” ou “Alerta”. As outras sub-abas editam o mapa, os municípios e os NCM. "
              "Nada vale até clicar em “Salvar alterações”.", R(j.aba_regras.bt_nova_regra),
              preparar=lambda: (j.abas.setCurrentWidget(j.aba_regras), j.aba_regras.sub.setCurrentIndex(0))),
        Passo("Log", "Clique nesta aba: ela mostra o passo a passo da última atualização e os erros, se houver.",
              aba(j.abas.indexOf(j.w_log)), executa=True),
        Passo("De volta ao painel", "Clique para voltar ao painel da empresa.", aba(0), executa=True),
        Passo("Ajuda", "O manual rápido fica aqui (ou na tecla F1). Por ele você também refaz este tutorial.",
              R(j.bt_ajuda)),
        Passo("Tema", "Troca entre o visual claro e o escuro.", R(j.bt_tema)),
    ]


def passos_resumo(j) -> list[Passo]:
    """Apresentação curta das áreas principais do aplicativo."""
    R = lambda *w: (lambda: rect_de(j, *w))
    return [
        Passo("Painel da empresa", "Escolha uma empresa e atualize as notas. Os cartões e a lista mostram o que precisa de atenção.", R(j.combo, j.bt_atualizar, j.c_total, j.tabela)),
        Passo("Encontre o que precisa", "Use a busca e os filtros para localizar notas por número, remetente, PIN, prioridade ou status.", R(j.f_busca, j.f_prior, j.f_status)),
        Passo("Acompanhe cada nota", "Selecione uma nota para consultar seus dados, XML e registrar a ação da equipe.", R(j.grupo_acao, j.grupo_xml)),
        Passo("Conferência do XML", "Cada nota é conferida pelo XML: pedido vazio ou motivo da desoneração diferente de 7 viram “Nota errada”, com a ação sugerida.", R(j.grupo_conf),
              preparar=lambda: (j.abas.setCurrentIndex(0), j.sc_detalhe.ensureWidgetVisible(j.grupo_conf, 10, 10))),
        Passo("Outras áreas", "Acesse a visão geral das empresas, o cadastro, as regras de conferência e o log pelas abas.", lambda: rect_aba(j, j.abas, 1)),
        Passo("Ajuda e preferências", "A ajuda reúne os tutoriais de cada atividade. O botão ao lado troca o tema.", R(j.bt_ajuda, j.bt_tema)),
    ]


def tutoriais_individuais(j) -> list[tuple[str, list[Passo]]]:
    """Retorna um tutorial curto e independente para cada atividade do roteiro detalhado."""
    return [(p.titulo, [p]) for p in passos_padrao(j)]
