"""
xml_downloader.py — baixa o XML das NF-e no consultadanfe.com ("Envio em Lote") e guarda
na pasta da empresa: dados/empresas/<inscrição>/XML/<chave>.xml

Adaptado do script de download das NF-e vinculadas aos MDF-e:
  1. Abre o "Envio em Lote" e cola as chaves em lotes de 20
  2. Clica em "Processar", espera e clica em "Baixar todos"
  3. Extrai os ZIP, identifica a chave de cada XML (nome do arquivo ou <chNFe>/Id="NFe…")
  4. Move o XML para a pasta da empresa e registra a data/hora do download
Arquivos que não são XML (DANFE em PDF etc.) são descartados.
Só são consultadas as chaves cujo XML ainda não está na pasta.
"""
from __future__ import annotations

import os
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Callable

from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

import storage as st
from simnac_scraper import Cancelado, carregar_config, criar_driver

URL = "https://consultadanfe.com/"
TAMANHO_LOTE = 20
EXT_PARCIAL = (".crdownload", ".tmp", ".partial")
RE_CHAVE44 = re.compile(r"(?<!\d)(\d{44})(?!\d)")

# Cada elemento tem uma lista de localizadores, testados em ordem (os de texto primeiro,
# porque o popup não fica sempre na mesma posição do HTML; os XPaths absolutos são reserva).
_T = "translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')"
XPATH = {
    "btn_envio_lote": [
        f"//button[contains({_T},'envio em lote')]",
        "/html/body/div/div/main/section[1]/div[2]/div/div[1]/div[2]/button",
    ],
    "aba_chaves": [
        f"//button[contains({_T},'chaves de acesso')]",
    ],
    "cookies_aceitar": [
        f"//button[contains({_T},'aceitar') or contains({_T},'aceito') or contains({_T},'concordo') "
        f"or contains({_T},'entendi') or contains({_T},'accept')]",
        f"//a[contains({_T},'aceitar') or contains({_T},'aceito') or contains({_T},'concordo')]",
    ],
    "btn_processar": [
        f"//button[starts-with({_T},'processar')]",
        f"//button[contains({_T},'processar')]",
        "/html/body/div[2]/div[2]/div/div[3]/button[2]",
    ],
    "btn_baixar_todos": [
        f"//button[contains({_T},'baixar todos') or contains({_T},'baixar tudo')]",
        "/html/body/div[2]/div[2]/div/div[2]/div[3]/div[1]/div[1]/button",
    ],
    "btn_fechar": [
        "//*[@role='dialog']//button[@aria-label='Close' or @aria-label='Fechar' or @aria-label='close']",
        "//*[@role='dialog']//button[.//*[name()='svg']][normalize-space(.)='']",
        "/html/body/div[2]/div[2]/button",
    ],
}

# Acha a caixa de chaves DENTRO do popup: sobe a partir do botão "Processar" até o bloco que
# contém uma textarea e confere (elementFromPoint) que ela está na frente da tela.
_JS_TEXTAREA_POPUP = r"""
const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
const btn = [...document.querySelectorAll('button')]
    .find(b => /^\s*processar/i.test(b.innerText || '') && vis(b));
if (!btn) return null;
let el = btn;
while ((el = el.parentElement)) {
    const alvo = [...el.querySelectorAll('textarea, [contenteditable="true"]')].find(t => {
        if (!vis(t)) return false;
        const r = t.getBoundingClientRect();
        const topo = document.elementFromPoint(r.left + r.width / 2, r.top + Math.min(20, r.height / 2));
        return topo && (topo === t || t.contains(topo));
    });
    if (alvo) return alvo;
}
return null;
"""

_JS_PREENCHER = r"""
const t = arguments[0], valor = arguments[1];
t.focus();
if (t.tagName === 'TEXTAREA') {
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    setter.call(t, valor);
} else {
    t.innerText = valor;
}
t.dispatchEvent(new Event('input', { bubbles: true }));
t.dispatchEvent(new Event('change', { bubbles: true }));
"""


class ErroDownloadXML(Exception):
    pass


# ----------------------------------------------------------- identificar chave
def _chave_em(texto: str, alvo: set[str]) -> str | None:
    texto = re.sub(r"(?<=\d)[ .]+(?=\d)", "", texto)   # "1426 1004 ..." → "14261004..."
    achadas = RE_CHAVE44.findall(texto)
    return next((c for c in achadas if c in alvo), None) or next((c for c in achadas if c[20:22] == "55"), None)


def chave_do_xml(caminho: Path, alvo: set[str]) -> str | None:
    chave = _chave_em(caminho.name, alvo)
    if chave:
        return chave
    try:
        xml = caminho.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    m = re.search(r"<chNFe>(\d{44})</chNFe>", xml) or re.search(r'Id="NFe(\d{44})"', xml)
    return m.group(1) if m else _chave_em(xml, alvo)


def _extrair_zips(pasta: Path, log) -> None:
    achou = True
    while achou:
        achou = False
        for z in list(pasta.rglob("*.zip")):
            try:
                with zipfile.ZipFile(z) as arq:
                    arq.extractall(z.with_suffix(""))
                z.unlink()
                achou = True
            except zipfile.BadZipFile:
                log(f"   ⚠ ZIP inválido: {z.name}")
                z.unlink(missing_ok=True)


# --------------------------------------------------------------------- robô
class BaixadorXML:
    def __init__(self, log: Callable[[str], None] = print, cancelado: Callable[[], bool] = lambda: False,
                 headless: bool | None = None):
        self.log = log
        self.cancelado = cancelado
        self.headless = headless
        cfg = carregar_config()
        self.timeout_processamento = int(cfg.get("timeout_xml_lote_seg", 300))
        self.timeout_download = int(cfg.get("timeout_xml_download_seg", 240))
        self.driver = None
        self.pasta_temp: Path | None = None

    # ------------------------------------------------------------ utilidades
    def _checar_cancelamento(self):
        if self.cancelado():
            raise Cancelado("Download dos XML cancelado pelo usuário.")

    def _achar(self, chave: str, timeout: float = 20, visivel: bool = True):
        fim = time.time() + timeout
        while True:
            for xp in XPATH[chave]:
                try:
                    for el in self.driver.find_elements(By.XPATH, xp):
                        if not visivel or el.is_displayed():
                            return el
                except Exception:
                    pass
            if time.time() >= fim:
                raise TimeoutError(f"Elemento '{chave}' não encontrado no consultadanfe.com.")
            time.sleep(0.5)

    def _clicar(self, chave: str, timeout: float = 20):
        el = self._achar(chave, timeout)
        self.driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
        time.sleep(0.3)
        try:
            el.click()
        except Exception:
            self.driver.execute_script("arguments[0].click();", el)
        return el

    def _fechar_cookies(self):
        try:
            el = self._achar("cookies_aceitar", timeout=0)
            self.driver.execute_script("arguments[0].click();", el)
            time.sleep(1)
        except Exception:
            pass

    def _textarea_popup(self, timeout: float = 10):
        fim = time.time() + timeout
        while time.time() < fim:
            ta = self.driver.execute_script(_JS_TEXTAREA_POPUP)
            if ta:
                return ta
            time.sleep(0.5)
        raise TimeoutError("Caixa de chaves do Envio em Lote não encontrada.")

    def _limpar_temp(self):
        shutil.rmtree(self.pasta_temp, ignore_errors=True)
        self.pasta_temp.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- etapas
    def _iniciar(self, pasta_temp: Path):
        self.pasta_temp = pasta_temp
        self._limpar_temp()
        self.driver = criar_driver(headless=self.headless, pasta_download=str(pasta_temp))
        self.driver.get(URL)
        time.sleep(4)

    def _abrir_envio_lote(self):
        for tentativa in range(3):
            self._checar_cancelamento()
            self._fechar_cookies()
            try:
                btn = self._achar("btn_envio_lote", timeout=15)
                self.driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
                time.sleep(0.5)
                if tentativa == 0:   # 1ª tentativa: clique "real"; depois, via JavaScript
                    try:
                        ActionChains(self.driver).move_to_element(btn).pause(0.3).click().perform()
                    except Exception:
                        self.driver.execute_script("arguments[0].click();", btn)
                else:
                    self.driver.execute_script("arguments[0].click();", btn)
                self._achar("btn_processar", timeout=10)   # só está aberto quando "Processar" aparece
                try:
                    aba = self._achar("aba_chaves", timeout=2)
                    self.driver.execute_script("arguments[0].click();", aba)
                    time.sleep(0.5)
                except Exception:
                    pass
                self._textarea_popup(timeout=5)
                time.sleep(0.8)   # animação do popup
                return
            except Exception as e:
                self.log(f"   ⚠ Envio em Lote não abriu (tentativa {tentativa + 1}): {e}")
                if tentativa < 2:
                    self.driver.get(URL)
                    time.sleep(4)
        raise ErroDownloadXML("Não foi possível abrir o Envio em Lote do consultadanfe.com.")

    def _colar_chaves(self, chaves: list[str]):
        ta = self._textarea_popup()
        texto = "\n".join(chaves)
        self.driver.execute_script(_JS_PREENCHER, ta, texto)   # preenche sem clicar (não fecha o popup)
        time.sleep(1)
        btn = self._achar("btn_processar", timeout=5)
        if str(len(chaves)) not in btn.text:                    # 2ª forma: digitando
            self.driver.execute_script("arguments[0].focus();", ta)
            ta.send_keys(Keys.CONTROL, "a")
            ta.send_keys(Keys.DELETE)
            ta.send_keys(texto)
            time.sleep(1)
        try:
            btn = self._achar("btn_processar", timeout=5)
        except TimeoutError:
            raise ErroDownloadXML("O popup fechou ao colar as chaves.")
        if str(len(chaves)) not in btn.text:                    # botão mostra "Processar 20 chaves"
            raise ErroDownloadXML(f"Chaves não reconhecidas pelo site — botão mostra '{btn.text.strip()}'.")

    def _aguardar_processamento(self):
        inicio = time.time()
        while time.time() - inicio < self.timeout_processamento:
            self._checar_cancelamento()
            try:
                btn = self._achar("btn_baixar_todos", timeout=0)
                if btn.is_enabled() and "process" not in btn.text.lower():
                    time.sleep(2)
                    return
            except Exception:
                pass
            time.sleep(2)
        raise ErroDownloadXML(f"o site não terminou de processar o lote em {self.timeout_processamento}s")

    def _aguardar_downloads(self) -> int:
        inicio, ultimo, estavel_desde = time.time(), -1, time.time()
        while time.time() - inicio < self.timeout_download:
            self._checar_cancelamento()
            arqs = [a for a in os.listdir(self.pasta_temp) if (self.pasta_temp / a).is_file()]
            parciais = [a for a in arqs if a.lower().endswith(EXT_PARCIAL)]
            completos = len(arqs) - len(parciais)
            if completos != ultimo or parciais:
                ultimo, estavel_desde = completos, time.time()
            elif completos > 0 and time.time() - estavel_desde >= 6:
                return completos
            time.sleep(1)
        return len([a for a in os.listdir(self.pasta_temp) if not a.lower().endswith(EXT_PARCIAL)])

    def _fechar_modal(self):
        try:
            el = self._achar("btn_fechar", timeout=5)
            self.driver.execute_script("arguments[0].click();", el)
        except Exception:
            try:
                self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
            except Exception:
                pass
        time.sleep(1.5)

    def _organizar(self, empresa: dict, alvo: set[str]) -> set[str]:
        """Move cada XML baixado para dados/empresas/<inscrição>/XML/<chave>.xml."""
        _extrair_zips(self.pasta_temp, self.log)
        destino = st.pasta_xml(empresa)
        salvas = set()
        for f in self.pasta_temp.rglob("*"):
            if not f.is_file() or f.suffix.lower() != ".xml":
                continue
            chave = chave_do_xml(f, alvo)
            if not chave or chave not in alvo:
                continue
            final = destino / f"{chave}.xml"
            shutil.move(str(f), final)
            st.registrar_xml(empresa, chave, final)
            salvas.add(chave)
        return salvas

    # ------------------------------------------------------------------ fluxo
    def baixar(self, empresa: dict, chaves: list[str]) -> tuple[set[str], list[str]]:
        """Baixa os XML das chaves informadas. Retorna (chaves salvas, chaves que faltaram)."""
        chaves = [c for c in dict.fromkeys(st.so_digitos(c) for c in chaves) if len(c) == 44]
        if not chaves:
            return set(), []
        lotes = [chaves[i:i + TAMANHO_LOTE] for i in range(0, len(chaves), TAMANHO_LOTE)]
        self.log(f"Baixando XML de {len(chaves)} NF-e no consultadanfe.com ({len(lotes)} lote(s))…")
        salvas: set[str] = set()
        try:
            self._iniciar(st.pasta_empresa(empresa) / "_temp_download_xml")
            for n, lote in enumerate(lotes, 1):
                self._checar_cancelamento()
                self._limpar_temp()
                try:
                    self._abrir_envio_lote()
                    self._colar_chaves(lote)
                    self._clicar("btn_processar")
                    self._aguardar_processamento()
                    self._clicar("btn_baixar_todos")
                    self._aguardar_downloads()
                    ok = self._organizar(empresa, set(lote))
                    salvas |= ok
                    self.log(f"   Lote {n}/{len(lotes)}: {len(ok)}/{len(lote)} XML salvos")
                except Cancelado:
                    raise
                except Exception as e:
                    self.log(f"   ⚠ Lote {n}/{len(lotes)} com erro: {str(e).splitlines()[0] if str(e) else e}")
                    self.driver.get(URL)
                    time.sleep(4)
                finally:
                    self._fechar_modal()
        finally:
            self.fechar()
        faltando = [c for c in chaves if c not in salvas]
        return salvas, faltando

    def fechar(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None
        if self.pasta_temp:
            shutil.rmtree(self.pasta_temp, ignore_errors=True)
