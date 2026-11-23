"""
ajuda.py — manual rápido do app (botão "❓ Ajuda", tecla F1 e boas-vindas na primeira abertura).

Texto curto, só para situar o usuário: o que cada parte faz e como usar.
"""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QListWidget, QPushButton, QSplitter, QTextBrowser, QVBoxLayout,
)

import tema

_CONFIG = ("Bemol", "LiberacaoPIN")

# (título no menu, conteúdo em HTML simples)
TOPICOS = [
    ("👋 Boas-vindas", """
<h2>Bem-vindo ao Liberação de PIN</h2>
<p>Este app reúne, por empresa, as notas que estão <b>aguardando a confirmação de recebimento da mercadoria</b>
e ajuda a equipe a acompanhar cada uma até a liberação.</p>
<h3>Em 4 passos</h3>
<ol>
<li><b>Cadastre a empresa</b> na aba <i>Empresas</i>.</li>
<li><b>Escolha a empresa</b> no topo e clique em <b>⟳ Atualizar empresa</b> para trazer as notas.</li>
<li>No <i>Painel da empresa</i>, veja as notas por <b>prioridade</b> e clique numa nota para ver os detalhes.</li>
<li>Registre o que foi feito em <b>Ação da equipe</b>.</li>
</ol>
<p>Prefere ver na prática? Clique em <b>▶ Tutorial guiado</b>, aqui embaixo: o app mostra, passo a passo,
onde clicar.</p>
<p>Use os tópicos ao lado para conhecer cada parte. Esta ajuda abre a qualquer momento pelo botão
<b>❓ Ajuda</b> ou pela tecla <b>F1</b>.</p>
"""),
    ("🏢 Empresas", """
<h2>Empresas</h2>
<p>Na aba <i>Empresas</i> fica o cadastro das empresas acompanhadas.</p>
<ul>
<li><b>+ Nova empresa</b>: informe nome, Inscrição Suframa, login e senha de acesso.</li>
<li><b>Editar</b> (ou duplo clique na linha): altera os dados.</li>
<li><b>Excluir</b>: tira a empresa do cadastro. O histórico de notas e os XML continuam guardados.</li>
</ul>
<p>As empresas cadastradas aparecem na lista <b>Empresa</b>, no topo da janela.</p>
"""),
    ("⟳ Atualizar notas", """
<h2>Atualizar notas</h2>
<ul>
<li><b>⟳ Atualizar empresa</b>: busca as notas atuais da empresa escolhida no topo.</li>
<li><b>⟳ Atualizar todas</b>: faz o mesmo para todas as empresas, uma depois da outra.</li>
<li><b>Navegador oculto</b>: marcado, a busca acontece sem abrir janela de navegador.
Desmarcado, você acompanha a busca na tela (útil se aparecer alguma verificação para resolver).</li>
<li><b>Cancelar</b>: aparece durante a busca e interrompe após a nota atual.</li>
</ul>
<p>Ao final, a data da <b>Última atualização</b> aparece no topo. Durante a busca, a barra no rodapé mostra o andamento.
Ao atualizar, o app também baixa o XML das notas que ainda não têm.</p>
<p>Notas que deixam de aparecer (por exemplo, recebimento já confirmado) <b>não são apagadas</b>: ficam marcadas
como “Saiu do portal”.</p>
"""),
    ("📋 Painel da empresa", """
<h2>Painel da empresa</h2>
<h3>Cartões no topo</h3>
<p>Resumo rápido: notas aguardando confirmação, críticas/vencidas, em atenção, com transporte não informado e
sem ação da equipe.</p>
<h3>Cores de prioridade</h3>
<ul>
<li><b style="color:{critica}">Vencida / Crítica</b>: menos de 30 dias para a data limite de vistoria.</li>
<li><b style="color:{atencao}">Atenção</b>: de 30 a 59 dias.</li>
<li><b style="color:{normal}">No prazo</b>: 60 dias ou mais.</li>
</ul>
<p>Os dias são recalculados todo dia, mesmo sem nova atualização.</p>
<h3>Filtros</h3>
<ul>
<li><b>Busca</b>: NF, remetente, CNPJ, PIN ou chave.</li>
<li><b>Prioridade</b> e <b>status</b>: mostram só o que interessa.</li>
<li><b>Mostrar notas que saíram do portal</b>: inclui as notas já resolvidas.</li>
</ul>
<p>Clique no título de uma coluna para ordenar. Clique numa nota para abrir os detalhes à direita.</p>
"""),
    ("📝 Detalhe e ação da equipe", """
<h2>Detalhe da nota e ação da equipe</h2>
<p>Ao clicar numa nota, o painel da direita mostra a prioridade, os dados da nota e os itens.</p>
<h3>Ação da equipe</h3>
<ul>
<li><b>Status</b>: em que pé está a nota (Pendente, Em análise, Aguardando transporte, Recebimento confirmado,
Concluído…).</li>
<li><b>Responsável</b> e <b>Observação</b>: quem está cuidando e o que foi feito.</li>
<li><b>Salvar ação</b>: grava e guarda no histórico (as últimas aparecem logo abaixo).</li>
<li><b>Copiar chave</b>: copia a chave de acesso da nota.</li>
</ul>
<p>O app <b>não</b> confirma recebimento nem recusa notas sozinho: use <b>Abrir no SIMNAC</b> no topo para fazer
isso, já com o acesso da empresa aberto, e depois registre aqui o que foi feito.</p>
"""),
    ("📄 XML da nota", """
<h2>XML da nota</h2>
<p>O XML é o arquivo oficial da nota fiscal. O app lê <b>todos os campos</b> dele e mostra de forma organizada.</p>
<h3>Baixar</h3>
<ul>
<li><b>⬇ XML pendentes (N)</b>, ao lado dos filtros: baixa de uma vez o XML das notas que ainda não têm,
começando pelas mais urgentes. Até 200 notas por vez; o que passar disso fica para a próxima.</li>
<li><b>Consultar XML</b>, no detalhe da nota: baixa só o XML daquela nota.
<b>Consultar de novo</b> substitui o que já foi baixado.</li>
</ul>
<h3>Ver</h3>
<ul>
<li>No detalhe da nota aparece um resumo: emitente, destinatário, número, natureza, CFOP/NCM, valores e protocolo.</li>
<li><b>Ver NF-e completa</b> (ou duplo clique na nota) abre a nota inteira em três abas:
<i>Resumo</i>, <i>Itens</i> (com os impostos de cada item) e <i>Todos os campos</i> (com busca).</li>
<li><b>Abrir XML</b> abre o arquivo; <b>Abrir pasta</b> mostra onde os XML da empresa ficam guardados.</li>
</ul>
"""),
    ("🗂 Visão geral", """
<h2>Visão geral</h2>
<p>A aba <i>Visão geral</i> mostra <b>todas as empresas lado a lado</b>: notas aguardando, críticas, em atenção,
transporte pendente, valor total e data da última atualização.</p>
<p>Dê <b>duplo clique</b> numa empresa para abrir o painel dela.</p>
"""),
    ("📊 Exportar Excel", """
<h2>Exportar Excel</h2>
<p>O botão <b>Exportar Excel</b>, no topo, gera uma planilha da empresa escolhida com três abas:</p>
<ul>
<li><b>Notas</b>: uma linha por nota, com prioridade, dados da nota e a ação da equipe.</li>
<li><b>Itens</b>: os itens de cada nota.</li>
<li><b>Itens XML</b>: os itens lidos do XML, com NCM, CFOP, valores e impostos.</li>
</ul>
<p>Você escolhe onde salvar o arquivo.</p>
"""),
    ("🧾 Log", """
<h2>Log</h2>
<p>A aba <i>Log</i> mostra, passo a passo, o que aconteceu na última atualização ou download de XML:
quantas notas foram lidas, quantos XML vieram e o que deu errado, se algo der.</p>
<p>Se aparecer um aviso de erro ao final, é aqui que estão os detalhes.</p>
"""),
    ("🎨 Tema e atalhos", """
<h2>Tema e atalhos</h2>
<ul>
<li><b>🌙 Escuro / ☀ Claro</b> (canto direito, ao lado da ajuda): troca o visual. A escolha fica salva.</li>
<li><b>F1</b>: abre esta ajuda (e, por ela, o <b>▶ Tutorial guiado</b>).</li>
<li><b>Esc</b>: sai do tutorial guiado a qualquer momento.</li>
<li><b>Ctrl+Shift+T</b>: troca o tema.</li>
<li><b>Duplo clique numa nota</b>: abre a NF-e completa.</li>
<li><b>Duplo clique numa empresa</b> (Visão geral): abre o painel dela.</li>
</ul>
"""),
    ("❔ Dúvidas comuns", """
<h2>Dúvidas comuns</h2>
<p><b>A busca parou ou deu erro.</b> Veja a aba <i>Log</i>. Tente de novo com <b>Navegador oculto</b> desmarcado para
acompanhar na tela.</p>
<p><b>Alguma nota ficou sem XML.</b> Use <b>⬇ XML pendentes</b> ou <b>Consultar XML</b> na nota. Se ainda assim não vier,
tente mais tarde.</p>
<p><b>Os dias mudaram sem eu atualizar.</b> É esperado: eles são recalculados todo dia a partir da data limite.</p>
<p><b>Excluí uma empresa por engano.</b> Cadastre de novo com a mesma Inscrição Suframa: o histórico volta a aparecer.</p>
<p><b>Uma nota sumiu da lista.</b> Ela pode ter saído do portal. Marque <b>Mostrar notas que saíram do portal</b>.</p>
"""),
]


def deve_mostrar_ao_abrir() -> bool:
    return QSettings(*_CONFIG).value("ajuda_ao_abrir", False, type=bool)


def _salvar_mostrar_ao_abrir(valor: bool) -> None:
    QSettings(*_CONFIG).setValue("ajuda_ao_abrir", bool(valor))


class DialogoAjuda(QDialog):
    def __init__(self, parent=None, topico: int = 0):
        super().__init__(parent)
        self.setWindowTitle("Ajuda — Liberação de PIN")
        tela = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(920, tela.width() - 60), min(620, tela.height() - 80))
        lay = QVBoxLayout(self)

        split = QSplitter(Qt.Horizontal)
        self.menu = QListWidget()
        self.menu.addItems([t for t, _ in TOPICOS])
        self.menu.setMaximumWidth(240)
        self.menu.setStyleSheet("QListWidget { font-size: 10.5pt; } QListWidget::item { padding: 7px 6px; }")
        self.texto = QTextBrowser()
        self.texto.setOpenLinks(False)
        split.addWidget(self.menu); split.addWidget(self.texto)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 1)

        rodape = QHBoxLayout()
        self.chk = QCheckBox("Mostrar esta ajuda ao abrir o app")
        self.chk.setChecked(deve_mostrar_ao_abrir())
        self.chk.toggled.connect(_salvar_mostrar_ao_abrir)
        self.pediu_tutorial = False
        bt_tut = QPushButton("▶ Tutorial guiado")
        bt_tut.setToolTip("Mostra, passo a passo e na própria tela, onde clicar")
        bt_tut.clicked.connect(self._tutorial)
        bt_ant = QPushButton("◀ Anterior"); bt_ant.clicked.connect(lambda: self._ir(-1))
        bt_prox = QPushButton("Próximo ▶"); bt_prox.clicked.connect(lambda: self._ir(1))
        bt_ok = QPushButton("Fechar"); bt_ok.setObjectName("primario"); bt_ok.clicked.connect(self.accept)
        rodape.addWidget(self.chk); rodape.addStretch(); rodape.addWidget(bt_tut); rodape.addSpacing(12)
        for b in (bt_ant, bt_prox, bt_ok):
            rodape.addWidget(b)
        lay.addLayout(rodape)

        self.menu.currentRowChanged.connect(self._mostrar)
        self.menu.setCurrentRow(topico)

    def _tutorial(self):
        self.pediu_tutorial = True
        self.accept()

    def _ir(self, passo):
        self.menu.setCurrentRow(max(0, min(self.menu.count() - 1, self.menu.currentRow() + passo)))

    def _mostrar(self, i):
        if i < 0:
            return
        corpo = TOPICOS[i][1].format(critica=tema.prioridade("critica")[0], atencao=tema.prioridade("atencao")[0],
                                     normal=tema.prioridade("normal")[0])
        destaque, texto, suave = tema.cor("destaque"), tema.cor("texto"), tema.cor("suave")
        self.texto.document().setDefaultStyleSheet(
            f"body {{ color:{texto}; font-family:'Segoe UI'; font-size:10.5pt; }}"
            f"h2 {{ color:{destaque}; margin-bottom:6px; }} h3 {{ color:{destaque}; margin:10px 0 2px 0; }}"
            f"li {{ margin-bottom:4px; }} i {{ color:{suave}; }}")
        self.texto.setHtml(f"<body>{corpo}</body>")
