"""
materiais.py — cadastro de materiais: identifica os itens do XML e define a finalidade da entrada de cada um.

Exemplos (padrão):
  • Gás natural                -> Uso e consumo
  • Equipamentos de tecnologia -> Uso e consumo; acima de R$ 1.200,00 (valor unitário) -> Ativo imobilizado

Cada material identifica o item por NCM (prefixos), palavras na descrição e/ou código do produto. A finalidade do
material vale para o item no mapa dos incentivos (regras.py) — acima da finalidade da empresa e abaixo de uma
finalidade escolhida manualmente na nota. Gravado em dados/materiais.json (aba "Materiais"); sem Qt.
"""
from __future__ import annotations

import copy
import json
import re
import uuid
from pathlib import Path

import storage as st

ARQ_MATERIAIS = st.DADOS / "materiais.json"
FINALIDADES = ["Comercialização", "Industrialização", "Uso e consumo", "Ativo imobilizado"]
BASES_VALOR = {"unitario": "valor unitário", "total": "valor total do item"}
CRITERIOS = {"qualquer": "Basta um critério", "todos": "Todos os critérios preenchidos"}


def novo_id() -> str:
    return "m_" + uuid.uuid4().hex[:8]


def _material(mid, nome, ncm="", palavras="", codigos="", finalidade="Uso e consumo", limite="", acima="",
              base="unitario", obs="", criterio="qualquer"):
    return {"id": mid, "nome": nome, "ativo": True, "ncm": ncm, "palavras": palavras, "codigos": codigos,
            "criterio": criterio, "finalidade": finalidade, "valor_limite": limite, "finalidade_acima": acima,
            "base_valor": base, "obs": obs, "padrao": True}


def padrao() -> list[dict]:
    return [
        _material("gas_natural", "Gás natural", ncm="2711.11, 2711.21", palavras="GAS NATURAL",
                  finalidade="Uso e consumo", obs="Combustível da geração (GNL/GN)."),
        _material("equip_tecnologia", "Equipamentos de tecnologia",
                  ncm="8471, 8473.30, 8443.31, 8443.32, 8517.13, 8517.14, 8517.62, 8528.52, 8504.40, 8523.51",
                  palavras="NOTEBOOK, COMPUTADOR, SERVIDOR, MONITOR, IMPRESSORA, ROTEADOR, SWITCH, NOBREAK",
                  finalidade="Uso e consumo", limite="1.200,00", acima="Ativo imobilizado", base="unitario",
                  obs="Até R$ 1.200,00 por unidade pode ir para despesa (art. 313 do RIR/2018); acima, ativo."),
    ]


# ============================================================ carregar/salvar
_cache = {"mtime": None, "dados": None}
_versao_memoria = [0]


def _completar(lista) -> list[dict]:
    if not isinstance(lista, list):
        return padrao()
    saida = []
    for m in lista:
        if not isinstance(m, dict):
            continue
        base = _material(m.get("id") or novo_id(), m.get("nome") or "Material sem nome")
        base["padrao"] = False
        base.update({k: v for k, v in m.items() if k in base})
        saida.append(base)
    return saida


def carregar() -> list[dict]:
    mtime = ARQ_MATERIAIS.stat().st_mtime if ARQ_MATERIAIS.is_file() else None
    if _cache["dados"] is None or _cache["mtime"] != mtime:
        if mtime is None:
            dados = padrao()
        else:
            try:
                bruto = json.loads(ARQ_MATERIAIS.read_text(encoding="utf-8"))
                dados = _completar(bruto.get("materiais") if isinstance(bruto, dict) else bruto)
            except (OSError, json.JSONDecodeError):
                dados = padrao()
        _cache.update(mtime=mtime, dados=dados)
    return _cache["dados"]


def salvar(lista: list[dict]) -> None:
    st._gravar_json(ARQ_MATERIAIS, {"materiais": _completar(copy.deepcopy(lista))})
    _cache["dados"] = None
    _versao_memoria[0] += 1


def exportar(lista: list[dict], caminho: str | Path) -> None:
    Path(caminho).write_text(json.dumps({"materiais": _completar(copy.deepcopy(lista))}, ensure_ascii=False,
                                        indent=2), encoding="utf-8")


def importar(caminho: str | Path) -> list[dict]:
    bruto = json.loads(Path(caminho).read_text(encoding="utf-8"))
    lista = bruto.get("materiais") if isinstance(bruto, dict) else bruto
    if not isinstance(lista, list):
        raise ValueError("O arquivo não tem materiais do Liberação de PIN.")
    return _completar(lista)


def versao() -> tuple:
    return (_cache["mtime"], _versao_memoria[0])


# ================================================================ utilidades
def _norm(s) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().casefold()


def _lista(txt) -> list[str]:
    return [p.strip() for p in re.split(r"[;,\n]", str(txt or "")) if p.strip()]


def numero(v) -> float | None:
    s = str(v or "").strip().replace("R$", "").replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def moeda(v: float | None) -> str:
    if v is None:
        return ""
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def validar(m: dict) -> list[str]:
    erros = []
    if not str(m.get("nome", "")).strip():
        erros.append("Dê um nome ao material.")
    if not any(_lista(m.get(k)) for k in ("ncm", "palavras", "codigos")):
        erros.append("Preencha pelo menos um critério: NCM, palavras na descrição ou código do produto.")
    if m.get("finalidade") not in FINALIDADES:
        erros.append("Escolha a finalidade.")
    if str(m.get("valor_limite", "")).strip():
        if numero(m.get("valor_limite")) is None:
            erros.append(f"“{m.get('valor_limite')}” não é um valor válido (ex.: 1.200,00).")
        if m.get("finalidade_acima") not in FINALIDADES:
            erros.append("Escolha a finalidade para os itens acima do valor.")
    for p in _lista(m.get("ncm")):
        if not st.so_digitos(p):
            erros.append(f"NCM “{p}” não tem números.")
    return erros


def descrever_criterios(m: dict) -> str:
    partes = []
    if _lista(m.get("ncm")):
        partes.append("NCM " + ", ".join(_lista(m.get("ncm"))))
    if _lista(m.get("palavras")):
        partes.append("descrição com " + ", ".join(f"“{p}”" for p in _lista(m.get("palavras"))))
    if _lista(m.get("codigos")):
        partes.append("código " + ", ".join(_lista(m.get("codigos"))))
    junta = " e " if m.get("criterio") == "todos" else " ou "
    return junta.join(partes)


def descrever_valor(m: dict) -> str:
    lim = numero(m.get("valor_limite"))
    if lim is None or m.get("finalidade_acima") not in FINALIDADES:
        return ""
    return f"acima de {moeda(lim)} ({BASES_VALOR.get(m.get('base_valor'), 'valor unitário')}) → {m['finalidade_acima']}"


# ============================================================== classificar
def _casa(m: dict, ncm: str, xprod: str, cprod: str) -> bool:
    ncm_d, desc, cod = st.so_digitos(ncm), _norm(xprod), _norm(cprod)
    testes = []
    pref = [st.so_digitos(p) for p in _lista(m.get("ncm")) if st.so_digitos(p)]
    if pref:
        testes.append(bool(ncm_d) and any(ncm_d.startswith(p) for p in pref))
    pal = [_norm(p) for p in _lista(m.get("palavras"))]
    if pal:
        testes.append(any(p and p in desc for p in pal))
    cods = [_norm(c) for c in _lista(m.get("codigos"))]
    if cods:
        testes.append(bool(cod) and cod in cods)
    if not testes:
        return False
    return all(testes) if m.get("criterio") == "todos" else any(testes)


def classificar(ncm: str, xprod: str, cprod: str, v_unit, v_total, lista: list[dict] | None = None) -> dict | None:
    """Primeiro material ativo (na ordem do cadastro) que identifica o item. Devolve
    {"material", "id", "finalidade", "motivo"} ou None."""
    for m in (carregar() if lista is None else lista):
        if not m.get("ativo", True) or not _casa(m, ncm, xprod, cprod):
            continue
        fin, motivo = m.get("finalidade"), ""
        lim = numero(m.get("valor_limite"))
        if lim is not None and m.get("finalidade_acima") in FINALIDADES:
            base = m.get("base_valor", "unitario")
            v = numero(v_unit if base == "unitario" else v_total)
            if v is not None and v > lim:
                fin = m["finalidade_acima"]
                motivo = f"{BASES_VALOR.get(base)} {moeda(v)} acima de {moeda(lim)}"
            elif v is not None:
                motivo = f"{BASES_VALOR.get(base)} {moeda(v)} até {moeda(lim)}"
        return {"material": m.get("nome", ""), "id": m.get("id"), "finalidade": fin, "motivo": motivo}
    return None
