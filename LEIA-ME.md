# Liberação de PIN — SIMNAC/SUFRAMA

App local (PySide6 + Selenium) que extrai as notas de **Destinatario > Confirmar Recebimento da Mercadoria**
do SIMNAC, salva em JSON com data/hora da última atualização e mostra um painel por empresa.

## Como rodar
1. Dê duplo clique em `INICIAR.bat` (instala as dependências na primeira vez).
   Ou: `pip install -r requirements.txt` e depois `python app.py`.
2. Aba **Empresas** → **+ Nova empresa** (Empresa, Inscrição Suframa, Login, Senha).
3. Escolha a empresa no topo → **⟳ Atualizar empresa** (ou **Atualizar todas**).

## Arquivos
| Arquivo | Conteúdo |
|---|---|
| `dados/Inscricoes_Suframa.json` | Cadastro: `Empresa`, `Inscricao Suframa`, `Login`, `Senha` |
| `dados/empresas/<inscrição>/notas.json` | Notas da empresa: `ultima_atualizacao`, e para cada nota `grid` (linha da tabela Registros), `detalhe` (Visualizar Itens), `itens` (tabela de itens) |
| `dados/empresas/<inscrição>/XML/<chave>.xml` | XML das NF-e baixados do consultadanfe.com |
| `dados/empresas/<inscrição>/xml_downloads.json` | Data/hora do download de cada XML |
| `dados/acompanhamento.json` | Ações da equipe por nota (status, responsável, observação, histórico) |
| `config.json` | `navegador` (`edge`/`chrome`), `driver_path` (vazio = baixa automático), `headless`, `timeout_login_seg`, `baixar_xml` (`true`/`false`) |

> A pasta `dados/` tem login, senha e notas das empresas: está no `.gitignore` e **nunca** deve ir para o repositório.
> Num clone novo ela não existe: ao abrir, o app cria `dados/`, `dados/empresas/`, `Inscricoes_Suframa.json` (`[]`)
> e `acompanhamento.json` (`{}`) vazios — é só cadastrar as empresas na aba **Empresas**.

## Regras do painel
- Prioridade segue a legenda do SIMNAC: **< 30 dias** para a vistoria = crítica (vermelho), **< 60 dias** = atenção (amarelo).
  Os dias são recalculados todo dia a partir da *Data Limite de Vistoria*, mesmo sem nova atualização.
- Notas que somem do portal (recebimento confirmado, recusa…) não são apagadas: ficam marcadas como “Saiu do portal” com a data.
- O app **não** confirma recebimento nem recusa NF-e no portal: use **Abrir no SIMNAC** (abre o navegador já logado
  na tela certa) e registre o que foi feito em **Ação da equipe**.

## Tema claro / escuro
- Botão **🌙 Escuro / ☀ Claro** no canto direito da linha das abas (ou **Ctrl+Shift+T**).
- A troca é gradual (a tela antiga some aos poucos), e a escolha fica salva no perfil do usuário do Windows.
- O padrão é o tema claro; o visual não depende do modo claro/escuro do Windows. Cores e estilos ficam em `tema.py`.
- O Excel exportado sempre usa as cores claras.

## XML das NF-e
- Ao atualizar uma empresa, depois de ler o SIMNAC o robô baixa no **consultadanfe.com** (Envio em Lote, 20 chaves
  por vez → botão **XMLs**) o XML das notas que ainda não estão na pasta da empresa e já grava em
  `dados/empresas/<inscrição>/XML/<chave>.xml` (não passa pela pasta Downloads). Notas que já têm XML são puladas.
- No detalhe da nota, o bloco **XML da NF-e** mostra a data/hora do download e os botões **Abrir XML** e **Abrir pasta**.
- Se algum XML não vier, a aba **Log** lista as chaves; a próxima atualização tenta de novo só essas.

## Se der erro
- *Driver/navegador*: na rede da empresa o download automático do driver pode ser bloqueado. Coloque o caminho do
  `msedgedriver.exe` em `config.json` → `driver_path`.
- *Login*: se aparecer captcha ou aviso, resolva na janela do navegador; o robô espera até `timeout_login_seg`.
- Veja a aba **Log** para o passo em que parou.
