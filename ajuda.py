"""
ajuda.py — manual rápido do app (botão "❓ Ajuda", tecla F1 e boas-vindas na primeira abertura).

Texto curto, só para situar o usuário: o que cada parte faz e como usar.

Tutoriais: o botão "▶ Tutorial deste assunto" mostra só os tutoriais ligados à página aberta
(TUTORIAIS_POR_PAGINA), para não afogar o usuário em opções. A lista completa fica na página
"🎓 Tutoriais", com um link para cada tópico e subtópico.
"""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QListWidget, QMenu, QPushButton, QSplitter, QTextBrowser, QVBoxLayout,
)

import tema
import tutorial

_CONFIG = ("Bemol", "LiberacaoPIN")


PAGINA_TUTORIAIS = "🎓 Tutoriais"

# Tutoriais oferecidos em cada página da ajuda (só os relacionados ao assunto). Ids como em app.iniciar_tutorial.
TUTORIAIS_POR_PAGINA = {
    "👋 Boas-vindas": ["resumo", "topico:inicio"],
    PAGINA_TUTORIAIS: ["resumo", "completo"],
    "🏢 Empresas": ["sub:inicio:1"],
    "⟳ Atualizar notas": ["sub:inicio:0"],
    "📋 Painel da empresa": ["sub:painel:0", "sub:painel:1"],
    "📝 Detalhe e ação da equipe": ["sub:painel:2"],
    "📄 XML da nota": ["sub:painel:1", "sub:painel:2"],
    "✅ Conferência e regras": ["sub:conferencia:0", "sub:conferencia:1", "sub:regras:0", "sub:regras:1"],
    "📦 Materiais": ["sub:materiais:0", "sub:materiais:1", "sub:materiais:2"],
    "🗂 Visão geral": ["sub:relatorios:0"],
    "📊 Exportar Excel": ["sub:relatorios:0"],
    "🧾 Log": ["sub:relatorios:1"],
    "🎨 Tema e atalhos": ["sub:ajuda:0"],
    "❔ Dúvidas comuns": ["resumo"],
}


def rotulo_tutorial(tid: str) -> str:
    """Texto do item de menu/link de um tutorial."""
    partes = tid.split(":")
    if partes[0] == "resumo":
        return "⚡ Resumo rápido (2 min)"
    if partes[0] == "completo":
        return "▶ Tutorial completo (todos os tópicos)"
    for n, (t, icone, titulo, _, subs) in enumerate(tutorial.ESTRUTURA, 1):
        if len(partes) > 1 and t == partes[1]:
            if partes[0] == "topico":
                return f"▶ {icone} {titulo} — tópico inteiro"
            k = int(partes[2]) if len(partes) > 2 else 0
            return f"{n}.{k + 1} {subs[k]}" if 0 <= k < len(subs) else titulo
    return tid


def tutoriais_da_pagina(titulo_pagina: str) -> list[str]:
    return TUTORIAIS_POR_PAGINA.get(titulo_pagina, ["resumo"])


def indice_pagina(titulo: str) -> int:
    """Posição da página da ajuda pelo título (0 = boas-vindas, se não achar)."""
    return next((i for i, (t, _) in enumerate(TOPICOS) if t == titulo), 0)


def _pagina_tutoriais() -> str:
    """Página da ajuda com o índice dos tutoriais: cada tópico e subtópico é um link que inicia o tutorial."""
    linhas = []
    for n, (tid, icone, titulo, descricao, subs) in enumerate(tutorial.ESTRUTURA, 1):
        itens = "".join(f"<li><a href='tut:sub:{tid}:{k}'>{n}.{k + 1} {sub}</a></li>" for k, sub in enumerate(subs))
        linhas.append(f"<h3>{n}. {icone} {titulo}</h3><p>{descricao} "
                      f"<a href='tut:topico:{tid}'>▶ Fazer o tópico inteiro</a></p><ul>{itens}</ul>")
    return ("<h2>Tutoriais guiados</h2>"
            "<p>O app escurece a tela e destaca, passo a passo, onde clicar. Nada é executado de verdade "
            "(só a troca de abas e a escolha de nota). <b>Esc</b> sai a qualquer momento.</p>"
            "<p><b>Clique num tópico ou subtópico abaixo</b> para começar. Para ver tudo de uma vez: "
            "<a href='tut:resumo'>⚡ resumo rápido</a> ou <a href='tut:completo'>▶ tutorial completo</a>.</p>"
            "<p>Nas outras páginas da ajuda, o botão <b>▶ Tutorial deste assunto</b> mostra só os tutoriais daquele "
            "assunto. No balão você sempre vê onde está (<i>Tópico › Subtópico</i> e o passo); no fim de um tópico, "
            "ele oferece o próximo.</p>" + "".join(linhas))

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
<p>Prefere ver na prática? Use <b>▶ Tutorial deste assunto</b>, aqui embaixo. Em cada página da ajuda esse botão
mostra só os tutoriais daquele assunto; todos os tutoriais, por tópico e subtópico, ficam em <i>🎓 Tutoriais</i>.</p>
<p>Use os tópicos ao lado para conhecer cada parte. Esta ajuda abre a qualquer momento pelo botão
<b>❓ Ajuda</b> ou pela tecla <b>F1</b> — já no assunto da aba em que você está.</p>
"""),
    (PAGINA_TUTORIAIS, "__TUTORIAIS__"),
    ("🏢 Empresas", """
<h2>Empresas</h2>
<p>Na aba <i>Empresas</i> fica o cadastro das empresas acompanhadas.</p>
<ul>
<li><b>+ Nova empresa</b>: informe nome, Inscrição Suframa, login e senha de acesso.</li>
<li><b>Finalidade</b>: para que a empresa compra (comercialização, industrialização, uso e consumo ou ativo).
Vale para os itens <b>sem material cadastrado</b> (aba <i>Materiais</i>). Ex.: comércio = Comercialização;
geração de energia = Uso e consumo. Em branco, vale a finalidade padrão da aba <i>Regras</i>.</li>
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
<li><b>Prioridade</b>, <b>status</b>, <b>conferência</b> e <b>material</b>: mostram só o que interessa
(ex.: só as notas de gás natural, ou só as que têm item sem material).</li>
<li><b>Mostrar notas que saíram do portal</b>: inclui as notas já resolvidas.</li>
</ul>
<h3>Colunas Conferência XML e Material</h3>
<p><b>Conferência XML</b> mostra se a nota está certa (✔), com alerta (⚠) ou errada (✖). <b>Material</b> mostra o
material dos itens e a finalidade (ex.: <i>Gás natural · Uso e consumo</i>); “Não cadastrado” indica item sem
material.</p>
<p>Clique no título de uma coluna para ordenar. Clique numa nota para abrir os detalhes à direita.</p>
"""),
    ("📝 Detalhe e ação da equipe", """
<h2>Detalhe da nota e ação da equipe</h2>
<p>Ao clicar numa nota, o painel da direita mostra a prioridade, a ação da equipe, os <b>materiais da nota</b>
(cada item com o material e a finalidade), a conferência do XML e os dados da nota.</p>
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
    ("✅ Conferência e regras", """
<h2>Conferência do XML e regras</h2>
<p>Quando a nota tem XML, o app <b>confere os campos direto do XML</b> e mostra o resultado na coluna
<b>Conferência XML</b>, no cartão <b>Notas erradas</b> e no detalhe da nota:</p>
<ul>
<li><b>✖ Nota errada</b> (vermelho): algo impede a liberação. Ex.: <b>pedido de compra vazio</b> ou
<b>desoneração do ICMS sem motivo 7 (SUFRAMA)</b>. A ação sugerida é <b>solicitar carta de correção</b>.</li>
<li><b>⚠ Alerta</b> (laranja): vale verificar. Ex.: pelo mapa a operação é isenta, mas o fornecedor destacou o imposto.</li>
<li><b>✔ OK</b>: nenhuma regra apontou problema.</li>
</ul>
<h3>No detalhe da nota</h3>
<ul>
<li><b>Finalidade da entrada</b>: “Automática” usa o <b>material</b> de cada item e, sem material, a finalidade da
empresa. Escolher outra finalidade vale para todos os itens só desta nota.</li>
<li><b>Registrar como Nota errada</b>: grava o status <i>Nota errada — solicitar carta de correção</i> com os problemas
na observação.</li>
<li><b>Texto da carta de correção</b>: monta o e-mail para o fornecedor, pronto para copiar.</li>
</ul>
<h3>Aba Regras</h3>
<ul>
<li><b>Regras de conferência</b>: crie (<b>+ Nova regra</b>), edite, duplique, desative ou exclua. Cada regra tem
condições sobre campos do XML (da nota ou de cada item), ligadas por <b>E</b> / <b>OU</b>, e o resultado
(<i>Nota errada</i> ou <i>Alerta</i>) com a ação sugerida.</li>
<li><b>Mapa de incentivos</b>: o que é isento (ICMS, IPI, PIS/COFINS, II) por localidade (ZFM, ALC, Amazônia Ocidental),
origem (nacional/estrangeira) e finalidade — conforme o mapa da SUFRAMA.</li>
<li><b>Municípios</b> e <b>NCM com restrição</b>: onde fica cada área e os produtos sem incentivo (armas, fumo,
bebidas alcoólicas, automóveis, perfumaria…).</li>
<li>Nada vale até clicar em <b>Salvar alterações</b>. <b>Exportar…</b> / <b>Importar…</b> compartilham as regras com a
equipe; <b>Restaurar padrão…</b> volta ao original.</li>
</ul>
"""),
    ("📦 Materiais", """
<h2>Materiais</h2>
<p>O cadastro de materiais define a <b>finalidade da entrada de cada item</b> da nota — e, com ela, o que o mapa dos
incentivos considera isento na conferência do XML.</p>
<h3>Exemplos (já cadastrados)</h3>
<ul>
<li><b>Gás natural</b> → <b>Uso e consumo</b>.</li>
<li><b>Equipamentos de tecnologia</b> → <b>Uso e consumo</b> até R$ 1.200,00 por unidade;
<b>acima de R$ 1.200,00 → Ativo imobilizado</b>.</li>
</ul>
<h3>Aba Materiais</h3>
<ul>
<li><b>+ Novo material</b>: nome, <b>como identificar o item</b> (prefixos do NCM, palavras na descrição e/ou código
do produto) e a <b>finalidade</b>. “Outra finalidade acima de um valor” cria a regra de valor (unitário ou total do
item). A prévia mostra quantos itens das notas o material pega.</li>
<li><b>Ordem</b>: vale o <b>primeiro</b> material da lista que identificar o item (▲ ▼). Deixe os mais específicos em cima.</li>
<li><b>Itens das notas</b>: os itens dos XML da empresa escolhida; marque <b>Só itens sem material</b> e use
<b>Cadastrar material com o item selecionado</b>.</li>
<li>Nada vale até <b>Salvar alterações</b>. <b>Exportar… / Importar…</b> compartilham o cadastro com a equipe.</li>
</ul>
<h3>No painel</h3>
<ul>
<li>Coluna <b>Material</b> e filtro <b>Todos os materiais</b> na lista de notas.</li>
<li>No detalhe, <b>Materiais da nota</b>: cada item com material e finalidade (em negrito quando vem do material).
<b>Cadastrar material do item selecionado</b> (ou duplo clique no item) cadastra e já aplica.</li>
</ul>
<p>Ordem da finalidade de um item: escolhida na nota › <b>material</b> › empresa › padrão das regras.</p>
"""),
    ("🗂 Visão geral", """
<h2>Visão geral</h2>
<p>A aba <i>Visão geral</i> mostra <b>todas as empresas lado a lado</b>: notas aguardando, críticas, em atenção,
transporte pendente, valor total e data da última atualização.</p>
<p>Dê <b>duplo clique</b> numa empresa para abrir o painel dela.</p>
"""),
    ("📊 Exportar Excel", """
<h2>Exportar Excel</h2>
<p>O botão <b>Exportar Excel</b>, no topo, gera uma planilha da empresa escolhida com cinco abas:</p>
<ul>
<li><b>Notas</b>: uma linha por nota, com prioridade, dados da nota, a ação da equipe e o resultado da conferência.</li>
<li><b>Conferência</b>: uma linha por problema encontrado no XML (regra, itens, detalhe e ação sugerida).</li>
<li><b>Materiais</b>: um item por linha, com material, finalidade e de onde ela veio.</li>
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
<li><b>F1</b>: abre esta ajuda (e, por ela, os tutoriais guiados por tópico e subtópico).</li>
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
<p><b>A conferência aponta algo que não é erro para nós.</b> Na aba <i>Regras</i>, edite a regra (ou desmarque
<b>Ativa</b>) e clique em <b>Salvar alterações</b>. Se for a finalidade, cadastre o material do item (aba
<i>Materiais</i>), ajuste a empresa ou escolha a finalidade na nota.</p>
<p><b>Um item ficou com a finalidade errada.</b> Veja em <i>Materiais da nota</i> qual material pegou o item. Se
for outro material, mude a ordem na aba <i>Materiais</i> (vale o primeiro da lista).</p>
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
        self.texto.anchorClicked.connect(self._link)
        split.addWidget(self.menu); split.addWidget(self.texto)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 1)

        rodape = QHBoxLayout()
        self.chk = QCheckBox("Mostrar esta ajuda ao abrir o app")
        self.chk.setChecked(deve_mostrar_ao_abrir())
        self.chk.toggled.connect(_salvar_mostrar_ao_abrir)
        self.pediu_tutorial = False
        self.tutorial_id = "resumo"
        self.bt_tut = QPushButton("▶ Tutorial deste assunto ▾")
        self.bt_tut.setToolTip("Tutoriais guiados sobre o assunto desta página.\nTodos os tutoriais: página 🎓 Tutoriais.")
        self.menu_tut = QMenu(self.bt_tut)
        self.bt_tut.setMenu(self.menu_tut)
        bt_tut = self.bt_tut
        bt_ant = QPushButton("◀ Anterior"); bt_ant.clicked.connect(lambda: self._ir(-1))
        bt_prox = QPushButton("Próximo ▶"); bt_prox.clicked.connect(lambda: self._ir(1))
        bt_ok = QPushButton("Fechar"); bt_ok.setObjectName("primario"); bt_ok.clicked.connect(self.accept)
        rodape.addWidget(self.chk); rodape.addStretch(); rodape.addWidget(bt_tut); rodape.addSpacing(12)
        for b in (bt_ant, bt_prox, bt_ok):
            rodape.addWidget(b)
        lay.addLayout(rodape)

        self.menu.currentRowChanged.connect(self._mostrar)
        self.menu.setCurrentRow(topico)

    def _montar_menu_tutoriais(self, titulo_pagina: str):
        """Só os tutoriais ligados à página aberta + atalho para a lista completa."""
        m = self.menu_tut
        m.clear()
        m.addSection("Tutoriais sobre este assunto")
        for tid in tutoriais_da_pagina(titulo_pagina):
            acao = m.addAction(rotulo_tutorial(tid))
            acao.triggered.connect(lambda _=False, t=tid: self._tutorial(t))
        if titulo_pagina != PAGINA_TUTORIAIS:
            m.addSeparator()
            todos = m.addAction("📚 Ver todos os tutoriais…")
            todos.triggered.connect(lambda: self.menu.setCurrentRow(indice_pagina(PAGINA_TUTORIAIS)))

    def _link(self, url):
        alvo = url.toString()
        if alvo.startswith("tut:"):
            self._tutorial(alvo[4:])

    def _tutorial(self, tutorial_id="resumo"):
        self.pediu_tutorial = True
        self.tutorial_id = tutorial_id
        self.accept()

    def _ir(self, passo):
        self.menu.setCurrentRow(max(0, min(self.menu.count() - 1, self.menu.currentRow() + passo)))

    def _mostrar(self, i):
        if i < 0:
            return
        if TOPICOS[i][1] == "__TUTORIAIS__":
            corpo = _pagina_tutoriais()
        else:
            corpo = TOPICOS[i][1].format(critica=tema.prioridade("critica")[0], atencao=tema.prioridade("atencao")[0],
                                         normal=tema.prioridade("normal")[0])
        destaque, texto, suave = tema.cor("destaque"), tema.cor("texto"), tema.cor("suave")
        self.texto.document().setDefaultStyleSheet(
            f"body {{ color:{texto}; font-family:'Segoe UI'; font-size:10.5pt; }}"
            f"h2 {{ color:{destaque}; margin-bottom:6px; }} h3 {{ color:{destaque}; margin:10px 0 2px 0; }}"
            f"li {{ margin-bottom:4px; }} i {{ color:{suave}; }} a {{ color:{destaque}; font-weight:600; }}")
        self.texto.setHtml(f"<body>{corpo}</body>")
        self._montar_menu_tutoriais(TOPICOS[i][0])
