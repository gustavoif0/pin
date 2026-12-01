"""
storage.py — leitura/escrita dos arquivos JSON do app Liberação de PIN.

Estrutura de pastas (ao lado do app):
    dados/
        Inscricoes_Suframa.json          -> cadastro das empresas (Empresa, Inscricao Suframa, Login, Senha)
        acompanhamento.json              -> status interno de cada nota (ações da equipe)
        empresas/<inscricao>/            -> uma pasta por empresa
            notas.json                   -> notas extraídas do SIMNAC + data/hora da última atualização
            XML/<chave>.xml              -> XML das NF-e baixados
            xml_downloads.json           -> data/hora do download de cada XML
            XML/<chave>.json             -> todos os campos importados do XML (nfe_xml.py)
        regras.json                      -> regras de conferência e mapa dos incentivos (regras.py)
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path


def pasta_base() -> Path:
    """Pasta do app (funciona também empacotado com PyInstaller)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


DADOS = pasta_base() / "dados"
EMPRESAS_DIR = DADOS / "empresas"
ARQ_INSCRICOES = DADOS / "Inscricoes_Suframa.json"
ARQ_ACOMPANHAMENTO = DADOS / "acompanhamento.json"

CAMPOS_EMPRESA = ["Empresa", "Inscricao Suframa", "Login", "Senha"]
CAMPOS_OPCIONAIS = ["Finalidade"]       # finalidade da entrada no mapa dos incentivos (vazio = padrão das regras)

STATUS_NOTA_ERRADA = "Nota errada — solicitar carta de correção"
STATUS_INTERNOS = [
    "Pendente",
    "Em análise",
    STATUS_NOTA_ERRADA,
    "Carta de correção solicitada",
    "Carta de correção recebida",
    "Aguardando transporte",
    "Dados de transporte informados",
    "Recebimento confirmado",
    "Recusar NF-e",
    "NF-e recusada",
    "Concluído",
]


# ----------------------------------------------------------------- utilidades
def _garantir_pastas() -> None:
    EMPRESAS_DIR.mkdir(parents=True, exist_ok=True)


def garantir_estrutura() -> None:
    """
    Cria dados/, dados/empresas/ e os JSON básicos se não existirem.
    A pasta dados/ não vai para o repositório (dados sensíveis), então num clone novo
    ela não existe — o app monta a estrutura vazia na primeira execução.
    """
    _garantir_pastas()
    for arq, vazio in ((ARQ_INSCRICOES, []), (ARQ_ACOMPANHAMENTO, {})):
        if not arq.exists():
            _gravar_json(arq, vazio)


def _ler_json(caminho: Path, padrao):
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return padrao
    except json.JSONDecodeError:
        # arquivo corrompido: guarda uma cópia e segue com o padrão
        caminho.replace(caminho.with_suffix(".corrompido.json"))
        return padrao


def _gravar_json(caminho: Path, dados) -> None:
    """Gravação atômica (evita arquivo pela metade se o app fechar no meio)."""
    _garantir_pastas()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=caminho.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(tmp, caminho)


def agora_iso() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def formatar_data_hora(iso: str | None) -> str:
    if not iso:
        return "nunca atualizado"
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


def so_digitos(txt: str | None) -> str:
    return re.sub(r"\D", "", txt or "")


def br_para_float(txt: str | None) -> float:
    """'42.200,00' -> 42200.0"""
    t = (txt or "").replace("\xa0", " ").strip().replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return 0.0


def float_para_br(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def br_para_data(txt: str | None) -> date | None:
    try:
        return datetime.strptime((txt or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


# ------------------------------------------------------------------ empresas
def carregar_empresas() -> list[dict]:
    dados = _ler_json(ARQ_INSCRICOES, [])
    if isinstance(dados, dict):  # aceita {"empresas": [...]}
        dados = dados.get("empresas", [])
    empresas = []
    for e in dados:
        empresas.append({c: str(e.get(c, "")).strip() for c in CAMPOS_EMPRESA + CAMPOS_OPCIONAIS})
    return empresas


def salvar_empresas(empresas: list[dict]) -> None:
    _gravar_json(ARQ_INSCRICOES, [{c: e.get(c, "") for c in CAMPOS_EMPRESA + CAMPOS_OPCIONAIS} for e in empresas])


def chave_empresa(empresa: dict) -> str:
    return so_digitos(empresa.get("Inscricao Suframa")) or re.sub(r"\W+", "_", empresa.get("Empresa", "sem_nome"))


def pasta_empresa(empresa: dict) -> Path:
    """Pasta da empresa: dados/empresas/<inscrição>/ (criada na hora, migrando o formato antigo)."""
    pasta = EMPRESAS_DIR / chave_empresa(empresa)
    pasta.mkdir(parents=True, exist_ok=True)
    legado = EMPRESAS_DIR / f"{chave_empresa(empresa)}.json"   # formato antigo: um .json solto por empresa
    novo = pasta / "notas.json"
    if legado.is_file() and not novo.exists():
        legado.replace(novo)
    return pasta


def arquivo_dados_empresa(empresa: dict) -> Path:
    return pasta_empresa(empresa) / "notas.json"


def pasta_xml(empresa: dict) -> Path:
    p = pasta_empresa(empresa) / "XML"
    p.mkdir(exist_ok=True)
    return p


def carregar_dados_empresa(empresa: dict) -> dict:
    return _ler_json(arquivo_dados_empresa(empresa), {})


def id_nota(nota: dict) -> str:
    """Identificador estável da nota: chave de acesso; se faltar, PIN; se faltar, CNPJ+NF."""
    det = nota.get("detalhe", {})
    grid = nota.get("grid", {})
    chave = so_digitos(det.get("Nº Chave de Acesso"))
    if chave:
        return chave
    pin = so_digitos(grid.get("PIN"))
    if pin:
        return f"PIN{pin}"
    return f"{so_digitos(grid.get('CNPJ do remetente'))}-{grid.get('Nº Nota Fiscal', '')}"


def salvar_extracao(empresa: dict, info_portal: dict, notas_novas: list[dict]) -> dict:
    """
    Junta a extração nova com o histórico já salvo.
    Notas que sumiram do portal (ex.: recebimento confirmado/recusa) ficam guardadas
    com 'presente_no_portal' = False e a data em que saíram.
    """
    anterior = carregar_dados_empresa(empresa)
    historico = {id_nota(n): n for n in anterior.get("notas", [])}
    agora = agora_iso()

    ids_novos = set()
    resultado = []
    for n in notas_novas:
        nid = id_nota(n)
        ids_novos.add(nid)
        antiga = historico.get(nid, {})
        n["id"] = nid
        n["presente_no_portal"] = True
        n["primeira_vez_vista"] = antiga.get("primeira_vez_vista", agora)
        n["atualizado_em"] = agora
        n.pop("saiu_do_portal_em", None)
        resultado.append(n)

    for nid, n in historico.items():
        if nid in ids_novos:
            continue
        if n.get("presente_no_portal", True):
            n["presente_no_portal"] = False
            n["saiu_do_portal_em"] = agora
        resultado.append(n)

    dados = {
        "Empresa": empresa.get("Empresa"),
        "Inscricao Suframa": empresa.get("Inscricao Suframa"),
        "razao_social_portal": info_portal.get("razao_social", ""),
        "cnpj_portal": info_portal.get("cnpj", ""),
        "ultima_atualizacao": agora,
        "total_no_portal": len(notas_novas),
        "notas": resultado,
    }
    _gravar_json(arquivo_dados_empresa(empresa), dados)
    return dados


def renomear_dados_empresa(antiga: dict, nova: dict) -> None:
    """Se a inscrição mudar na edição, leva a pasta da empresa junto."""
    a = pasta_empresa(antiga)
    b = EMPRESAS_DIR / chave_empresa(nova)
    if a != b and not (b.exists() and any(b.iterdir())):
        if b.exists():
            b.rmdir()
        a.replace(b)


# ---------------------------------------------------------------------- XML
def _arq_registro_xml(empresa: dict) -> Path:
    return pasta_empresa(empresa) / "xml_downloads.json"


def carregar_registro_xml(empresa: dict) -> dict:
    return _ler_json(_arq_registro_xml(empresa), {})


def registrar_xml(empresa: dict, chave: str, arquivo: Path) -> None:
    reg = carregar_registro_xml(empresa)
    reg[chave] = {"arquivo": arquivo.name, "baixado_em": agora_iso()}
    _gravar_json(_arq_registro_xml(empresa), reg)


def xml_da_nota(empresa: dict, chave: str, registro: dict | None = None) -> tuple[Path | None, str | None]:
    """(caminho do XML, data/hora ISO do download) — ou (None, None) se ainda não foi baixado."""
    chave = so_digitos(chave)
    if len(chave) != 44:
        return None, None
    registro = carregar_registro_xml(empresa) if registro is None else registro
    pasta = pasta_xml(empresa)
    r = registro.get(chave)
    if r and (pasta / r["arquivo"]).is_file():
        return pasta / r["arquivo"], r.get("baixado_em")
    # XML colocado na pasta à mão (ou registro perdido): usa a data do arquivo
    for f in pasta.glob(f"*{chave}*.xml"):
        return f, datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%dT%H:%M:%S")
    return None, None


def chaves_sem_xml(empresa: dict, dados: dict | None = None) -> list[str]:
    """Chaves (44 dígitos) das notas ainda no portal cujo XML não está na pasta da empresa,
    das mais urgentes (menos dias para a vistoria) para as menos urgentes."""
    dados = carregar_dados_empresa(empresa) if dados is None else dados
    registro = carregar_registro_xml(empresa)
    faltando = {}
    for n in dados.get("notas", []):
        if not n.get("presente_no_portal", True):
            continue
        ch = so_digitos(n.get("detalhe", {}).get("Nº Chave de Acesso"))
        if len(ch) == 44 and ch not in faltando and xml_da_nota(empresa, ch, registro)[0] is None:
            dias = dias_restantes(n)
            faltando[ch] = 10 ** 6 if dias is None else dias
    return sorted(faltando, key=faltando.get)


# ------------------------------------------------------- campos do XML
def _arq_dados_xml(empresa: dict, chave: str) -> Path:
    return pasta_xml(empresa) / f"{chave}.json"


def importar_xml(empresa: dict, chave: str, caminho: Path | None = None) -> dict | None:
    """Lê o XML da nota e grava todos os campos em XML/<chave>.json (ao lado do XML)."""
    import nfe_xml
    chave = so_digitos(chave)
    if caminho is None:
        caminho, _ = xml_da_nota(empresa, chave)
    if not caminho:
        return None
    dados = nfe_xml.ler(Path(caminho))
    dados["arquivo_xml"] = Path(caminho).name
    dados["importado_em"] = agora_iso()
    _gravar_json(_arq_dados_xml(empresa, chave), dados)
    return dados


def dados_xml(empresa: dict, chave: str) -> dict | None:
    """Campos importados do XML da nota. Importa na hora se ainda não importou, se o XML
    foi baixado de novo ou se o leitor mudou. None = XML ainda não baixado."""
    import nfe_xml
    chave = so_digitos(chave)
    caminho, _ = xml_da_nota(empresa, chave)
    if not caminho:
        return None
    arq = _arq_dados_xml(empresa, chave)
    if arq.is_file() and arq.stat().st_mtime >= caminho.stat().st_mtime:
        d = _ler_json(arq, {})
        if d.get("versao_leitor") == nfe_xml.VERSAO_LEITOR:
            return d
    try:
        return importar_xml(empresa, chave, caminho)
    except Exception as e:                      # XML corrompido/incompleto: mostra o motivo no painel
        return {"erro": f"XML não pôde ser lido: {e}"}


def importar_xmls_da_empresa(empresa: dict, dados: dict | None = None) -> tuple[int, list[str]]:
    """Importa (ou confere) os campos de todos os XML já baixados. Retorna (importados, erros)."""
    dados = carregar_dados_empresa(empresa) if dados is None else dados
    ok, erros = 0, []
    for n in dados.get("notas", []):
        ch = so_digitos(n.get("detalhe", {}).get("Nº Chave de Acesso"))
        if len(ch) != 44:
            continue
        d = dados_xml(empresa, ch)
        if d is None:
            continue
        if d.get("erro"):
            erros.append(f"{ch}: {d['erro']}")
        else:
            ok += 1
    return ok, erros


# ------------------------------------------------------------- acompanhamento
def carregar_acompanhamento() -> dict:
    return _ler_json(ARQ_ACOMPANHAMENTO, {})


def salvar_acompanhamento_nota(nid: str, status: str, responsavel: str, observacao: str) -> dict:
    todos = carregar_acompanhamento()
    reg = todos.get(nid, {"historico": []})
    mudou = (reg.get("status"), reg.get("responsavel"), reg.get("observacao")) != (status, responsavel, observacao)
    reg.update({"status": status, "responsavel": responsavel, "observacao": observacao})
    if mudou:
        reg["atualizado_em"] = agora_iso()
        reg.setdefault("historico", []).append(
            {"em": reg["atualizado_em"], "status": status, "responsavel": responsavel, "observacao": observacao}
        )
    todos[nid] = reg
    _gravar_json(ARQ_ACOMPANHAMENTO, todos)
    return reg


def salvar_finalidade_nota(nid: str, finalidade: str) -> None:
    """Finalidade da entrada só desta nota (vazio = volta a usar a da empresa)."""
    todos = carregar_acompanhamento()
    reg = todos.get(nid, {"historico": []})
    if finalidade:
        reg["finalidade"] = finalidade
    else:
        reg.pop("finalidade", None)
    todos[nid] = reg
    _gravar_json(ARQ_ACOMPANHAMENTO, todos)


# ------------------------------------------------------------------ regras
def dias_restantes(nota: dict, hoje: date | None = None) -> int | None:
    """Recalcula a partir da Data Limite (o número do portal envelhece entre atualizações)."""
    hoje = hoje or date.today()
    limite = br_para_data(nota.get("grid", {}).get("Data Limite da Vistoria")) or br_para_data(
        nota.get("detalhe", {}).get("Data Limite de Vistoria")
    )
    if limite:
        return (limite - hoje).days
    try:
        return int(str(nota.get("grid", {}).get("Qtd de dias Restantes", "")).strip())
    except ValueError:
        return None


def prioridade(nota: dict) -> str:
    """Mesma legenda do SIMNAC: < 30 dias = crítica (vermelho), < 60 dias = atenção (amarelo)."""
    if not nota.get("presente_no_portal", True):
        return "fora"
    d = dias_restantes(nota)
    if d is None:
        return "normal"
    if d < 0:
        return "vencida"
    if d < 30:
        return "critica"
    if d < 60:
        return "atencao"
    return "normal"


def transporte_pendente(nota: dict) -> bool:
    return "informe" in (nota.get("grid", {}).get("Dados de Transporte", "") or "").lower()
