"""
nfe_xml.py — lê o XML da NF-e (modelo 55, leiaute 4.00) e devolve os dados prontos para o painel.

- Não depende da ordem dos elementos: o consultadanfe.com regera o XML e as tags podem vir
  fora da ordem do leiaute oficial.
- Guarda TODOS os campos (árvore completa do infNFe + protocolo de autorização) e monta,
  a partir deles, o resumo (identificação, emitente, destinatário, totais, transporte,
  cobrança, pagamento, informações adicionais) e a lista de itens com os impostos
  (ICMS, IPI, PIS, COFINS e IBS/CBS da Reforma Tributária).
- Rótulos em português e códigos traduzidos (ex.: motDesICMS 7 → "7 — SUFRAMA").
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERSAO_LEITOR = 1       # muda quando o formato importado mudar (força reimportar)

# ------------------------------------------------------------------ rótulos
ROTULOS = {
    # identificação
    "ide": "Identificação", "cUF": "UF do emitente (código)", "cNF": "Código numérico", "natOp": "Natureza da operação",
    "mod": "Modelo", "serie": "Série", "nNF": "Número da NF-e", "dhEmi": "Data/hora de emissão",
    "dhSaiEnt": "Data/hora de saída/entrada", "tpNF": "Tipo de operação", "idDest": "Destino da operação",
    "cMunFG": "Município do fato gerador", "tpImp": "Formato do DANFE", "tpEmis": "Tipo de emissão",
    "cDV": "Dígito verificador", "tpAmb": "Ambiente", "finNFe": "Finalidade", "indFinal": "Consumidor final",
    "indPres": "Presença do comprador", "indIntermed": "Intermediador", "procEmi": "Processo de emissão",
    "verProc": "Versão do aplicativo emissor", "NFref": "Documentos referenciados", "refNFe": "Chave referenciada",
    "dhCont": "Data/hora da contingência", "xJust": "Justificativa",
    # pessoas
    "emit": "Emitente", "dest": "Destinatário", "CNPJ": "CNPJ", "CPF": "CPF", "xNome": "Razão social / nome",
    "xFant": "Nome fantasia", "IE": "Inscrição estadual", "IEST": "IE do substituto tributário",
    "IM": "Inscrição municipal", "CNAE": "CNAE", "CRT": "Regime tributário (CRT)", "ISUF": "Inscrição SUFRAMA",
    "indIEDest": "Indicador da IE do destinatário", "email": "E-mail", "idEstrangeiro": "ID estrangeiro",
    "enderEmit": "Endereço do emitente", "enderDest": "Endereço do destinatário", "xLgr": "Logradouro",
    "nro": "Número", "xCpl": "Complemento", "xBairro": "Bairro", "cMun": "Município (código IBGE)",
    "xMun": "Município", "UF": "UF", "CEP": "CEP", "cPais": "País (código)", "xPais": "País", "fone": "Telefone",
    "autXML": "Autorizados a baixar o XML", "retirada": "Local de retirada", "entrega": "Local de entrega",
    # itens
    "det": "Item", "nItem": "Nº do item", "prod": "Produto", "cProd": "Código do produto", "cEAN": "GTIN/EAN",
    "xProd": "Descrição", "NCM": "NCM", "NVE": "NVE", "CEST": "CEST", "indEscala": "Escala relevante",
    "CNPJFab": "CNPJ do fabricante", "cBenef": "Código de benefício fiscal", "EXTIPI": "EX TIPI",
    "CFOP": "CFOP", "uCom": "Unidade comercial", "qCom": "Quantidade comercial", "vUnCom": "Valor unitário",
    "vProd": "Valor do produto", "cEANTrib": "GTIN/EAN tributável", "uTrib": "Unidade tributável",
    "qTrib": "Quantidade tributável", "vUnTrib": "Valor unitário tributável", "indTot": "Compõe o total",
    "xPed": "Pedido de compra", "nItemPed": "Item do pedido", "nFCI": "Nº FCI", "infAdProd": "Inf. adicionais do produto",
    "rastro": "Rastreabilidade", "nLote": "Lote", "qLote": "Quantidade no lote", "dFab": "Fabricação", "dVal": "Validade",
    "DI": "Declaração de importação", "vItem": "Valor total do item",
    # impostos
    "imposto": "Impostos", "vTotTrib": "Total aproximado de tributos", "ICMS": "ICMS", "orig": "Origem da mercadoria",
    "CST": "CST", "CSOSN": "CSOSN", "modBC": "Modalidade da BC", "pRedBC": "Redução da BC (%)", "vBC": "Base de cálculo",
    "pICMS": "Alíquota ICMS (%)", "vICMS": "Valor do ICMS", "vICMSDeson": "ICMS desonerado",
    "motDesICMS": "Motivo da desoneração", "indDeduzDeson": "Deduz desoneração", "modBCST": "Modalidade da BC ST",
    "pMVAST": "MVA ST (%)", "pRedBCST": "Redução da BC ST (%)", "vBCST": "Base de cálculo ST", "pICMSST": "Alíquota ICMS ST (%)",
    "vICMSST": "Valor do ICMS ST", "vBCFCP": "BC do FCP", "pFCP": "FCP (%)", "vFCP": "Valor do FCP",
    "vBCFCPST": "BC do FCP ST", "pFCPST": "FCP ST (%)", "vFCPST": "Valor do FCP ST", "vICMSOp": "ICMS da operação",
    "pDif": "Diferimento (%)", "vICMSDif": "ICMS diferido", "vBCSTRet": "BC ST retido", "pST": "Alíquota ST (%)",
    "vICMSSTRet": "ICMS ST retido", "vICMSSubstituto": "ICMS do substituto", "pCredSN": "Crédito SN (%)",
    "vCredICMSSN": "Crédito de ICMS (SN)", "ICMSUFDest": "ICMS interestadual (DIFAL)", "vBCUFDest": "BC UF destino",
    "pFCPUFDest": "FCP UF destino (%)", "pICMSUFDest": "Alíquota interna UF destino (%)",
    "pICMSInter": "Alíquota interestadual (%)", "pICMSInterPart": "Partilha (%)", "vFCPUFDest": "FCP UF destino",
    "vICMSUFDest": "ICMS UF destino", "vICMSUFRemet": "ICMS UF remetente",
    "IPI": "IPI", "cEnq": "Enquadramento IPI", "clEnq": "Classe de enquadramento", "CNPJProd": "CNPJ do produtor",
    "cSelo": "Selo de controle", "qSelo": "Qtd. de selos", "IPITrib": "IPI tributado", "IPINT": "IPI não tributado",
    "pIPI": "Alíquota IPI (%)", "vIPI": "Valor do IPI", "qUnid": "Quantidade", "vUnid": "Valor por unidade",
    "II": "Imposto de importação", "vII": "Valor do II", "vDespAdu": "Despesas aduaneiras", "vIOF": "Valor do IOF",
    "PIS": "PIS", "PISAliq": "PIS (alíquota)", "PISQtde": "PIS (quantidade)", "PISNT": "PIS não tributado",
    "PISOutr": "PIS (outras)", "pPIS": "Alíquota PIS (%)", "vPIS": "Valor do PIS", "qBCProd": "Qtd. BC",
    "vAliqProd": "Alíquota por unidade", "COFINS": "COFINS", "COFINSAliq": "COFINS (alíquota)",
    "COFINSQtde": "COFINS (quantidade)", "COFINSNT": "COFINS não tributado", "COFINSOutr": "COFINS (outras)",
    "pCOFINS": "Alíquota COFINS (%)", "vCOFINS": "Valor do COFINS",
    "IBSCBS": "IBS/CBS (Reforma Tributária)", "cClassTrib": "Classificação tributária", "gIBSCBS": "Grupo IBS/CBS",
    "gIBSUF": "IBS estadual", "pIBSUF": "Alíquota IBS UF (%)", "vIBSUF": "Valor IBS UF", "gIBSMun": "IBS municipal",
    "pIBSMun": "Alíquota IBS município (%)", "vIBSMun": "Valor IBS município", "vIBS": "Valor do IBS", "gCBS": "CBS",
    "pCBS": "Alíquota CBS (%)", "vCBS": "Valor da CBS", "gRed": "Redução de alíquota", "pRedAliq": "Redução da alíquota (%)",
    "pAliqEfet": "Alíquota efetiva (%)", "gDif": "Diferimento", "vDif": "Valor diferido", "gDevTrib": "Devolução de tributos",
    "vDevTrib": "Valor devolvido", "gTribRegular": "Tributação regular", "CSTReg": "CST regular",
    "cClassTribReg": "Classificação tributária regular", "pAliqEfetRegIBSUF": "Alíquota efetiva regular IBS UF (%)",
    "vTribRegIBSUF": "Tributo regular IBS UF", "pAliqEfetRegIBSMun": "Alíquota efetiva regular IBS município (%)",
    "vTribRegIBSMun": "Tributo regular IBS município", "pAliqEfetRegCBS": "Alíquota efetiva regular CBS (%)",
    "vTribRegCBS": "Tributo regular CBS", "gMono": "Monofásico", "vBCIBSCBS": "BC do IBS/CBS",
    # totais
    "total": "Totais", "ICMSTot": "Totais do ICMS", "vNF": "Valor total da NF-e", "vFrete": "Frete", "vSeg": "Seguro",
    "vDesc": "Desconto", "vOutro": "Outras despesas", "vST": "Valor do ICMS ST", "vFCPSTRet": "FCP ST retido",
    "vIPIDevol": "IPI devolvido", "ISSQNtot": "Totais do ISSQN", "IBSCBSTot": "Totais do IBS/CBS",
    "vNFTot": "Valor total com IBS/CBS", "dCompet": "Data de competência", "vCredPres": "Crédito presumido",
    "vCredPresCondSus": "Crédito presumido (condição suspensiva)", "vIBSMono": "IBS monofásico",
    "vCBSMono": "CBS monofásica", "vIBSMonoReten": "IBS monofásico retido", "vCBSMonoReten": "CBS monofásica retida",
    "vIBSMonoRet": "IBS monofásico retido anteriormente", "vCBSMonoRet": "CBS monofásica retida anteriormente",
    # transporte / cobrança / pagamento
    "transp": "Transporte", "modFrete": "Modalidade do frete", "transporta": "Transportadora", "xEnder": "Endereço",
    "veicTransp": "Veículo", "placa": "Placa", "RNTC": "RNTC", "reboque": "Reboque", "vol": "Volumes",
    "qVol": "Quantidade de volumes", "esp": "Espécie", "marca": "Marca", "nVol": "Numeração", "pesoL": "Peso líquido (kg)",
    "pesoB": "Peso bruto (kg)", "lacres": "Lacres", "nLacre": "Lacre",
    "cobr": "Cobrança", "fat": "Fatura", "nFat": "Número da fatura", "vOrig": "Valor original", "vLiq": "Valor líquido",
    "dup": "Duplicata", "nDup": "Número da duplicata", "dVenc": "Vencimento", "vDup": "Valor da duplicata",
    "pag": "Pagamento", "detPag": "Forma de pagamento", "indPag": "Indicador de pagamento", "tPag": "Meio de pagamento",
    "xPag": "Descrição do pagamento", "vPag": "Valor pago", "vTroco": "Troco", "card": "Cartão",
    # adicionais / outros
    "infAdic": "Informações adicionais", "infCpl": "Informações complementares", "infAdFisco": "Informações ao fisco",
    "obsCont": "Observação do contribuinte", "obsFisco": "Observação do fisco", "xCampo": "Campo", "xTexto": "Texto",
    "procRef": "Processo referenciado", "compra": "Compra", "xNEmp": "Nota de empenho", "xCont": "Contrato",
    "exporta": "Exportação", "infRespTec": "Responsável técnico", "xContato": "Contato",
    "infIntermed": "Intermediador", "idCadIntTran": "ID no intermediador",
    # protocolo
    "infProt": "Protocolo de autorização", "nProt": "Nº do protocolo", "dhRecbto": "Data/hora de autorização",
    "chNFe": "Chave de acesso", "cStat": "Status (código)", "xMotivo": "Situação", "digVal": "Digest value",
    "verAplic": "Versão do aplicativo SEFAZ", "@versao": "Versão do leiaute", "@Id": "ID", "@nItem": "Nº do item",
}

CODIGOS = {
    "tpNF": {"0": "Entrada", "1": "Saída"},
    "tpAmb": {"1": "Produção", "2": "Homologação"},
    "finNFe": {"1": "Normal", "2": "Complementar", "3": "Ajuste", "4": "Devolução/retorno", "5": "Nota de crédito",
               "6": "Nota de débito"},
    "idDest": {"1": "Operação interna", "2": "Operação interestadual", "3": "Operação com exterior"},
    "indFinal": {"0": "Normal", "1": "Consumidor final"},
    "indPres": {"0": "Não se aplica", "1": "Presencial", "2": "Internet", "3": "Teleatendimento", "4": "Entrega em domicílio",
                "5": "Presencial fora do estabelecimento", "9": "Outros"},
    "tpEmis": {"1": "Normal", "2": "Contingência FS-IA", "4": "Contingência EPEC", "5": "Contingência FS-DA",
               "6": "Contingência SVC-AN", "7": "Contingência SVC-RS", "9": "Contingência off-line NFC-e"},
    "tpImp": {"0": "Sem DANFE", "1": "Retrato", "2": "Paisagem", "3": "Simplificado", "4": "DANFE NFC-e",
              "5": "NFC-e eletrônica"},
    "procEmi": {"0": "Aplicativo do contribuinte", "1": "Avulsa pelo fisco", "2": "Avulsa no site do fisco",
                "3": "Aplicativo do fisco"},
    "CRT": {"1": "Simples Nacional", "2": "Simples Nacional — excesso de sublimite", "3": "Regime normal",
            "4": "MEI"},
    "indIEDest": {"1": "Contribuinte do ICMS", "2": "Contribuinte isento", "9": "Não contribuinte"},
    "orig": {"0": "Nacional", "1": "Estrangeira — importação direta", "2": "Estrangeira — mercado interno",
             "3": "Nacional — conteúdo de importação > 40%", "4": "Nacional — processos produtivos básicos",
             "5": "Nacional — conteúdo de importação ≤ 40%", "6": "Estrangeira — importação direta sem similar (CAMEX)",
             "7": "Estrangeira — mercado interno sem similar (CAMEX)", "8": "Nacional — conteúdo de importação > 70%"},
    "motDesICMS": {"1": "Táxi", "3": "Produtor agropecuário", "4": "Frotista/locadora", "5": "Diplomático/consular",
                   "6": "Utilitários e motocicletas da Amazônia Ocidental e ALC", "7": "SUFRAMA",
                   "8": "Venda a órgão público", "9": "Outros", "10": "Deficiente condutor",
                   "11": "Deficiente não condutor", "12": "Órgão de fomento agropecuário", "16": "Olimpíadas Rio 2016",
                   "90": "Solicitado pelo fisco"},
    "modFrete": {"0": "Por conta do remetente (CIF)", "1": "Por conta do destinatário (FOB)",
                 "2": "Por conta de terceiros", "3": "Transporte próprio do remetente",
                 "4": "Transporte próprio do destinatário", "9": "Sem frete"},
    "indPag": {"0": "À vista", "1": "A prazo"},
    "tPag": {"01": "Dinheiro", "02": "Cheque", "03": "Cartão de crédito", "04": "Cartão de débito",
             "05": "Crédito loja", "10": "Vale alimentação", "11": "Vale refeição", "12": "Vale presente",
             "13": "Vale combustível", "15": "Boleto bancário", "16": "Depósito bancário", "17": "PIX",
             "18": "Transferência bancária", "19": "Programa de fidelidade", "20": "PIX estático",
             "21": "Crédito em loja", "22": "Pagamento eletrônico não informado", "90": "Sem pagamento", "99": "Outros"},
    "indTot": {"0": "Não compõe o total", "1": "Compõe o total"},
    "modBC": {"0": "Margem de valor agregado", "1": "Pauta", "2": "Preço tabelado máximo", "3": "Valor da operação"},
}

# Campos com números que NÃO são valor em R$ apesar do prefixo "v"
_NAO_MONETARIO = {"versao", "verProc", "verAplic", "vol"}


# ------------------------------------------------------------- formatação
def _num(txt) -> Decimal | None:
    try:
        return Decimal(str(txt).strip())
    except (InvalidOperation, ValueError):
        return None


def _br(d: Decimal, casas_min: int = 2, casas_max: int = 10) -> str:
    """Decimal → "1.234,56" (mantém as casas significativas, entre casas_min e casas_max)."""
    txt = format(d, "f")
    inteiro, _, frac = txt.partition(".")
    frac = frac.rstrip("0")
    frac = (frac + "0" * casas_min)[:max(casas_min, min(len(frac), casas_max))]
    neg = inteiro.startswith("-")
    inteiro = inteiro.lstrip("-")
    inteiro = f"{int(inteiro or 0):,}".replace(",", ".")
    return ("-" if neg else "") + inteiro + ("," + frac if frac else "")


def formatar_doc(txt: str) -> str:
    d = re.sub(r"\D", "", txt or "")
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return txt or ""


def formatar_data(txt: str) -> str:
    """2026-10-20T08:12:22-03:00 → 20/10/2026 08:12:22 ; 2026-10-20 → 20/10/2026."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}:\d{2}(?::\d{2})?))?", txt or "")
    if not m:
        return txt or ""
    return f"{m[3]}/{m[2]}/{m[1]}" + (f" {m[4]}" if m[4] else "")


def formatar(tag: str, valor) -> str:
    """Valor de uma tag pronto para exibir (moeda/percentual/data/documento/código traduzido)."""
    if valor is None:
        return ""
    if not isinstance(valor, str):
        return str(valor)
    tag = tag.lstrip("@")
    if tag in CODIGOS:
        nome = CODIGOS[tag].get(valor) or CODIGOS[tag].get(valor.zfill(2))
        return f"{valor} — {nome}" if nome else valor
    if tag in ("CNPJ", "CPF", "CNPJFab", "CNPJProd"):
        return formatar_doc(valor)
    if tag == "CEP" and len(valor) == 8:
        return f"{valor[:5]}-{valor[5:]}"
    if tag.startswith(("dh", "dVenc", "dCompet", "dFab", "dVal", "dEmi", "dDI", "dDesemb")):
        return formatar_data(valor)
    n = _num(valor)
    if n is not None and re.fullmatch(r"-?\d+\.\d+", valor.strip()):
        if tag.startswith("v") and tag not in _NAO_MONETARIO:
            return _br(n)
        if tag.startswith("p"):
            return _br(n, 2, 4) + " %"
        if tag.startswith(("q", "peso")):
            return _br(n, 0, 4)
    return valor


# Ordem do leiaute oficial (o XML do consultadanfe.com vem com as tags fora de ordem)
ORDEM_LEIAUTE = ["@versao", "@Id", "ide", "emit", "avulsa", "dest", "retirada", "entrega", "autXML", "det", "total",
                 "transp", "cobr", "pag", "infIntermed", "infAdic", "exporta", "compra", "cana", "infRespTec",
                 "nItem", "@nItem", "prod", "imposto", "impostoDevol", "infAdProd", "vItem"]


def ordenar(chaves) -> list:
    """Chaves de um grupo na ordem do leiaute; as desconhecidas mantêm a ordem original, no fim."""
    pos = {k: i for i, k in enumerate(ORDEM_LEIAUTE)}
    return sorted(chaves, key=lambda k: pos.get(k, len(pos)))


def rotulo(tag: str) -> str:
    return ROTULOS.get(tag, tag)


# ---------------------------------------------------------------- leitura
def _sem_ns(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _para_dict(el):
    """Elemento → dict (atributos como "@nome"; tags repetidas viram lista; folha → texto)."""
    filhos = list(el)
    if not filhos and not el.attrib:
        return (el.text or "").strip()
    d = {f"@{k}": v for k, v in el.attrib.items()}
    for f in filhos:
        t = _sem_ns(f.tag)
        v = _para_dict(f)
        if t in d:
            if not isinstance(d[t], list):
                d[t] = [d[t]]
            d[t].append(v)
        else:
            d[t] = v
    if not filhos and (el.text or "").strip():
        d["#texto"] = el.text.strip()
    return d


def _lista(v) -> list:
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


def _g(d, caminho: str, padrao=""):
    """Busca por caminho "a/b/c"; "*" entra no único grupo filho (ex.: ICMS/* → ICMS00)."""
    atual = d
    for parte in caminho.split("/"):
        if isinstance(atual, list):
            atual = atual[0] if atual else None
        if not isinstance(atual, dict):
            return padrao
        if parte == "*":
            grupos = [v for k, v in atual.items() if not k.startswith("@") and isinstance(v, dict)]
            atual = grupos[0] if grupos else None
        else:
            atual = atual.get(parte)
        if atual is None:
            return padrao
    return atual


def _grupo_nome(d, caminho: str) -> str:
    """Nome do grupo filho único (ex.: "ICMS40")."""
    g = _g(d, caminho, None)
    if isinstance(g, dict):
        for k, v in g.items():
            if not k.startswith("@") and isinstance(v, dict):
                return k
    return ""


def ler(fonte: str | bytes | Path) -> dict:
    """Lê o XML (caminho, texto ou bytes) e devolve todos os campos + resumo + itens."""
    if isinstance(fonte, Path) or (isinstance(fonte, str) and not fonte.lstrip().startswith("<")):
        raiz = ET.parse(str(fonte)).getroot()
    else:
        raiz = ET.fromstring(fonte if isinstance(fonte, bytes) else fonte.encode("utf-8"))
    inf = next((e for e in raiz.iter() if _sem_ns(e.tag) == "infNFe"), None)
    if inf is None:
        raise ValueError("O arquivo não é uma NF-e (infNFe não encontrado).")
    prot = next((e for e in raiz.iter() if _sem_ns(e.tag) == "infProt"), None)
    arvore = _para_dict(inf)
    protocolo = _para_dict(prot) if prot is not None else {}
    chave = re.sub(r"\D", "", arvore.get("@Id", "")) or (protocolo.get("chNFe", "") if isinstance(protocolo, dict) else "")
    return {
        "versao_leitor": VERSAO_LEITOR,
        "chave": chave,
        "versao": arvore.get("@versao", "") or raiz.attrib.get("versao", ""),
        "arvore": arvore,
        "protocolo": protocolo if isinstance(protocolo, dict) else {},
        "resumo": resumo(arvore, protocolo if isinstance(protocolo, dict) else {}),
        "itens": itens(arvore),
    }


# ------------------------------------------------------------------ resumo
def _endereco(e: dict) -> str:
    if not isinstance(e, dict):
        return ""
    rua = ", ".join(x for x in (e.get("xLgr", ""), e.get("nro", "")) if x)
    partes = [rua, e.get("xCpl", ""), e.get("xBairro", ""),
              " / ".join(x for x in (e.get("xMun", ""), e.get("UF", "")) if x), formatar("CEP", e.get("CEP", ""))]
    return " — ".join(p for p in partes if p)


def _pessoa(p: dict, end_tag: str) -> list[tuple[str, str]]:
    if not isinstance(p, dict):
        return []
    doc_tag = "CNPJ" if p.get("CNPJ") else "CPF"
    linhas = [("Razão social / nome", p.get("xNome", "")), ("Nome fantasia", p.get("xFant", "")),
              (doc_tag, formatar(doc_tag, p.get(doc_tag, ""))), ("Inscrição estadual", p.get("IE", "")),
              ("Inscrição SUFRAMA", p.get("ISUF", "")), ("Regime tributário", formatar("CRT", p.get("CRT", ""))),
              ("Indicador da IE", formatar("indIEDest", p.get("indIEDest", ""))),
              ("Endereço", _endereco(p.get(end_tag, {}))), ("Telefone", _g(p, f"{end_tag}/fone")),
              ("E-mail", p.get("email", ""))]
    return [(k, v) for k, v in linhas if v]


def resumo(a: dict, prot: dict) -> dict:
    """Seções [(rótulo, valor formatado)] para exibir no painel."""
    ide, tot = a.get("ide", {}), _g(a, "total/ICMSTot", {})
    secoes = {}
    secoes["Identificação"] = [(k, v) for k, v in [
        ("Número / série", f"{ide.get('nNF', '')} / {ide.get('serie', '')}"),
        ("Modelo", ide.get("mod", "")),
        ("Emissão", formatar("dhEmi", ide.get("dhEmi", ""))),
        ("Saída/entrada", formatar("dhSaiEnt", ide.get("dhSaiEnt", ""))),
        ("Natureza da operação", ide.get("natOp", "")),
        ("Tipo", formatar("tpNF", ide.get("tpNF", ""))),
        ("Finalidade", formatar("finNFe", ide.get("finNFe", ""))),
        ("Destino", formatar("idDest", ide.get("idDest", ""))),
        ("Consumidor final", formatar("indFinal", ide.get("indFinal", ""))),
        ("Pedido de compra", _g(a, "compra/xPed")),
        ("Ambiente", formatar("tpAmb", ide.get("tpAmb", ""))),
    ] if v and v != " / "]
    secoes["Protocolo"] = [(k, v) for k, v in [
        ("Situação", f"{prot.get('cStat', '')} — {prot.get('xMotivo', '')}" if prot.get("cStat") else ""),
        ("Protocolo", prot.get("nProt", "")),
        ("Autorizada em", formatar("dhRecbto", prot.get("dhRecbto", ""))),
    ] if v]
    secoes["Emitente"] = _pessoa(a.get("emit", {}), "enderEmit")
    secoes["Destinatário"] = _pessoa(a.get("dest", {}), "enderDest")

    campos_tot = ["vProd", "vDesc", "vFrete", "vSeg", "vOutro", "vBC", "vICMS", "vICMSDeson", "vBCST", "vST",
                  "vFCP", "vFCPST", "vII", "vIPI", "vIPIDevol", "vPIS", "vCOFINS", "vTotTrib", "vNF"]
    sempre = {"vProd", "vBC", "vICMS", "vNF"}          # os demais só aparecem quando diferentes de zero
    secoes["Totais"] = [(rotulo(t), formatar(t, tot.get(t, ""))) for t in campos_tot
                        if tot.get(t) not in (None, "") and (t in sempre or (_num(tot[t]) or 0) != 0)]
    ibs = _g(a, "total/IBSCBSTot", {})
    if isinstance(ibs, dict) and ibs:
        linhas = [("BC do IBS/CBS", formatar("vBCIBSCBS", ibs.get("vBCIBSCBS", "")))]
        linhas += [(rotulo(t), formatar(t, _g(ibs, c))) for t, c in
                   [("vIBS", "gIBS/vIBS"), ("vIBSUF", "gIBS/gIBSUF/vIBSUF"), ("vIBSMun", "gIBS/gIBSMun/vIBSMun"),
                    ("vCBS", "gCBS/vCBS")] if _g(ibs, c)]
        if a.get("total", {}).get("vNFTot"):
            linhas.append(("Valor total com IBS/CBS", formatar("vNFTot", a["total"]["vNFTot"])))
        secoes["IBS / CBS (Reforma Tributária)"] = [(k, v) for k, v in linhas if v]

    tr = a.get("transp", {}) or {}
    linhas = [("Modalidade do frete", formatar("modFrete", tr.get("modFrete", "")))]
    t = tr.get("transporta", {}) or {}
    if isinstance(t, dict) and t:
        doc_tag = "CNPJ" if t.get("CNPJ") else "CPF"
        linhas += [("Transportadora", t.get("xNome", "")), (doc_tag, formatar(doc_tag, t.get(doc_tag, ""))),
                   ("IE da transportadora", t.get("IE", "")),
                   ("Endereço da transportadora",
                    " — ".join(x for x in (t.get("xEnder", ""), " / ".join(y for y in (t.get("xMun", ""), t.get("UF", "")) if y)) if x))]
    v = tr.get("veicTransp", {})
    if isinstance(v, dict) and v:
        linhas.append(("Veículo", " / ".join(x for x in (v.get("placa", ""), v.get("UF", ""), v.get("RNTC", "")) if x)))
    for i, vol in enumerate(_lista(tr.get("vol")), 1):
        if isinstance(vol, dict):
            desc = ", ".join(f"{rotulo(k).lower()}: {formatar(k, vol[k])}" for k in ("qVol", "esp", "marca", "nVol", "pesoL", "pesoB")
                             if vol.get(k))
            linhas.append((f"Volume {i}", desc))
    secoes["Transporte"] = [(k, v) for k, v in linhas if v]

    cobr = a.get("cobr", {}) or {}
    linhas = []
    fat = cobr.get("fat", {}) if isinstance(cobr, dict) else {}
    if isinstance(fat, dict) and fat:
        linhas.append(("Fatura", " · ".join(f"{rotulo(k)}: {formatar(k, fat[k])}" for k in ("nFat", "vOrig", "vDesc", "vLiq") if fat.get(k))))
    for d in _lista(cobr.get("dup") if isinstance(cobr, dict) else None):
        if isinstance(d, dict):
            linhas.append((f"Duplicata {d.get('nDup', '')}", f"vence {formatar('dVenc', d.get('dVenc', ''))} · R$ {formatar('vDup', d.get('vDup', ''))}"))
    for p in _lista(_g(a, "pag/detPag", None)):
        if isinstance(p, dict):
            linhas.append(("Pagamento", " · ".join(x for x in (formatar("tPag", p.get("tPag", "")),
                                                               formatar("indPag", p.get("indPag", "")),
                                                               f"R$ {formatar('vPag', p.get('vPag', ''))}" if p.get("vPag") else "") if x)))
    secoes["Cobrança e pagamento"] = [(k, v) for k, v in linhas if v]

    ad = a.get("infAdic", {}) or {}
    linhas = [("Informações complementares", ad.get("infCpl", "") if isinstance(ad, dict) else ""),
              ("Informações ao fisco", ad.get("infAdFisco", "") if isinstance(ad, dict) else "")]
    for o in _lista(ad.get("obsCont") if isinstance(ad, dict) else None):
        if isinstance(o, dict):
            linhas.append((o.get("@xCampo", "Observação"), o.get("xTexto", "")))
    secoes["Informações adicionais"] = [(k, v) for k, v in linhas if v]
    return {k: v for k, v in secoes.items() if v}


# ------------------------------------------------------------------- itens
# (coluna, caminho dentro do <det>)
COLUNAS_ITENS = [
    ("Item", "@nItem|nItem"), ("Código", "prod/cProd"), ("Descrição", "prod/xProd"), ("NCM", "prod/NCM"),
    ("CEST", "prod/CEST"), ("CFOP", "prod/CFOP"), ("Un.", "prod/uCom"), ("Qtd.", "prod/qCom"),
    ("Valor unit.", "prod/vUnCom"), ("Valor produto", "prod/vProd"), ("Desconto", "prod/vDesc"),
    ("Frete", "prod/vFrete"), ("Origem", "imposto/ICMS/*/orig"), ("Grupo ICMS", "#grupoICMS"),
    ("CST/CSOSN ICMS", "imposto/ICMS/*/CST|imposto/ICMS/*/CSOSN"), ("BC ICMS", "imposto/ICMS/*/vBC"),
    ("Alíq. ICMS", "imposto/ICMS/*/pICMS"), ("Valor ICMS", "imposto/ICMS/*/vICMS"),
    ("ICMS desonerado", "imposto/ICMS/*/vICMSDeson"), ("Motivo desoneração", "imposto/ICMS/*/motDesICMS"),
    ("BC ICMS ST", "imposto/ICMS/*/vBCST"), ("Valor ICMS ST", "imposto/ICMS/*/vICMSST"),
    ("Benefício fiscal", "prod/cBenef"), ("CST IPI", "imposto/IPI/*/CST"), ("Alíq. IPI", "imposto/IPI/*/pIPI"),
    ("Valor IPI", "imposto/IPI/*/vIPI"), ("CST PIS", "imposto/PIS/*/CST"), ("Valor PIS", "imposto/PIS/*/vPIS"),
    ("CST COFINS", "imposto/COFINS/*/CST"), ("Valor COFINS", "imposto/COFINS/*/vCOFINS"),
    ("CST IBS/CBS", "imposto/IBSCBS/CST"), ("Class. trib.", "imposto/IBSCBS/cClassTrib"),
    ("Valor IBS", "imposto/IBSCBS/gIBSCBS/vIBS"), ("Valor CBS", "imposto/IBSCBS/gIBSCBS/gCBS/vCBS"),
    ("Pedido", "prod/xPed"), ("Item do pedido", "prod/nItemPed"), ("Inf. adicionais", "infAdProd"),
]


def itens(a: dict) -> list[dict]:
    """Uma linha por item: {coluna: valor formatado} + "_bruto" com os valores do XML."""
    linhas = []
    for det in _lista(a.get("det")):
        if not isinstance(det, dict):
            continue
        bruto, fmt = {}, {}
        for col, caminhos in COLUNAS_ITENS:
            valor = ""
            for c in caminhos.split("|"):
                if c == "#grupoICMS":
                    valor = _grupo_nome(det, "imposto/ICMS")
                elif c.startswith("@") or "/" not in c:
                    valor = det.get(c, "")
                else:
                    valor = _g(det, c)
                if valor:
                    break
            valor = valor if isinstance(valor, str) else ""
            tag = caminhos.split("|")[0].rsplit("/", 1)[-1]
            bruto[col] = valor
            fmt[col] = formatar(tag, valor)
        fmt["_bruto"] = bruto
        linhas.append(fmt)
    return linhas


# ------------------------------------------------------- todos os campos
def todos_os_campos(no, caminho: str = "") -> list[tuple[str, str, str, str]]:
    """Lista plana (caminho, tag, rótulo, valor formatado) de cada campo — para busca/exportação."""
    saida = []
    if isinstance(no, dict):
        for k, v in no.items():
            if k == "#texto":
                continue
            for i, item in enumerate(_lista(v) if isinstance(v, list) else [v], 1):
                sub = f"{caminho}/{k}" + (f"[{i}]" if isinstance(v, list) else "")
                if isinstance(item, (dict, list)):
                    saida += todos_os_campos(item, sub)
                else:
                    saida.append((sub.lstrip("/"), k, rotulo(k), formatar(k, item)))
    return saida
