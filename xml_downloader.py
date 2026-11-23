"""
xml_downloader.py — baixa o XML das NF-e no consultadanfe.com ("Envio em Lote") e guarda
na pasta da empresa: dados/empresas/<inscrição>/XML/<chave>.xml

Adaptado do script de download das NF-e vinculadas aos MDF-e:
  1. Abre o "Envio em Lote" e cola as chaves em lotes de 20
  2. Clica em "Processar N chaves" e espera o "Concluído: X de Y"
  3. Clica em "XMLs (N)". O site gera cada XML no navegador (blob) e dispara o download;
     o robô intercepta esse download e lê o conteúdo direto da página, então o arquivo
     não passa pela pasta Downloads (funciona também com o navegador oculto)
  4. Confere a chave dentro do XML, grava em XML/<chave>.xml e registra a data/hora
  5. Importa todos os campos do XML (nfe_xml.py) em XML/<chave>.json
Consulta em lote: até 20 chaves por envio. Consulta por nota: o mesmo envio com 1 chave.
Na atualização da empresa só são consultadas as chaves cujo XML ainda não está na pasta.
"""
from __future__ import annotations

import re
import time
from typing import Callable

from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

import storage as st
from simnac_scraper import Cancelado, carregar_config, criar_driver

URL = "https://consultadanfe.com/"
TAMANHO_LOTE = 20          # chaves por envio no "Envio em Lote"
LIMITE_PADRAO = 200        # chaves por consulta (config.json → limite_xml_consulta); o resto fica para a próxima
RE_CHAVE44 = re.compile(r"(?<!\d)(\d{44})(?!\d)")

# Cada elemento tem uma lista de localizadores, testados em ordem (os de texto primeiro,
# porque o popup não fica sempre na mesma posição do HTML; os XPaths absolutos são reserva).
_T = "translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')"
XPATH = {
    "btn_envio_lote": [
        f"//button[contains({_T},'envio em lote')]",
        "/html/body/div[1]/div/main/section[1]/div[2]/div/div[1]/div[2]/button",
        "/html/body/div/div/main/section[1]/div[2]/div/div[1]/div[2]/button",
    ],
    "aba_chaves": [
        f"//button[contains({_T},'chaves de acesso')]",
    ],
    "cookies": [
        f"//button[contains({_T},'rejeitar opcionais')]",
        f"//button[contains({_T},'aceitar') or contains({_T},'aceito') or contains({_T},'concordo') "
        f"or contains({_T},'entendi') or contains({_T},'accept')]",
        f"//a[contains({_T},'aceitar') or contains({_T},'aceito') or contains({_T},'concordo')]",
    ],
    "btn_processar": [
        f"//button[starts-with({_T},'processar')]",
        f"//button[contains({_T},'processar')]",
        "/html/body/div[3]/div[2]/div/div[3]/div[2]/button[2]",
        "/html/body/div[2]/div[2]/div/div[3]/div[2]/button[2]",
        "/html/body/div[2]/div[2]/div/div[3]/button[2]",
    ],
    # Botão que aparece após o processamento: "XMLs (3)"
    "btn_xmls": [
        "//button[starts-with(normalize-space(.),'XMLs (')]",
    ],
}

# Acha a caixa de chaves DENTRO do popup: sobe a partir do botão "Processar" até o bloco que
# contém uma textarea e confere (elementFromPoint) que ela está na frente da tela,
# e não a textarea da página, atrás do fundo escuro do popup.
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
        return !topo || topo === t || t.contains(topo);   // null = fora da área visível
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


# Intercepta o download dos XML: o site cria um Blob, gera a URL com createObjectURL e
# clica num <a download="<chave>.xml">. Guardamos o texto em window.__xmlsCapturados.
_JS_CAPTURAR = r"""
window.__xmlsCapturados = {};
if (!window.__capturaXmlInstalada) {
    window.__capturaXmlInstalada = true;
    window.__blobsXml = {};
    const criar = URL.createObjectURL.bind(URL);
    URL.createObjectURL = function (o) { const u = criar(o); window.__blobsXml[u] = o; return u; };
    const clicar = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () {
        const b = window.__blobsXml[this.href];
        if (b && /\.xml$/i.test(this.download || '')) {
            const nome = this.download;
            b.text().then(t => { window.__xmlsCapturados[nome] = t; });
            return;   // não abre o diálogo/arquivo de download
        }
        return clicar.apply(this, arguments);
    };
}
"""

# Texto de status do lote: "Concluído: 3 de 3 com sucesso"
_JS_STATUS_LOTE = r"""
const b = [...document.querySelectorAll('button')].find(x => /^\s*XMLs \(/.test(x.innerText || ''));
const m = (document.body.innerText || '').match(/Conclu[ií]do:\s*(\d+)\s*de\s*(\d+)/i);
const n = b ? parseInt((b.innerText.match(/\((\d+)\)/) || [0, 0])[1], 10) : null;
return {ok: m ? +m[1] : null, total: m ? +m[2] : null, xmls: n};
"""


class ErroDownloadXML(Exception):
    pass


# ----------------------------------------------------------- identificar chave
def _chave_em(texto: str, alvo: set[str]) -> str | None:
    texto = re.sub(r"(?<=\d)[ .]+(?=\d)", "", texto)   # "1426 1004 ..." → "14261004..."
    achadas = RE_CHAVE44.findall(texto)
    return next((c for c in achadas if c in alvo), None) or next((c for c in achadas if c[20:22] == "55"), None)


# --------------------------------------------------------------------- robô
class BaixadorXML:
    def __init__(self, log: Callable[[str], None] = print, cancelado: Callable[[], bool] = lambda: False,
                 headless: bool | None = None):
        self.log = log
        self.cancelado = cancelado
        self.headless = headless
        cfg = carregar_config()
        self.timeout_processamento = int(cfg.get("timeout_xml_lote_seg", 300))
        self.timeout_download = int(cfg.get("timeout_xml_download_seg", 60))
        self.limite = int(cfg.get("limite_xml_consulta", LIMITE_PADRAO))
        self.adiadas: list[str] = []          # chaves além do limite, não enviadas nesta consulta
        self.driver = None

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
            el = self._achar("cookies", timeout=0)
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

    # ---------------------------------------------------------------- etapas
    def _iniciar(self):
        self.driver = criar_driver(headless=self.headless)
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

    def _aguardar_processamento(self, qtd: int) -> dict:
        """Espera o "Concluído: X de Y" e o botão "XMLs (N)"."""
        inicio = time.time()
        while time.time() - inicio < self.timeout_processamento:
            self._checar_cancelamento()
            stt = self.driver.execute_script(_JS_STATUS_LOTE) or {}
            if stt.get("total") == qtd and stt.get("xmls") is not None:
                return stt
            if stt.get("total") == qtd and stt.get("ok") == 0:
                return stt                      # concluiu sem nenhum sucesso
            time.sleep(1.5)
        raise ErroDownloadXML(f"o site não terminou de processar o lote em {self.timeout_processamento}s")

    def _capturar_xmls(self, esperado: int) -> dict[str, str]:
        """Clica em "XMLs (N)" e devolve {nome_arquivo: conteúdo} capturados da página."""
        self.driver.execute_script(_JS_CAPTURAR)
        self._clicar("btn_xmls")
        inicio, ultimo, estavel_desde = time.time(), -1, time.time()
        capt = {}
        while time.time() - inicio < self.timeout_download:
            self._checar_cancelamento()
            capt = self.driver.execute_script("return window.__xmlsCapturados || {};") or {}
            if len(capt) != ultimo:
                ultimo, estavel_desde = len(capt), time.time()
            if len(capt) >= esperado or (capt and time.time() - estavel_desde >= 5):
                break
            time.sleep(0.7)
        return capt

    def _salvar(self, empresa: dict, capturados: dict[str, str], alvo: set[str]) -> set[str]:
        """Grava cada XML em dados/empresas/<inscrição>/XML/<chave>.xml."""
        destino = st.pasta_xml(empresa)
        salvas = set()
        for nome, conteudo in capturados.items():
            m = re.search(r"<chNFe>(\d{44})</chNFe>", conteudo) or re.search(r'Id="NFe(\d{44})"', conteudo)
            chave = m.group(1) if m else _chave_em(nome, alvo)
            if not chave or chave not in alvo or "<nfeProc" not in conteudo and "<NFe" not in conteudo:
                self.log(f"   ⚠ arquivo ignorado: {nome}")
                continue
            final = destino / f"{chave}.xml"
            final.write_text(conteudo, encoding="utf-8")
            st.registrar_xml(empresa, chave, final)
            salvas.add(chave)
            try:
                st.importar_xml(empresa, chave, final)
            except Exception as e:
                self.log(f"   ⚠ XML {chave} salvo, mas os campos não puderam ser lidos: {e}")
        return salvas

    # ------------------------------------------------------------------ fluxo
    def _processar_lote(self, empresa: dict, lote: list[str]) -> set[str]:
        self._abrir_envio_lote()
        self._colar_chaves(lote)
        self._clicar("btn_processar")
        stt = self._aguardar_processamento(len(lote))
        if not stt.get("xmls"):
            raise ErroDownloadXML(f"o site não encontrou nenhuma das {len(lote)} NF-e do lote")
        return self._salvar(empresa, self._capturar_xmls(stt["xmls"]), set(lote))

    def baixar(self, empresa: dict, chaves: list[str],
               progresso: Callable[[int, int], None] | None = None) -> tuple[set[str], list[str]]:
        """Baixa os XML das chaves informadas (na ordem recebida, até o limite por consulta).
        Retorna (chaves salvas, chaves enviadas que faltaram). As que passaram do limite ficam em self.adiadas."""
        chaves = [c for c in dict.fromkeys(st.so_digitos(c) for c in chaves) if len(c) == 44]
        chaves, self.adiadas = chaves[:self.limite], chaves[self.limite:]
        if not chaves:
            return set(), []
        lotes = [chaves[i:i + TAMANHO_LOTE] for i in range(0, len(chaves), TAMANHO_LOTE)]
        self.log(f"Baixando XML de {len(chaves)} NF-e no consultadanfe.com ({len(lotes)} lote(s) de até "
                 f"{TAMANHO_LOTE})…")
        if self.adiadas:
            self.log(f"   Limite de {self.limite} por consulta: {len(self.adiadas)} chave(s) ficam para a próxima.")
        salvas: set[str] = set()
        inicio_total = time.time()
        try:
            self._iniciar()
            for n, lote in enumerate(lotes, 1):
                if progresso:
                    progresso(n, len(lotes))
                inicio = time.time()
                for tentativa in (1, 2):          # um lote com erro é tentado mais uma vez
                    self._checar_cancelamento()
                    try:
                        if tentativa > 1:         # navegador novo: recupera também de sessão perdida
                            self.fechar()
                            self._iniciar()
                        elif n > 1:
                            self.driver.get(URL)  # página limpa para cada lote
                            time.sleep(3)
                        ok = self._processar_lote(empresa, lote)
                        salvas |= ok
                        self.log(f"   Lote {n}/{len(lotes)}: {len(ok)}/{len(lote)} XML salvos "
                                 f"({time.time() - inicio:.0f}s)")
                        break
                    except Cancelado:
                        raise
                    except Exception as e:
                        msg = str(e).splitlines()[0] if str(e) else type(e).__name__
                        self.log(f"   ⚠ Lote {n}/{len(lotes)} (tentativa {tentativa}) com erro: {msg}")
        finally:
            self.fechar()
        self.log(f"   Tempo total: {time.time() - inicio_total:.0f}s para {len(lotes)} lote(s).")
        faltando = [c for c in chaves if c not in salvas]
        return salvas, faltando

    def fechar(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None
