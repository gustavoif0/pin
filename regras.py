"""
regras.py — conferência das NF-e direto do XML: regras editáveis + Mapa dos Incentivos Fiscais (ZFM, ALC e AOC).

Sem dependência de Qt (a tela fica em tela_regras.py).

Tudo o que a conferência usa fica em dados/regras.json e é editável na aba "Regras":
  • regras         -> condições sobre campos do XML (nota ou item) que, quando verdadeiras, apontam
                      "Nota errada" (erro) ou "Alerta", com a ação sugerida (ex.: solicitar carta de correção)
  • mapa           -> matriz do Mapa dos Incentivos: localidade × origem × finalidade → ICMS / IPI / PIS-COFINS / II
  • municipios     -> municípios da ZFM e das ALCs (os demais das UFs da Amazônia Ocidental = AOC)
  • ncm_restricao  -> produtos sem incentivo ou a verificar (nota 7 do mapa)
  • config         -> finalidade padrão, origens estrangeiras, UFs da AOC, ICMS só interestadual
A finalidade de cada item vem, nesta ordem: escolhida na nota > material (materiais.py) > empresa > padrão.
Se o arquivo não existir, valem os padrões abaixo (tirados do mapa da SUFRAMA, versão 28/09).
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata
import uuid
from pathlib import Path

import materiais as mat
import nfe_xml
import storage as st

ARQ_REGRAS = st.DADOS / "regras.json"
VERSAO_FORMATO = 1

FINALIDADES = ["Comercialização", "Industrialização", "Uso e consumo", "Ativo imobilizado"]
LOCALIDADES = ["ZFM", "ALC", "AOC"]
FORA_AREA = "Fora da área incentivada"
NOMES_LOCALIDADE = {"ZFM": "Zona Franca de Manaus", "ALC": "Área de Livre Comércio", "AOC": "Amazônia Ocidental",
                    FORA_AREA: FORA_AREA}
ORIGENS = ["Nacional", "Estrangeira"]
MERCADORIA_MUNICIPIO = ["Ambas", "Nacional", "Estrangeira"]
PIS_COFINS = ["Redução a zero", "Suspensão", "Não"]
EFEITOS_NCM = ["Sem incentivo", "Verificar"]
NIVEIS = {"nota": "Nota", "item": "Item"}
RESULTADOS = {"erro": "Nota errada", "alerta": "Alerta"}
CONECTORES = ["E", "OU"]

# Estado da conferência de uma nota → (rótulo, ordem para classificar)
ESTADOS = {
    "erro": ("✖ Nota errada", 0),
    "alerta": ("⚠ Alerta", 1),
    "xml_erro": ("⚠ XML ilegível", 2),
    "sem_xml": ("Sem XML", 3),
    "sem_chave": ("Sem chave", 4),
    "ok": ("✔ OK", 5),
}

# ------------------------------------------------------------------ operadores
# (id, rótulo, precisa de valor)
OPERADORES = [
    ("vazio", "está vazio", False),
    ("nao_vazio", "está preenchido", False),
    ("igual", "é igual a", True),
    ("diferente", "é diferente de", True),
    ("em", "está na lista", True),
    ("fora", "não está na lista", True),
    ("contem", "contém", True),
    ("nao_contem", "não contém", True),
    ("comeca", "começa com", True),
    ("nao_comeca", "não começa com", True),
    (">", "maior que", True),
    (">=", "maior ou igual a", True),
    ("<", "menor que", True),
    ("<=", "menor ou igual a", True),
    ("regex", "corresponde à expressão regular", True),
]
ROTULO_OP = {o: r for o, r, _ in OPERADORES}
OP_COM_VALOR = {o for o, _, v in OPERADORES if v}

# ------------------------------------------------------------------ campos
# id -> (nível, rótulo, valores sugeridos). Campos "nota.*" também podem ser usados em regras de item.
_SIM_NAO = ["Sim", "Não"]
_CST_ICMS = ["00", "02", "10", "15", "20", "30", "40", "41", "50", "51", "53", "60", "61", "70", "90",
             "101", "102", "103", "201", "202", "203", "300", "400", "500", "900"]
_GRUPOS_ICMS = ["ICMS00", "ICMS02", "ICMS10", "ICMS15", "ICMS20", "ICMS30", "ICMS40", "ICMS51", "ICMS53", "ICMS60",
                "ICMS61", "ICMS70", "ICMS90", "ICMSPart", "ICMSST", "ICMSSN101", "ICMSSN102", "ICMSSN201",
                "ICMSSN202", "ICMSSN500", "ICMSSN900"]

CAMPOS = {
    # ---------------- nota
    "nota.pedido": ("nota", "Pedido de compra da nota (compra/xPed)", []),
    "nota.natOp": ("nota", "Natureza da operação", []),
    "nota.finNFe": ("nota", "Finalidade da NF-e (código)", ["1", "2", "3", "4"]),
    "nota.idDest": ("nota", "Destino da operação (código)", ["1", "2", "3"]),
    "nota.interestadual": ("nota", "Operação interestadual", _SIM_NAO),
    "nota.cfops": ("nota", "CFOPs da nota", []),
    "nota.emit_cnpj": ("nota", "CNPJ do emitente", []),
    "nota.emit_nome": ("nota", "Razão social do emitente", []),
    "nota.emit_uf": ("nota", "UF do emitente", []),
    "nota.emit_crt": ("nota", "Regime tributário do emitente (CRT)", ["1", "2", "3", "4"]),
    "nota.dest_isuf": ("nota", "Inscrição SUFRAMA do destinatário (ISUF)", []),
    "nota.isuf_confere": ("nota", "ISUF do XML confere com a empresa", _SIM_NAO),
    "nota.dest_uf": ("nota", "UF do destinatário", []),
    "nota.dest_mun": ("nota", "Município do destinatário", []),
    "nota.dest_cmun": ("nota", "Município do destinatário (código IBGE)", []),
    "nota.localidade": ("nota", "Localidade do destinatário (mapa)", LOCALIDADES + [FORA_AREA]),
    "nota.finalidade": ("nota", "Finalidade da entrada (mapa)", FINALIDADES),
    "nota.vNF": ("nota", "Valor total da NF-e", []),
    "nota.vICMS": ("nota", "Valor total do ICMS", []),
    "nota.vICMSDeson": ("nota", "Valor total do ICMS desonerado", []),
    "nota.vIPI": ("nota", "Valor total do IPI", []),
    "nota.vPIS": ("nota", "Valor total do PIS", []),
    "nota.vCOFINS": ("nota", "Valor total do COFINS", []),
    "nota.modFrete": ("nota", "Modalidade do frete (código)", ["0", "1", "2", "3", "4", "9"]),
    "nota.infCpl": ("nota", "Informações complementares", []),
    "nota.simnac_deson7": ("nota", "SIMNAC indica ICMS desonerado motivo 7", _SIM_NAO),
    # ---------------- item
    "item.nItem": ("item", "Nº do item", []),
    "item.cProd": ("item", "Código do produto", []),
    "item.xProd": ("item", "Descrição do produto", []),
    "item.material": ("item", "Material (cadastro de materiais)", []),
    "item.finalidade": ("item", "Finalidade do item (mapa)", FINALIDADES),
    "item.qCom": ("item", "Quantidade", []),
    "item.vUnCom": ("item", "Valor unitário", []),
    "item.vProd": ("item", "Valor total do item", []),
    "item.NCM": ("item", "NCM", []),
    "item.CEST": ("item", "CEST", []),
    "item.CFOP": ("item", "CFOP", ["6101", "6102", "6109", "6110"]),
    "item.cBenef": ("item", "Código de benefício fiscal", []),
    "item.xPed": ("item", "Pedido de compra do item (xPed)", []),
    "item.pedido": ("item", "Pedido de compra (item ou, se vazio, nota)", []),
    "item.nItemPed": ("item", "Item do pedido (nItemPed)", []),
    "item.orig": ("item", "Origem da mercadoria (código)", ["0", "1", "2", "3", "4", "5", "6", "7", "8"]),
    "item.origem": ("item", "Origem para o mapa (Nacional/Estrangeira)", ORIGENS),
    "item.grupo_icms": ("item", "Grupo do ICMS", _GRUPOS_ICMS),
    "item.cst_icms": ("item", "CST/CSOSN do ICMS", _CST_ICMS),
    "item.vBC": ("item", "Base de cálculo do ICMS", []),
    "item.pICMS": ("item", "Alíquota do ICMS (%)", []),
    "item.vICMS": ("item", "Valor do ICMS", []),
    "item.vICMSDeson": ("item", "Valor do ICMS desonerado", []),
    "item.motDesICMS": ("item", "Motivo da desoneração do ICMS", sorted(nfe_xml.CODIGOS["motDesICMS"], key=int)),
    "item.cst_ipi": ("item", "CST do IPI", ["00", "49", "50", "51", "52", "53", "54", "55", "99"]),
    "item.vIPI": ("item", "Valor do IPI", []),
    "item.cst_pis": ("item", "CST do PIS", ["01", "04", "06", "07", "08", "09", "49", "99"]),
    "item.vPIS": ("item", "Valor do PIS", []),
    "item.cst_cofins": ("item", "CST do COFINS", ["01", "04", "06", "07", "08", "09", "49", "99"]),
    "item.vCOFINS": ("item", "Valor do COFINS", []),
    "item.localidade": ("item", "Localidade do item (mapa, considera a origem)", LOCALIDADES + [FORA_AREA]),
    "item.mapa_icms": ("item", "Mapa: ICMS", ["Isento", "Não isento"]),
    "item.mapa_ipi": ("item", "Mapa: IPI", ["Isento", "Não isento"]),
    "item.mapa_pis_cofins": ("item", "Mapa: PIS/COFINS", PIS_COFINS),
    "item.ncm_restricao": ("item", "NCM com restrição de incentivo (nota 7)", []),
}


def rotulo_campo(cid: str) -> str:
    c = CAMPOS.get(cid)
    return c[1] if c else cid


def campos_do_nivel(nivel: str) -> list[str]:
    """Campos que uma regra do nível pode usar (regra de item enxerga também os campos da nota)."""
    return [k for k, v in CAMPOS.items() if v[0] == "nota" or nivel == "item"]


# ================================================================== padrões
def _linha_mapa(loc, origem, fin, icms, ipi, pis_cofins, ii, obs=""):
    return {"localidade": loc, "origem": origem, "finalidade": fin, "icms": icms, "ipi": ipi,
            "pis_cofins": pis_cofins, "ii": ii, "obs": obs}


def _mapa_padrao() -> list[dict]:
    """Matriz do Mapa dos Incentivos Fiscais (ZFM, ALC e AOC) — SUFRAMA, versão 28/09."""
    m = []
    C, I, U, A = FINALIDADES
    z = "Redução a zero"
    # Zona Franca de Manaus — notas (1) (2) (5) (6) (7) (8) (9)
    m += [_linha_mapa("ZFM", "Nacional", C, True, True, z, False, "(1)(7)(8) Conv. ICM 65/88"),
          _linha_mapa("ZFM", "Nacional", I, True, True, z, False, "(1)(7)(8) Conv. ICM 65/88"),
          _linha_mapa("ZFM", "Nacional", U, False, True, z, False, "(1)(7)(8)"),
          _linha_mapa("ZFM", "Nacional", A, False, True, z, False, "(1)(7)(8)"),
          _linha_mapa("ZFM", "Estrangeira", C, False, True, "Não", True, "(2)(7)(9)"),
          _linha_mapa("ZFM", "Estrangeira", I, False, True, "Suspensão", True,
                      "(2)(7)(9) Suspensão do PIS/COFINS só para insumos de projeto aprovado (6)"),
          _linha_mapa("ZFM", "Estrangeira", U, False, True, "Não", True, "(2)(7)(9)"),
          _linha_mapa("ZFM", "Estrangeira", A, False, True, "Suspensão", True, "(2)(7)(9)")]
    # Áreas de Livre Comércio — notas (4) (7) (8) (9)
    m += [_linha_mapa("ALC", "Nacional", C, True, True, z, False, "(7)(8) Conv. ICMS 52/92"),
          _linha_mapa("ALC", "Nacional", I, True, True, z, False, "(7)(8) Conv. ICMS 52/92"),
          _linha_mapa("ALC", "Nacional", U, False, True, z, False, "(7)(8)"),
          _linha_mapa("ALC", "Nacional", A, False, True, z, False, "(7)(8)")]
    m += [_linha_mapa("ALC", "Estrangeira", f, False, True, "Não", True, "(7)(9)") for f in FINALIDADES]
    # Amazônia Ocidental — notas (3) (7) (8) (9) (10)
    m += [_linha_mapa("AOC", "Nacional", f, False, True, "Não", False, "(7)(8) RIPI arts. 95 a 97") for f in FINALIDADES]
    m += [_linha_mapa("AOC", "Estrangeira", f, False, True, "Não", True,
                      "(3)(9) Só NCMs da Portaria Interministerial 300/96") for f in FINALIDADES]
    return m


def _municipios_padrao() -> list[dict]:
    """Notas (1), (2) e (4) do mapa. Os demais municípios de AM, AC, RO e RR são Amazônia Ocidental (10)."""
    def mun(cod, nome, uf, area, merc="Ambas", obs=""):
        return {"cMun": cod, "municipio": nome, "uf": uf, "area": area, "mercadoria": merc, "obs": obs}
    return [
        mun("1302603", "Manaus", "AM", "ZFM"),
        mun("1303569", "Rio Preto da Eva", "AM", "ZFM"),
        mun("1303536", "Presidente Figueiredo", "AM", "ZFM", "Nacional", "Nota (1): só mercadoria nacional"),
        mun("1301902", "Itacoatiara", "AM", "ZFM", "Estrangeira", "Nota (2): só mercadoria estrangeira"),
        mun("1304062", "Tabatinga", "AM", "ALC"),
        mun("1200203", "Cruzeiro do Sul", "AC", "ALC"),
        mun("1200104", "Brasiléia", "AC", "ALC"),
        mun("1200252", "Epitaciolândia", "AC", "ALC"),
        mun("1100106", "Guajará-Mirim", "RO", "ALC"),
        mun("1400100", "Boa Vista", "RR", "ALC"),
        mun("1400159", "Bonfim", "RR", "ALC"),
        mun("1600303", "Macapá", "AP", "ALC"),
        mun("1600600", "Santana", "AP", "ALC"),
    ]


def _ncm_padrao() -> list[dict]:
    """Nota (7) do mapa: produtos que não usufruem dos incentivos."""
    def ncm(prefixo, desc, icms=True, ipi=True, efeito="Sem incentivo", obs=""):
        return {"prefixo": prefixo, "descricao": desc, "sem_icms": icms, "sem_ipi": ipi, "efeito": efeito, "obs": obs}
    perf = ("Perfumaria e cosméticos: têm incentivo se destinados exclusivamente a consumo interno na área "
            "incentivada ou produzidos com matérias-primas regionais (Dec.-Lei 288/67)")
    return [
        ncm("93", "Armas e munições"),
        ncm("24", "Fumo e seus derivados"),
        ncm("2203", "Bebidas alcoólicas — cervejas"),
        ncm("2204", "Bebidas alcoólicas — vinhos"),
        ncm("2205", "Bebidas alcoólicas — vermutes"),
        ncm("2206", "Bebidas alcoólicas — outras fermentadas"),
        ncm("2208", "Bebidas alcoólicas — destilados e licores"),
        ncm("8703", "Automóveis de passageiros",
            obs="IPI: exceto ambulâncias, carros funerários, carros celulares e jipes"),
        ncm("3303", "Perfumes e águas-de-colônia", efeito="Verificar", obs=perf),
        ncm("3304", "Produtos de beleza e maquiagem", efeito="Verificar", obs=perf),
        ncm("3305", "Preparações capilares", efeito="Verificar", obs=perf),
        ncm("3306", "Preparações para higiene bucal", efeito="Verificar", obs=perf),
        ncm("3307", "Preparações para barbear, desodorantes e outras de toucador", efeito="Verificar", obs=perf),
    ]


def _c(campo, op, valor="", conector=""):
    return {"conector": conector, "campo": campo, "op": op, "valor": valor}


def _regras_padrao() -> list[dict]:
    def r(rid, nome, nivel, resultado, condicoes, acao, base=""):
        return {"id": rid, "nome": nome, "nivel": nivel, "resultado": resultado, "condicoes": condicoes,
                "acao": acao, "base": base, "ativa": True, "padrao": True}
    cadsuf = "Regra geral do mapa: inscrição ativa no CADSUF (Res. CAS 38/17)."
    return [
        r("pedido_vazio", "Pedido de compra não informado", "item", "erro",
          [_c("item.pedido", "vazio")],
          "Nota errada — solicitar carta de correção ao fornecedor informando o nº do pedido de compra (xPed).",
          "Regra interna: o pedido de compra é obrigatório."),
        r("motivo_desoneracao", "Desoneração do ICMS sem motivo 7 (SUFRAMA)", "item", "erro",
          [_c("item.cst_icms", "em", "40"), _c("item.motDesICMS", "diferente", "7", "E"),
           _c("item.vICMSDeson", ">", "0", "OU"), _c("item.motDesICMS", "diferente", "7", "E")],
          "Nota errada — solicitar carta de correção ao fornecedor: o motivo da desoneração do ICMS "
          "(motDesICMS) deve ser 7 – SUFRAMA.",
          "Conv. ICMS 134/19; leiaute da NF-e: motDesICMS 7 = SUFRAMA."),
        r("isuf_ausente", "Inscrição SUFRAMA do destinatário não informada", "nota", "erro",
          [_c("nota.dest_isuf", "vazio")],
          "Nota errada — solicitar carta de correção informando a inscrição SUFRAMA do destinatário (ISUF).", cadsuf),
        r("isuf_diferente", "Inscrição SUFRAMA do XML diferente da empresa", "nota", "erro",
          [_c("nota.dest_isuf", "nao_vazio"), _c("nota.isuf_confere", "igual", "Não", "E")],
          "Nota errada — solicitar carta de correção com a inscrição SUFRAMA correta da empresa.", cadsuf),
        r("mapa_icms_sem_desoneracao", "Mapa: ICMS isento, mas o item não foi desonerado", "item", "alerta",
          [_c("item.mapa_icms", "igual", "Isento"), _c("item.cst_icms", "fora", "40", "E"),
           _c("item.vICMSDeson", "<=", "0", "E")],
          "Verificar com o fornecedor: pelo mapa a operação tem isenção do ICMS, mas o imposto foi destacado.",
          "Conv. ICM 65/88 e Conv. ICMS 52/92 (mapa, nota 8)."),
        r("mapa_icms_desoneracao_indevida", "Mapa: desoneração SUFRAMA sem isenção prevista", "item", "alerta",
          [_c("item.mapa_icms", "igual", "Não isento"), _c("item.motDesICMS", "igual", "7", "E")],
          "Verificar: o item foi desonerado pelo motivo 7, mas pelo mapa não há isenção do ICMS para esta "
          "localidade, finalidade, origem ou NCM.",
          "Mapa dos incentivos fiscais (notas 1, 7 e 8)."),
        r("mapa_ipi", "Mapa: IPI isento, mas destacado", "item", "alerta",
          [_c("item.mapa_ipi", "igual", "Isento"), _c("item.vIPI", ">", "0", "E")],
          "Verificar com o fornecedor: pelo mapa o IPI é isento nesta operação.",
          "Decreto 7.212/10 (RIPI) — mapa, nota 8."),
        r("mapa_pis_cofins", "Mapa: PIS/COFINS com benefício, mas destacados", "item", "alerta",
          [_c("item.mapa_pis_cofins", "diferente", "Não"), _c("item.vPIS", ">", "0", "E"),
           _c("item.mapa_pis_cofins", "diferente", "Não", "OU"), _c("item.vCOFINS", ">", "0", "E")],
          "Verificar com o fornecedor. PIS/COFINS não são controlados pela SUFRAMA (Receita Federal).",
          "Lei 10.996/04 — mapa, nota 5."),
        r("ncm_restricao", "NCM com restrição de incentivo", "item", "alerta",
          [_c("item.ncm_restricao", "nao_vazio")],
          "Conferir se o produto tem direito ao incentivo (armas, munições, fumo, bebidas alcoólicas, automóveis "
          "de passageiros, perfumaria e cosméticos).",
          "Mapa dos incentivos fiscais, nota 7."),
        r("fora_area", "Destinatário fora da área incentivada", "nota", "alerta",
          [_c("nota.localidade", "igual", FORA_AREA)],
          "Conferir o endereço do destinatário: o município não está na ZFM, ALC ou Amazônia Ocidental.",
          "Mapa, notas 1, 2, 4 e 10."),
        {**r("material_nao_cadastrado", "Material não cadastrado", "item", "alerta",
             [_c("item.material", "vazio")],
             "Cadastrar o material na aba Materiais (ou pelo detalhe da nota) para definir a finalidade do item.",
             "Cadastro de materiais."), "ativa": False},
    ]


def _config_padrao() -> dict:
    return {"finalidade_padrao": "Comercialização", "origens_estrangeiras": "1, 2, 6, 7",
            "ufs_aoc": "AM, AC, RO, RR", "icms_so_interestadual": True}


def padrao() -> dict:
    return {"versao_formato": VERSAO_FORMATO, "regras": _regras_padrao(), "mapa": _mapa_padrao(),
            "municipios": _municipios_padrao(), "ncm_restricao": _ncm_padrao(), "config": _config_padrao()}


def novo_id() -> str:
    return "r_" + uuid.uuid4().hex[:8]


# ============================================================ carregar/salvar
_cache_arquivo = {"mtime": None, "dados": None}
_versao_memoria = [0]          # muda a cada salvar (invalida o cache das conferências)


def _completar(d: dict) -> dict:
    """Garante todas as chaves (arquivo antigo/editado à mão) sem apagar o que o usuário criou."""
    base = padrao()
    if not isinstance(d, dict):
        return base
    for k in ("regras", "mapa", "municipios", "ncm_restricao"):
        if not isinstance(d.get(k), list):
            d[k] = base[k]
    cfg = d.get("config") if isinstance(d.get("config"), dict) else {}
    d["config"] = {**base["config"], **cfg}
    # linhas do mapa que faltarem (ex.: arquivo editado à mão) voltam com o padrão
    tem = {(m.get("localidade"), m.get("origem"), m.get("finalidade")) for m in d["mapa"]}
    d["mapa"] += [m for m in base["mapa"] if (m["localidade"], m["origem"], m["finalidade"]) not in tem]
    for r in d["regras"]:
        r.setdefault("id", novo_id()); r.setdefault("ativa", True); r.setdefault("nivel", "item")
        r.setdefault("resultado", "alerta"); r.setdefault("condicoes", []); r.setdefault("acao", "")
        r.setdefault("base", ""); r.setdefault("nome", "Regra sem nome")
    d["versao_formato"] = VERSAO_FORMATO
    return d


def carregar() -> dict:
    """Regras atuais (do arquivo, ou os padrões se ainda não foi salvo). Cópia já em cache pela data do arquivo."""
    mtime = ARQ_REGRAS.stat().st_mtime if ARQ_REGRAS.is_file() else None
    if _cache_arquivo["dados"] is None or _cache_arquivo["mtime"] != mtime:
        if mtime is None:
            dados = padrao()
        else:
            try:
                dados = json.loads(ARQ_REGRAS.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                dados = padrao()
        _cache_arquivo.update(mtime=mtime, dados=_completar(dados))
    return _cache_arquivo["dados"]


def salvar(dados: dict) -> None:
    st._gravar_json(ARQ_REGRAS, _completar(copy.deepcopy(dados)))
    _cache_arquivo["dados"] = None
    _versao_memoria[0] += 1
    limpar_cache()


def exportar(dados: dict, caminho: str | Path) -> None:
    Path(caminho).write_text(json.dumps(_completar(copy.deepcopy(dados)), ensure_ascii=False, indent=2),
                             encoding="utf-8")


def importar(caminho: str | Path) -> dict:
    d = json.loads(Path(caminho).read_text(encoding="utf-8"))
    if not isinstance(d, dict) or not any(k in d for k in ("regras", "mapa", "municipios", "ncm_restricao")):
        raise ValueError("O arquivo não tem regras do Liberação de PIN.")
    return _completar(d)


def versao() -> tuple:
    return (_cache_arquivo["mtime"], _versao_memoria[0])


# ================================================================ utilidades
def _txt(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def norm(s) -> str:
    """Texto para comparar: sem acento, minúsculo, espaços simples."""
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().casefold()


def _numero(v) -> float | None:
    s = str(v or "").strip().replace("R$", "").replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:                 # 1.234,56
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _lista_valores(valor: str) -> list[str]:
    return [p.strip() for p in re.split(r"[;,\n]", str(valor or "")) if p.strip()]


def _iguais(a: str, b: str) -> bool:
    na, nb = _numero(a), _numero(b)
    if na is not None and nb is not None and re.fullmatch(r"[\d.,\s-]+", str(a).strip() or "x") \
            and re.fullmatch(r"[\d.,\s-]+", str(b).strip() or "x"):
        return na == nb
    return norm(a) == norm(b)


def avaliar_condicao(valor, op: str, alvo: str) -> bool:
    v = "" if valor is None else str(valor)
    if op == "vazio":
        return not v.strip()
    if op == "nao_vazio":
        return bool(v.strip())
    if op in ("igual", "diferente"):
        r = _iguais(v, alvo)
        return r if op == "igual" else not r
    if op in ("em", "fora"):
        r = any(_iguais(v, x) for x in _lista_valores(alvo))
        return r if op == "em" else not r
    if op in ("contem", "nao_contem"):
        r = any(norm(x) in norm(v) for x in _lista_valores(alvo) or [alvo])
        return r if op == "contem" else not r
    if op in ("comeca", "nao_comeca"):
        r = any(norm(v).startswith(norm(x)) for x in _lista_valores(alvo) or [alvo])
        return r if op == "comeca" else not r
    if op in (">", ">=", "<", "<="):
        a, b = _numero(v), _numero(alvo)
        a = 0.0 if a is None else a                  # campo vazio conta como zero
        if b is None:
            return False
        return {">": a > b, ">=": a >= b, "<": a < b, "<=": a <= b}[op]
    if op == "regex":
        try:
            return re.search(alvo, v, re.IGNORECASE) is not None
        except re.error:
            return False
    return False


def grupos_condicoes(condicoes: list[dict]) -> list[list[dict]]:
    """Separa as condições em grupos "E" ligados por "OU" (E vale antes de OU, como na matemática)."""
    grupos = [[]]
    for i, c in enumerate(condicoes):
        if i and str(c.get("conector", "E")).upper() == "OU":
            grupos.append([])
        grupos[-1].append(c)
    return [g for g in grupos if g]


def _grupo_verdadeiro(condicoes: list[dict], ctx: dict) -> list[dict] | None:
    """Primeiro grupo "E" totalmente verdadeiro (ou None)."""
    for g in grupos_condicoes(condicoes):
        if all(avaliar_condicao(ctx.get(c.get("campo"), ""), c.get("op", ""), c.get("valor", "")) for c in g):
            return g
    return None


def descrever_condicoes(condicoes: list[dict]) -> str:
    partes = []
    for i, c in enumerate(condicoes):
        txt = f"{rotulo_campo(c.get('campo', ''))} {ROTULO_OP.get(c.get('op'), c.get('op', ''))}"
        if c.get("op") in OP_COM_VALOR:
            txt += f" “{c.get('valor', '')}”"
        if i:
            txt = f"{str(c.get('conector') or 'E').upper()} {txt}"
        partes.append(txt)
    return " ".join(partes)


def validar_regra(r: dict) -> list[str]:
    erros = []
    if not str(r.get("nome", "")).strip():
        erros.append("Dê um nome à regra.")
    conds = r.get("condicoes") or []
    if not conds:
        erros.append("Inclua pelo menos uma condição.")
    validos = set(campos_do_nivel(r.get("nivel", "item")))
    for i, c in enumerate(conds, 1):
        if c.get("campo") not in validos:
            erros.append(f"Condição {i}: escolha um campo válido para regra de {NIVEIS.get(r.get('nivel'), '')}.")
        if c.get("op") not in ROTULO_OP:
            erros.append(f"Condição {i}: escolha o operador.")
        elif c.get("op") in OP_COM_VALOR and not str(c.get("valor", "")).strip():
            erros.append(f"Condição {i}: informe o valor.")
        elif c.get("op") in (">", ">=", "<", "<=") and _numero(c.get("valor")) is None:
            erros.append(f"Condição {i}: “{c.get('valor')}” não é número.")
        elif c.get("op") == "regex":
            try:
                re.compile(c.get("valor", ""))
            except re.error as e:
                erros.append(f"Condição {i}: expressão regular inválida ({e}).")
    return erros


# ================================================================ mapa
def _set_codigos(txt: str) -> set[str]:
    return {x.strip().upper() for x in re.split(r"[,;\s]+", txt or "") if x.strip()}


def localidade(cmun: str, xmun: str, uf: str, origem: str, dados: dict) -> str:
    """ZFM / ALC / AOC / fora da área — pelo município do destinatário e pela origem da mercadoria."""
    cmun, nmun, uf = st.so_digitos(cmun), norm(xmun), (uf or "").strip().upper()
    for m in dados["municipios"]:
        mesmo = (cmun and st.so_digitos(m.get("cMun")) == cmun) or \
                (nmun and norm(m.get("municipio")) == nmun and (m.get("uf", "").upper() == uf or not uf))
        if mesmo and m.get("mercadoria", "Ambas") in ("Ambas", origem) and m.get("area") in LOCALIDADES:
            return m["area"]
    if uf and uf in _set_codigos(dados["config"].get("ufs_aoc", "")):
        return "AOC"
    return FORA_AREA


def linha_mapa(loc: str, origem: str, finalidade: str, dados: dict) -> dict | None:
    for m in dados["mapa"]:
        if m.get("localidade") == loc and m.get("origem") == origem and m.get("finalidade") == finalidade:
            return m
    return None


def restricao_ncm(ncm: str, dados: dict) -> dict | None:
    """Restrição de maior prefixo que casa com o NCM."""
    ncm = st.so_digitos(ncm)
    melhor = None
    for r in dados["ncm_restricao"]:
        p = st.so_digitos(r.get("prefixo"))
        if p and ncm.startswith(p) and (melhor is None or len(p) > len(st.so_digitos(melhor.get("prefixo")))):
            melhor = r
    return melhor


# ============================================================== extração
def _det_lista(a: dict) -> list[dict]:
    det = a.get("det")
    return [d for d in (det if isinstance(det, list) else [det]) if isinstance(d, dict)]


def campos_nota(dx: dict, nota: dict, empresa: dict, finalidade: str, dados: dict) -> dict:
    a = dx.get("arvore", {}) or {}
    g = nfe_xml._g
    ide = a.get("ide", {}) if isinstance(a.get("ide"), dict) else {}
    emit = a.get("emit", {}) if isinstance(a.get("emit"), dict) else {}
    dest = a.get("dest", {}) if isinstance(a.get("dest"), dict) else {}
    ee = emit.get("enderEmit", {}) if isinstance(emit.get("enderEmit"), dict) else {}
    ed = dest.get("enderDest", {}) if isinstance(dest.get("enderDest"), dict) else {}
    tot = g(a, "total/ICMSTot", {})
    tot = tot if isinstance(tot, dict) else {}
    adic = a.get("infAdic", {}) if isinstance(a.get("infAdic"), dict) else {}
    transp = a.get("transp", {}) if isinstance(a.get("transp"), dict) else {}
    cfops = sorted({_txt(g(d, "prod/CFOP")) for d in _det_lista(a)} - {""})
    isuf = st.so_digitos(_txt(dest.get("ISUF")))
    emit_uf, dest_uf = _txt(ee.get("UF")).upper(), _txt(ed.get("UF")).upper()
    deson7 = (nota.get("detalhe", {}) or {}).get('Indicação do Valor do ICMS Desonerado pelo Motivo "7-Suframa"', "")
    return {
        "nota.pedido": _txt(g(a, "compra/xPed")),
        "nota.natOp": _txt(ide.get("natOp")),
        "nota.finNFe": _txt(ide.get("finNFe")),
        "nota.idDest": _txt(ide.get("idDest")),
        "nota.interestadual": "Sim" if emit_uf and dest_uf and emit_uf != dest_uf else "Não",
        "nota.cfops": ", ".join(cfops),
        "nota.emit_cnpj": _txt(emit.get("CNPJ")) or _txt(emit.get("CPF")),
        "nota.emit_nome": _txt(emit.get("xNome")),
        "nota.emit_uf": emit_uf,
        "nota.emit_crt": _txt(emit.get("CRT")),
        "nota.dest_isuf": isuf,
        "nota.isuf_confere": "Sim" if isuf and isuf == st.so_digitos(empresa.get("Inscricao Suframa")) else "Não",
        "nota.dest_uf": dest_uf,
        "nota.dest_mun": _txt(ed.get("xMun")),
        "nota.dest_cmun": _txt(ed.get("cMun")),
        "nota.localidade": localidade(_txt(ed.get("cMun")), _txt(ed.get("xMun")), dest_uf, "Nacional", dados),
        "nota.finalidade": finalidade,
        "nota.vNF": _txt(tot.get("vNF")),
        "nota.vICMS": _txt(tot.get("vICMS")),
        "nota.vICMSDeson": _txt(tot.get("vICMSDeson")),
        "nota.vIPI": _txt(tot.get("vIPI")),
        "nota.vPIS": _txt(tot.get("vPIS")),
        "nota.vCOFINS": _txt(tot.get("vCOFINS")),
        "nota.modFrete": _txt(transp.get("modFrete")),
        "nota.infCpl": _txt(adic.get("infCpl")),
        "nota.simnac_deson7": "Sim" if deson7 and not norm(deson7).startswith("nao possui") else "Não",
    }


def campos_itens(dx: dict, cn: dict, dados: dict) -> list[dict]:
    """Uma linha por item, já com o enquadramento no mapa (localidade, ICMS, IPI, PIS/COFINS)."""
    a = dx.get("arvore", {}) or {}
    g = nfe_xml._g
    cfg = dados["config"]
    estrangeiras = _set_codigos(cfg.get("origens_estrangeiras", ""))
    ed = g(a, "dest/enderDest", {})
    ed = ed if isinstance(ed, dict) else {}
    saida = []
    for i, det in enumerate(_det_lista(a), 1):
        icms = g(det, "imposto/ICMS/*", {})
        icms = icms if isinstance(icms, dict) else {}
        orig = _txt(icms.get("orig"))
        origem = "Estrangeira" if orig.upper() in estrangeiras else "Nacional"
        loc = localidade(_txt(ed.get("cMun")), _txt(ed.get("xMun")), cn["nota.dest_uf"], origem, dados)
        ncm = _txt(g(det, "prod/NCM"))
        xped = _txt(g(det, "prod/xPed"))
        xprod, cprod = _txt(g(det, "prod/xProd")), _txt(g(det, "prod/cProd"))
        v_unit, v_total = _txt(g(det, "prod/vUnCom")), _txt(g(det, "prod/vProd"))

        # finalidade do item: escolhida na nota > material > empresa/padrão
        cls = mat.classificar(ncm, xprod, cprod, v_unit, v_total)
        if cn.get("_fonte_finalidade") == "nota":
            fin, fonte_fin = cn["nota.finalidade"], "nota"
        elif cls:
            fin, fonte_fin = cls["finalidade"], "material"
        else:
            fin, fonte_fin = cn["nota.finalidade"], cn.get("_fonte_finalidade", "empresa")

        motivos = [f"{loc} · {origem} · {fin}"]
        lm = linha_mapa(loc, origem, fin, dados) if loc != FORA_AREA else None
        isento_icms, isento_ipi = bool(lm and lm.get("icms")), bool(lm and lm.get("ipi"))
        pc = (lm.get("pis_cofins") or "Não") if lm else "Não"
        restr = restricao_ncm(ncm, dados)
        txt_restr = ""
        if restr:
            txt_restr = f"{restr.get('efeito', 'Sem incentivo')} — {restr.get('descricao', '')} (NCM {restr.get('prefixo')})"
            if restr.get("efeito", "Sem incentivo") == "Sem incentivo":
                if restr.get("sem_icms") and isento_icms:
                    isento_icms = False; motivos.append(f"NCM {ncm} sem isenção do ICMS ({restr.get('descricao')})")
                if restr.get("sem_ipi") and isento_ipi:
                    isento_ipi = False; motivos.append(f"NCM {ncm} sem isenção do IPI ({restr.get('descricao')})")
        if isento_icms and cfg.get("icms_so_interestadual", True) and cn["nota.interestadual"] != "Sim":
            isento_icms = False
            motivos.append("operação interna (isenção do Conv. 65/88 só nas remessas de outra UF)")

        saida.append({
            "item.nItem": _txt(det.get("@nItem")) or _txt(det.get("nItem")) or str(i),
            "item.cProd": cprod,
            "item.xProd": xprod,
            "item.material": cls["material"] if cls else "",
            "item.finalidade": fin,
            "item.qCom": _txt(g(det, "prod/qCom")),
            "item.vUnCom": v_unit,
            "item.vProd": v_total,
            "_fonte_finalidade": fonte_fin,
            "_motivo_material": cls["motivo"] if cls else "",
            "_uCom": _txt(g(det, "prod/uCom")),
            "item.NCM": ncm,
            "item.CEST": _txt(g(det, "prod/CEST")),
            "item.CFOP": _txt(g(det, "prod/CFOP")),
            "item.cBenef": _txt(g(det, "prod/cBenef")),
            "item.xPed": xped,
            "item.pedido": xped or cn["nota.pedido"],
            "item.nItemPed": _txt(g(det, "prod/nItemPed")),
            "item.orig": orig,
            "item.origem": origem,
            "item.grupo_icms": nfe_xml._grupo_nome(det, "imposto/ICMS"),
            "item.cst_icms": _txt(icms.get("CST")) or _txt(icms.get("CSOSN")),
            "item.vBC": _txt(icms.get("vBC")),
            "item.pICMS": _txt(icms.get("pICMS")),
            "item.vICMS": _txt(icms.get("vICMS")),
            "item.vICMSDeson": _txt(icms.get("vICMSDeson")),
            "item.motDesICMS": _txt(icms.get("motDesICMS")),
            "item.cst_ipi": _txt(g(det, "imposto/IPI/*/CST")),
            "item.vIPI": _txt(g(det, "imposto/IPI/*/vIPI")),
            "item.cst_pis": _txt(g(det, "imposto/PIS/*/CST")),
            "item.vPIS": _txt(g(det, "imposto/PIS/*/vPIS")),
            "item.cst_cofins": _txt(g(det, "imposto/COFINS/*/CST")),
            "item.vCOFINS": _txt(g(det, "imposto/COFINS/*/vCOFINS")),
            "item.localidade": loc,
            "item.mapa_icms": "Isento" if isento_icms else "Não isento",
            "item.mapa_ipi": "Isento" if isento_ipi else "Não isento",
            "item.mapa_pis_cofins": pc,
            "item.ncm_restricao": txt_restr,
            "_enquadramento": "; ".join(motivos),
        })
    return saida


# ============================================================== conferência
def _valor_exibir(cid: str, v: str) -> str:
    if not v:
        return "(vazio)"
    tag = cid.split(".", 1)[-1]
    if tag == "motDesICMS":
        return nfe_xml.formatar("motDesICMS", v)
    return nfe_xml.formatar(tag, v) if tag.startswith(("v", "p")) else v


def _detalhe(grupo: list[dict], ctx: dict) -> str:
    vistos, partes = set(), []
    for c in grupo:
        cid = c.get("campo")
        if cid in vistos:
            continue
        vistos.add(cid)
        partes.append(f"{rotulo_campo(cid)}: {_valor_exibir(cid, ctx.get(cid, ''))}")
    if any(str(c.get("campo", "")).startswith(("item.mapa_", "item.localidade", "item.ncm_", "item.finalidade"))
           for c in grupo):
        if ctx.get("item.material"):
            partes.append(f"material: {ctx['item.material']}")
        partes.append(f"enquadramento: {ctx.get('_enquadramento', '')}")
    return "; ".join(partes)


def finalidade_efetiva(empresa: dict, nid: str, acomp: dict, dados: dict) -> tuple[str, str]:
    """(finalidade, de onde veio: "nota" / "empresa" / "padrão")."""
    f = (acomp.get(nid, {}) or {}).get("finalidade")
    if f in FINALIDADES:
        return f, "nota"
    f = (empresa or {}).get("Finalidade")
    if f in FINALIDADES:
        return f, "empresa"
    f = dados["config"].get("finalidade_padrao")
    return (f if f in FINALIDADES else FINALIDADES[0]), "padrão"


def conferir_xml(dx: dict, nota: dict, empresa: dict, finalidade: str, dados: dict | None = None,
                 fonte: str = "empresa") -> dict:
    """Aplica as regras ativas aos campos do XML. Devolve estado + ocorrências + itens com material/finalidade.
    fonte: de onde veio a finalidade da nota ("nota" = escolhida manualmente; vale para todos os itens)."""
    dados = dados or carregar()
    cn = campos_nota(dx, nota, empresa, finalidade, dados)
    cn["_fonte_finalidade"] = fonte
    itens = campos_itens(dx, cn, dados)
    ocorrencias = []
    for r in dados["regras"]:
        if not r.get("ativa", True) or not r.get("condicoes"):
            continue
        detalhes, nitens = [], []
        if r.get("nivel") == "nota":
            gv = _grupo_verdadeiro(r["condicoes"], cn)
            if gv:
                detalhes.append(_detalhe(gv, cn))
        else:
            for it in itens:
                ctx = {**cn, **it}
                gv = _grupo_verdadeiro(r["condicoes"], ctx)
                if gv:
                    nitens.append(it["item.nItem"])
                    desc = it["item.xProd"][:45] + ("…" if len(it["item.xProd"]) > 45 else "")
                    detalhes.append(f"Item {it['item.nItem']} — {desc} (NCM {it['item.NCM'] or '—'}): {_detalhe(gv, ctx)}")
        if detalhes:
            ocorrencias.append({"id": r.get("id"), "nome": r.get("nome", ""), "resultado": r.get("resultado", "alerta"),
                                "nivel": r.get("nivel", "item"), "acao": r.get("acao", ""), "base": r.get("base", ""),
                                "itens": nitens, "detalhes": detalhes})
    ocorrencias.sort(key=lambda o: 0 if o["resultado"] == "erro" else 1)
    if any(o["resultado"] == "erro" for o in ocorrencias):
        estado = "erro"
    elif ocorrencias:
        estado = "alerta"
    else:
        estado = "ok"
    itens_info = [{"n": it["item.nItem"], "cProd": it["item.cProd"], "xProd": it["item.xProd"], "NCM": it["item.NCM"],
                   "qCom": it["item.qCom"], "uCom": it["_uCom"], "vUnCom": it["item.vUnCom"], "vProd": it["item.vProd"],
                   "material": it["item.material"], "finalidade": it["item.finalidade"],
                   "fonte": it["_fonte_finalidade"], "motivo_material": it["_motivo_material"]} for it in itens]
    return {"estado": estado, "ocorrencias": ocorrencias, "finalidade": finalidade,
            "localidade": cn["nota.localidade"], "interestadual": cn["nota.interestadual"],
            "isuf": cn["nota.dest_isuf"], "itens": len(itens),
            "enquadramento": sorted({it["_enquadramento"].split(";")[0] for it in itens}, key=lambda t: t),
            "itens_info": itens_info,
            "materiais": list(dict.fromkeys(i["material"] for i in itens_info if i["material"])),
            "sem_material": sum(not i["material"] for i in itens_info)}


_cache_conf: dict = {}


def limpar_cache() -> None:
    _cache_conf.clear()


def conferir_nota(empresa: dict, nota: dict, acomp: dict | None = None, registro: dict | None = None) -> dict:
    """Conferência da nota (com cache: só refaz se o XML, as regras ou a finalidade mudarem)."""
    dados = carregar()
    nid = nota.get("id") or st.id_nota(nota)
    acomp = st.carregar_acompanhamento() if acomp is None else acomp
    fin, fonte = finalidade_efetiva(empresa, nid, acomp, dados)
    chave = st.so_digitos((nota.get("detalhe", {}) or {}).get("Nº Chave de Acesso"))
    base = {"finalidade": fin, "fonte_finalidade": fonte, "ocorrencias": []}
    if len(chave) != 44:
        return {**base, "estado": "sem_chave"}
    caminho, _ = st.xml_da_nota(empresa, chave, registro)
    if not caminho:
        return {**base, "estado": "sem_xml"}
    try:
        mtime = caminho.stat().st_mtime
    except OSError:
        return {**base, "estado": "sem_xml"}
    deson7 = (nota.get("detalhe", {}) or {}).get('Indicação do Valor do ICMS Desonerado pelo Motivo "7-Suframa"', "")
    assinatura = (str(caminho), mtime, versao(), mat.versao(), fin, fonte,
                  st.so_digitos(empresa.get("Inscricao Suframa")), deson7)
    chave_cache = (st.chave_empresa(empresa), chave)
    em_cache = _cache_conf.get(chave_cache)
    if em_cache and em_cache[0] == assinatura:
        return em_cache[1]
    dx = st.dados_xml(empresa, chave)
    if not dx:
        res = {**base, "estado": "sem_xml"}
    elif dx.get("erro"):
        res = {**base, "estado": "xml_erro", "erro": dx["erro"]}
    else:
        res = {**base, **conferir_xml(dx, nota, empresa, fin, dados, fonte), "fonte_finalidade": fonte}
    _cache_conf[chave_cache] = (assinatura, res)
    return res


def conferir_empresa(empresa: dict, notas: list[dict], acomp: dict | None = None) -> dict:
    """{id da nota: conferência} para todas as notas da empresa."""
    if not empresa:
        return {}
    acomp = st.carregar_acompanhamento() if acomp is None else acomp
    registro = st.carregar_registro_xml(empresa)
    return {(n.get("id") or st.id_nota(n)): conferir_nota(empresa, n, acomp, registro) for n in notas}


def rotulo_materiais(conf: dict | None) -> str:
    """Texto curto da coluna "Material" do painel."""
    if not conf or "itens_info" not in conf:
        return ""
    itens = conf["itens_info"]
    nomes = conf.get("materiais", [])
    if not nomes:
        return "Não cadastrado"
    fins = list(dict.fromkeys(i["finalidade"] for i in itens if i["material"]))
    txt = nomes[0] if len(nomes) == 1 else f"{nomes[0]} +{len(nomes) - 1}"
    if len(fins) == 1:
        txt += f" · {fins[0]}"
    if conf.get("sem_material"):
        txt += f" (+{conf['sem_material']} sem cadastro)"
    return txt


def rotulo_estado(conf: dict | None) -> str:
    if not conf:
        return ""
    rot = ESTADOS.get(conf.get("estado"), ("", 9))[0]
    erros = sum(o["resultado"] == "erro" for o in conf.get("ocorrencias", []))
    alertas = sum(o["resultado"] == "alerta" for o in conf.get("ocorrencias", []))
    if conf.get("estado") == "erro":
        return f"{rot} ({erros})" + (f" + {alertas} alerta(s)" if alertas else "")
    if conf.get("estado") == "alerta":
        return f"{rot} ({alertas})"
    return rot


def ordem_estado(conf: dict | None) -> int:
    return ESTADOS.get((conf or {}).get("estado"), ("", 9))[1]


def resumo_ocorrencias(conf: dict | None, so_erros: bool = False) -> str:
    """Texto curto (uma linha por regra disparada) para observação e Excel."""
    linhas = []
    for o in (conf or {}).get("ocorrencias", []):
        if so_erros and o["resultado"] != "erro":
            continue
        itens = f" (itens {', '.join(o['itens'])})" if o.get("itens") else ""
        linhas.append(f"{RESULTADOS.get(o['resultado'], '')}: {o['nome']}{itens}")
    return "\n".join(linhas)


def texto_carta_correcao(conf: dict, dx: dict | None, nota: dict) -> str:
    """Texto pronto para pedir a correção ao fornecedor (só as regras com resultado "Nota errada")."""
    a = (dx or {}).get("arvore", {}) or {}
    ide = a.get("ide", {}) if isinstance(a.get("ide"), dict) else {}
    emit = a.get("emit", {}) if isinstance(a.get("emit"), dict) else {}
    dest = a.get("dest", {}) if isinstance(a.get("dest"), dict) else {}
    g, d = nota.get("grid", {}), nota.get("detalhe", {})
    nnf = _txt(ide.get("nNF")) or g.get("Nº Nota Fiscal", "")
    serie = _txt(ide.get("serie"))
    emissao = nfe_xml.formatar("dhEmi", _txt(ide.get("dhEmi"))).split(" ")[0] or g.get("Data de Emissão", "")
    chave = st.so_digitos(d.get("Nº Chave de Acesso"))
    linhas = [f"À {_txt(emit.get('xNome')) or g.get('Razão Social', '')}", "", "Prezados,", "",
              f"Na NF-e nº {nnf}{' série ' + serie if serie else ''}, emitida em {emissao}, chave de acesso {chave}, "
              f"destinada a {_txt(dest.get('xNome'))} (inscrição SUFRAMA {_txt(dest.get('ISUF')) or '—'}), "
              "identificamos o(s) seguinte(s) problema(s), que impedem a liberação do PIN na SUFRAMA:", ""]
    erros = [o for o in conf.get("ocorrencias", []) if o["resultado"] == "erro"]
    for n, o in enumerate(erros, 1):
        linhas.append(f"{n}. {o['nome']}")
        for det in o["detalhes"]:
            linhas.append(f"   • {det}")
        if o.get("acao"):
            linhas.append(f"   Providência: {o['acao']}")
        linhas.append("")
    linhas += ["Solicitamos a emissão da carta de correção eletrônica (CC-e) com os ajustes acima "
               "e o envio do XML do evento.", "", "Atenciosamente,"]
    return "\n".join(linhas)
