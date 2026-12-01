# Liberação de PIN — SIMNAC/SUFRAMA

App local (PySide6 + Selenium) que extrai as notas de **Destinatario > Confirmar Recebimento da Mercadoria**
do SIMNAC, salva em JSON com data/hora da última atualização e mostra um painel por empresa.

## Como rodar
1. Dê duplo clique em `INICIAR.bat` (instala as dependências na primeira vez).
   Ou: `pip install -r requirements.txt` e depois `python app.py`.
2. Aba **Empresas** → **+ Nova empresa** (Empresa, Inscrição Suframa, Login, Senha e **Finalidade** — usada no
   mapa dos incentivos; em branco vale a finalidade padrão da aba **Regras**).
3. Escolha a empresa no topo → **⟳ Atualizar empresa** (ou **Atualizar todas**).

## Ajuda dentro do app
- Botão **❓ Ajuda** (canto direito da linha das abas) ou tecla **F1**: manual rápido com o que cada parte faz
  e como usar. Texto em `ajuda.py`. A caixa “Mostrar esta ajuda ao abrir o app” faz a ajuda abrir sempre.
- **▶ Tutorial deste assunto** (na janela de ajuda): mostra só os tutoriais ligados à página aberta; a página
  **🎓 Tutoriais** lista todos, por tópico e subtópico, como links. F1 / ❓ Ajuda abre já no assunto da aba
  em que o usuário está. O holofote mostra onde clicar;
  em botões que executariam algo, o clique só avança — nada é executado. **Esc** sai a qualquer momento.
  Roteiros em `tutorial.py`.
- Na **primeira abertura** o app sugere o tutorial (Fazer o tutorial / Ver a ajuda / Agora não).

## Arquivos
| Arquivo | Conteúdo |
|---|---|
| `dados/Inscricoes_Suframa.json` | Cadastro: `Empresa`, `Inscricao Suframa`, `Login`, `Senha` |
| `dados/empresas/<inscrição>/notas.json` | Notas da empresa: `ultima_atualizacao`, e para cada nota `grid` (linha da tabela Registros), `detalhe` (Visualizar Itens), `itens` (tabela de itens) |
| `dados/empresas/<inscrição>/XML/<chave>.xml` | XML das NF-e baixados do consultadanfe.com |
| `dados/empresas/<inscrição>/XML/<chave>.json` | Todos os campos importados do XML (`nfe_xml.py`): árvore completa, resumo e itens com impostos |
| `dados/empresas/<inscrição>/xml_downloads.json` | Data/hora do download de cada XML |
| `dados/acompanhamento.json` | Ações da equipe por nota (status, responsável, observação, histórico) e a finalidade ajustada na nota |
| `dados/materiais.json` | Cadastro de materiais (aba **Materiais**): como identificar o item e a finalidade. Se não existir, valem os padrões de `materiais.py` |
| `dados/regras.json` | Regras de conferência do XML, mapa dos incentivos, municípios, NCM com restrição e configuração (aba **Regras**). Se não existir, valem os padrões de `regras.py` |
| `config.json` | `navegador` (`edge`/`chrome`), `driver_path` (vazio = baixa automático), `headless`, `timeout_login_seg`, `baixar_xml` (`true`/`false`), `limite_xml_consulta` (padrão 200), `timeout_xml_lote_seg` (padrão 300) |

> A pasta `dados/` tem login, senha e notas das empresas: está no `.gitignore` e **nunca** deve ir para o repositório.
> Num clone novo ela não existe: ao abrir, o app cria `dados/`, `dados/empresas/`, `Inscricoes_Suframa.json` (`[]`)
> e `acompanhamento.json` (`{}`) vazios — é só cadastrar as empresas na aba **Empresas**.

## Regras do painel
- Prioridade segue a legenda do SIMNAC: **< 30 dias** para a vistoria = crítica (vermelho), **< 60 dias** = atenção (amarelo).
  Os dias são recalculados todo dia a partir da *Data Limite de Vistoria*, mesmo sem nova atualização.
- Notas que somem do portal (recebimento confirmado, recusa…) não são apagadas: ficam marcadas como “Saiu do portal” com a data.
- O app **não** confirma recebimento nem recusa NF-e no portal: use **Abrir no SIMNAC** (abre o navegador já logado
  na tela certa) e registre o que foi feito em **Ação da equipe**.

## Conferência do XML (regras + mapa dos incentivos)
Toda nota com XML é conferida **direto do XML** (`regras.py`). O resultado aparece na coluna **Conferência XML**,
no cartão **Notas erradas**, no filtro **Todas as conferências** e no grupo **Conferência do XML** do detalhe da nota.

- **✖ Nota errada** (erro) → ação sugerida: *solicitar carta de correção*. Regras padrão:
  - **Pedido de compra vazio** — `xPed` do item vazio (e sem `compra/xPed` na nota).
  - **Desoneração do ICMS sem motivo 7** — item com CST 40 ou com `vICMSDeson` > 0 e `motDesICMS` ≠ 7 (SUFRAMA).
  - **Inscrição SUFRAMA** do destinatário vazia no XML ou diferente da inscrição da empresa.
- **⚠ Alerta** (verificar) — regras do **Mapa dos Incentivos Fiscais (ZFM, ALC e AOC)**:
  ICMS isento pelo mapa mas destacado; desoneração motivo 7 sem isenção prevista; IPI ou PIS/COFINS destacados quando
  o mapa prevê benefício; NCM com restrição (nota 7: armas, fumo, bebidas alcoólicas, automóveis, perfumaria…);
  destinatário fora da área incentivada.
- O **mapa** decide o que é isento por **localidade** do destinatário (código IBGE do município: ZFM, ALC ou demais
  municípios de AM/AC/RO/RR = Amazônia Ocidental), **origem** do item (`orig` 1, 2, 6, 7 = estrangeira) e
  **finalidade** da entrada (cadastro da empresa; pode ser trocada nota a nota). A isenção do ICMS só vale em operação
  interestadual (Conv. ICM 65/88 / Conv. ICMS 52/92) — configurável.
- No detalhe: **Registrar como Nota errada** (status *Nota errada — solicitar carta de correção* + problemas na
  observação) e **Texto da carta de correção** (e-mail pronto para o fornecedor).
- **Excel**: colunas de conferência na aba *Notas* e aba **Conferência** (uma linha por problema).
- **Visão geral**: coluna *Notas erradas (XML)* por empresa.

### Aba Regras (editável)
- **Regras de conferência**: criar, editar, duplicar, desativar, excluir e ordenar. Cada regra: nível (nota ou item),
  condições sobre campos do XML ligadas por **E/OU** (E vale antes de OU), resultado (*Nota errada* ou *Alerta*),
  ação sugerida e base legal. Operadores: vazio, preenchido, igual, diferente, na lista, fora da lista, contém,
  começa com, maior/menor, expressão regular. Ex.: “pedido não começa com 45” → Nota errada.
- **Mapa de incentivos**, **Municípios**, **NCM com restrição** e **Configuração** (finalidade padrão, origens
  estrangeiras, UFs da AOC, ICMS só interestadual).
- Nada é gravado até **Salvar alterações**. **Exportar… / Importar…** compartilham as regras (.json);
  **Restaurar padrão…** volta só as regras padrão (mantém as criadas pela equipe) ou tudo.

## Materiais (finalidade de cada item)
Cadastro em `materiais.py` / aba **Materiais**. Cada material identifica o item do XML por **prefixo do NCM**,
**palavras na descrição** e/ou **código do produto** (basta um critério, ou todos) e define a **finalidade da
entrada**, com regra de valor opcional (valor unitário ou total do item). Já vem com:
- **Gás natural** (NCM 2711.11/2711.21 ou “GAS NATURAL”) → **Uso e consumo**;
- **Equipamentos de tecnologia** (NCM 8471, 8473.30, 8443.31/32, 8517.13/14/62, 8528.52, 8504.40, 8523.51 ou
  palavras como NOTEBOOK, MONITOR…) → **Uso e consumo**; **acima de R$ 1.200,00 por unidade → Ativo imobilizado**.

Vale o **primeiro** material da lista que identificar o item (▲ ▼ ordenam). A finalidade de cada item segue a
ordem: escolhida na nota › **material** › empresa › padrão das regras — e é ela que o mapa dos incentivos usa.

No painel: coluna **Material**, filtro **Todos os materiais / Sem material cadastrado / <material>** e, no
detalhe, **Materiais da nota** (cada item com material e finalidade; **Cadastrar material do item selecionado**
abre o cadastro já com NCM, código e descrição e grava na hora). Na aba Materiais, **Itens das notas** lista os
itens dos XML da empresa (só os sem material, se marcado) para cadastrar rápido. Excel: aba **Materiais** (um
item por linha). Regras: campos **Material** e **Finalidade do item**; regra padrão *Material não cadastrado*
(alerta, desativada — ative na aba Regras se quiser).

## Tutorial guiado (tópicos e subtópicos)
`tutorial.py` — `ESTRUTURA` define 7 tópicos (Primeiros passos, Painel, Conferência do XML, Materiais, Regras e
mapa, Relatórios, Ajuda) com subtópicos; `roteiro()` monta os passos de cada um. Cada tópico abre com uma tela
que diz o que vem nele; o balão mostra *Tópico › Subtópico*, “Passo n de N” e uma barra de progresso; no fim de
um tópico há o botão para o próximo. Na **Ajuda**, o botão **▶ Tutorial deste assunto** mostra só os tutoriais
da página aberta (`ajuda.TUTORIAIS_POR_PAGINA`, 1 a 4 itens) e “Ver todos os tutoriais…”; a página
**🎓 Tutoriais** tem todos como links (resumo, completo, cada tópico e subtópico).

## Tema claro / escuro
- Botão **🌙 Escuro / ☀ Claro** no canto direito da linha das abas (ou **Ctrl+Shift+T**).
- A troca é gradual (a tela antiga some aos poucos), e a escolha fica salva no perfil do usuário do Windows.
- O padrão é o tema claro; o visual não depende do modo claro/escuro do Windows. Cores e estilos ficam em `tema.py`.
- O Excel exportado sempre usa as cores claras.

## XML das NF-e
### Consulta (consultadanfe.com → Envio em Lote)
- **Em lote:** botão **⬇ XML pendentes (N)**, ao lado dos filtros, consulta as notas da empresa que ainda
  não têm XML, **20 chaves por envio**, das mais urgentes (menos dias para a vistoria) para as menos urgentes.
  A atualização da empresa também baixa os pendentes ao final.
- **Limite de 200 chaves por consulta** (10 lotes; `config.json` → `limite_xml_consulta`). Se houver mais, as demais
  ficam pendentes para a próxima consulta. A barra mostra “Lote x de y” e o Log, o tempo de cada lote
  (≈ 15–20 s por lote → ≈ 3 min para 200 chaves).
- Lote com erro (site travado, popup que não abriu, navegador fechado) é tentado de novo com um navegador novo.
- **Por nota:** no detalhe da nota, **Consultar XML** (ou **Consultar de novo**, para substituir o XML salvo)
  envia só a chave daquela nota.
- O XML é gravado em `dados/empresas/<inscrição>/XML/<chave>.xml` (não passa pela pasta Downloads).
- Se algum XML não vier, a aba **Log** lista as chaves e o contador de pendentes continua mostrando quantas faltam.

### Campos importados
- Ao salvar, `nfe_xml.py` lê **todos os campos** do XML (sem depender da ordem das tags, que o site embaralha) e grava
  em `XML/<chave>.json`. XMLs já existentes são importados na primeira vez que a nota é aberta, e reimportados
  se o XML for baixado de novo.
- Os rótulos estão em português e os códigos são traduzidos (ex.: `motDesICMS` 7 → “7 — SUFRAMA”, `modFrete`, `CRT`, `tPag`).

### Onde aparecem
- **Painel da nota → XML da NF-e:** emitente, destinatário, NF/série, natureza, CFOP/NCM, valor, ICMS/desonerado,
  frete e protocolo.
- **Ver NF-e completa** (ou duplo clique na nota):
  - *Resumo*: identificação, protocolo, emitente, destinatário, totais, IBS/CBS, transporte, cobrança/pagamento e
    informações adicionais.
  - *Itens*: produto, NCM, CEST, CFOP, quantidades e valores, ICMS (CST, BC, alíquota, valor, desonerado e motivo), ICMS ST,
    IPI, PIS, COFINS e IBS/CBS.
  - *Todos os campos*: a árvore completa da NF-e e do protocolo, na ordem do leiaute, com busca por nome, tag ou valor.
- **Exportar Excel:** aba **Itens XML**, com uma linha por item de cada nota que tem XML.

## Se der erro
- *Driver/navegador*: na rede da empresa o download automático do driver pode ser bloqueado. Coloque o caminho do
  `msedgedriver.exe` em `config.json` → `driver_path`.
- *Login*: se aparecer captcha ou aviso, resolva na janela do navegador; o robô espera até `timeout_login_seg`.
- Veja a aba **Log** para o passo em que parou.
