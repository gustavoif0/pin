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
| `dados/empresas/<inscrição>.json` | Notas da empresa: `ultima_atualizacao`, e para cada nota `grid` (linha da tabela Registros), `detalhe` (Visualizar Itens), `itens` (tabela de itens) |
| `dados/acompanhamento.json` | Ações da equipe por nota (status, responsável, observação, histórico) |
| `config.json` | `navegador` (`edge`/`chrome`), `driver_path` (vazio = baixa automático), `headless`, `timeout_login_seg` |

## Regras do painel
- Prioridade segue a legenda do SIMNAC: **< 30 dias** para a vistoria = crítica (vermelho), **< 60 dias** = atenção (amarelo).
  Os dias são recalculados todo dia a partir da *Data Limite de Vistoria*, mesmo sem nova atualização.
- Notas que somem do portal (recebimento confirmado, recusa…) não são apagadas: ficam marcadas como “Saiu do portal” com a data.
- O app **não** confirma recebimento nem recusa NF-e no portal: use **Abrir no SIMNAC** (abre o navegador já logado
  na tela certa) e registre o que foi feito em **Ação da equipe**.

## Se der erro
- *Driver/navegador*: na rede da empresa o download automático do driver pode ser bloqueado. Coloque o caminho do
  `msedgedriver.exe` em `config.json` → `driver_path`.
- *Login*: se aparecer captcha ou aviso, resolva na janela do navegador; o robô espera até `timeout_login_seg`.
- Veja a aba **Log** para o passo em que parou.
