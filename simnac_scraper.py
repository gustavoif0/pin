"""
simnac_scraper.py — robô Selenium que extrai as notas de "Confirmar Recebimento da Mercadoria"
do SIMNAC (https://simnac.suframa.gov.br/#/) para uma empresa.

Fluxo (conforme especificação):
  1. Login com Usuário/Senha da empresa
  2. Destinatario > Confirmar Recebimento da Mercadoria > Registros
  3. Lê cada linha (tr) da grade: dados da nota
  4. Abre "Visualizar Item" de cada linha (td[2]/a) e lê os dados do modal + tabela de itens

A leitura das telas é feita por JavaScript (uma chamada por tela), que é bem mais rápido
que ler célula por célula e não quebra se a grade tiver rolagem horizontal.
"""
from __future__ import annotations

import json
import re
import time
from typing import Callable

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    JavascriptException,
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from storage import pasta_base

URL = "https://simnac.suframa.gov.br/#/"
URL_CONFIRMAR = "https://simnac.suframa.gov.br/#/confirmar-recebimento-mercadoria"

# XPaths informados na especificação (usados primeiro; há alternativas mais estáveis como reserva)
XP_USUARIO = "/html/body/app-root/div/div/div[1]/form/div[1]/div/input"
XP_SENHA = "/html/body/app-root/div/div/div[1]/form/div[2]/div/input"
XP_MENU_DESTINATARIO = ("/html/body/app-root/app-layout/section/section/section/aside/section/section/"
                        "app-menu/div/nav/div[2]/li/a")
XP_MENU_CONFIRMAR = ("/html/body/app-root/app-layout/section/section/section/aside/section/section/"
                     "app-menu/div/nav/div[2]/ul/li[3]/a")
CSS_GRID = "app-confirmar-recebimento-mercadoria-grid > app-grid"
CSS_MODAL = "app-detalhar-nfe-confirmar .modal"

Log = Callable[[str], None]


class Cancelado(Exception):
    pass


class ErroSimnac(Exception):
    pass


# --------------------------------------------------------------------------- JS
JS_INFO_EMPRESA = r"""
const m = document.querySelector('app-menu .nav-user');
if (!m) return null;
const s = m.querySelector('strong'); const c = m.querySelector('.text-muted');
return {razao_social: s ? s.innerText.trim() : '', cnpj: c ? c.innerText.trim() : ''};
"""

JS_RODAPE_GRID = r"""
const g = document.querySelector('app-confirmar-recebimento-mercadoria-grid > app-grid');
if (!g) return null;
const sm = g.querySelector('footer small');
const linhas = g.querySelectorAll('table > tbody > tr').length;
const prox = [...g.querySelectorAll('app-paginacao li')].find(li => /Próxima/i.test(li.innerText));
return {texto: sm ? sm.innerText.replace(/\s+/g,' ').trim() : '', linhas: linhas,
        tem_proxima: !!prox && !prox.classList.contains('disabled')};
"""

# Linhas da grade principal. Índices de td (base 0) = td[n] da especificação - 1
JS_LINHAS_GRID = r"""
const g = document.querySelector('app-confirmar-recebimento-mercadoria-grid > app-grid');
const tb = g ? g.querySelector('table > tbody') : null;
if (!tb) return [];
const t = el => (el ? el.innerText : '').replace(/ /g,' ').replace(/\s+/g,' ').trim();
return [...tb.querySelectorAll(':scope > tr')].map((tr, i) => {
  const td = [...tr.querySelectorAll(':scope > td')];
  const cor = tr.className.includes('Amarelo') ? 'amarelo'
            : (tr.className.includes('statusNFeCor') ? 'vermelho' : '');
  return {
    _linha: i + 1,
    _cor_portal: cor,
    'Dados de Transporte': t(td[2]),
    'Carta de Correção Eletrônica da Inscrição Cadastral': t(td[4]),
    'Data Limite da Vistoria': t(td[5]),
    'Qtd de dias Restantes': t(td[6]),
    'UF': t(td[7]),
    'CNPJ do remetente': t(td[8]),
    'Razão Social': t(td[9]),
    'Nº Nota Fiscal': t(td[10]),
    'Valor da Nota': t(td[11]),
    'Data de Emissão': t(td[12]),
    'Setor': t(td[13]),
    'PIN': t(td[14]),
    'Qtd de Itens': t(td[15]),
  };
});
"""

JS_MODAL_ABERTO = r"""
const m = document.querySelector('app-detalhar-nfe-confirmar .modal');
if (!m || getComputedStyle(m).display === 'none') return null;
const n = m.querySelector('#numeroNota');
return n ? (n.value || '').trim() : '';
"""

JS_DETALHE = r"""
const root = document.querySelector('app-detalhar-nfe-confirmar');
const v = id => { const e = root.querySelector('#' + id); return e ? (e.value || '').replace(/ /g,' ').trim() : ''; };
const t = el => (el ? el.innerText : '').replace(/ /g,' ').replace(/\s+/g,' ').trim();
const fs = root.querySelector('app-nfe-inf-complementar fieldset');
const ins = fs ? [...fs.querySelectorAll('input')] : [];
let fisco = '', contrib = '';
if (fs) {
  for (const row of fs.querySelectorAll(':scope > div.row')) {
    const lb = t(row.querySelector('label')); const p = row.querySelector('p');
    if (!p) continue;
    if (/Contribuinte/i.test(lb)) contrib = t(p);
    else if (/Fisco/i.test(lb)) fisco = t(p);
  }
}
const det = {
  'Número de Inscrição na Suframa do Destinatário': ins[0] ? ins[0].value.trim() : '',
  'Indicação do Valor Total do ICMS Desonerado': ins[1] ? ins[1].value.trim() : '',
  'Indicação do Valor do ICMS Desonerado pelo Motivo "7-Suframa"': ins[2] ? ins[2].value.trim() : '',
  'Informações Adicionais de Interesse do Fisco': fisco,
  'Informações Complementares de Interesse do Contribuinte': contrib,
  'UF Origem': v('sigleUfRemetente'),
  'CNPJ Remetente': v('numeroCNPJRemetente'),
  'Razão Social': v('razaoSocialRemetente'),
  'Nº Nota Fiscal': v('numeroNota'),
  'Data de Emissão': v('dataHoraEmissao'),
  'Valor Total Nota': v('valorTotalNFE'),
  'Nº Chave de Acesso': v('numeroChaveAcesso'),
  'Situação': v('situacaoNfe'),
  'Data Limite de Vistoria': v('dataLimiteVistoria'),
  'Qtde de Itens': v('quatidadeItem'),
  'Data Desembaraço Sefaz Destino': v('dataSelagemSefaz') ||
      ((root.querySelector('#dataSelagemSefaz') || {}).placeholder || ''),
  'Qtde de dias Restantes para Vistoria': v('qtdDiasRestanteVistoria'),
};
const tb = root.querySelector('app-itens-nfe-confirmar-grid table > tbody');
const itens = [];
if (tb) {
  for (const tr of tb.querySelectorAll(':scope > tr')) {
    const td = [...tr.querySelectorAll(':scope > td')];
    if (td.length < 12) continue;
    itens.push({
      'Código do NCM': t(td[1]), 'Código do Produto': t(td[2]), 'Código do EAN/GTIN': t(td[3]),
      'Código do EAN/GTIN Tributável': t(td[4]), 'Descrição do Produto': t(td[5]), 'Quantidade': t(td[6]),
      'Valor Unitário': t(td[7]), 'Valor Total Item': t(td[8]), 'Valor ICMS Desonerado': t(td[9]),
      'Motivo Desoneração': t(td[10]), 'Informação Adicional': t(td[11]),
    });
  }
}
const ig = root.querySelector('app-itens-nfe-confirmar-grid app-grid');
const prox = ig ? [...ig.querySelectorAll('app-paginacao li')].find(li => /Próxima/i.test(li.innerText)) : null;
return {detalhe: det, itens: itens, itens_tem_proxima: !!prox && !prox.classList.contains('disabled')};
"""


# ---------------------------------------------------------------------- config
def carregar_config() -> dict:
    padrao = {"navegador": "edge", "driver_path": "", "headless": False, "timeout_login_seg": 180,
              "baixar_xml": True, "timeout_xml_lote_seg": 300, "timeout_xml_download_seg": 240}
    caminho = pasta_base() / "config.json"
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            padrao.update(json.load(f))
    except FileNotFoundError:
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(padrao, f, ensure_ascii=False, indent=2)
    except json.JSONDecodeError:
        pass
    return padrao


def criar_driver(headless: bool | None = None, manter_aberto: bool = False, pasta_download: str | None = None):
    cfg = carregar_config()
    headless = cfg.get("headless", False) if headless is None else headless
    nav = (cfg.get("navegador") or "edge").lower()
    driver_path = (cfg.get("driver_path") or "").strip()

    if nav == "chrome":
        opts = webdriver.ChromeOptions()
        svc = webdriver.ChromeService(executable_path=driver_path) if driver_path else webdriver.ChromeService()
        cls = webdriver.Chrome
    else:
        opts = webdriver.EdgeOptions()
        svc = webdriver.EdgeService(executable_path=driver_path) if driver_path else webdriver.EdgeService()
        cls = webdriver.Edge

    opts.add_argument("--window-size=1600,1000")
    opts.add_argument("--disable-notifications")
    opts.add_experimental_option("excludeSwitches", ["enable-logging"])
    if headless:
        opts.add_argument("--headless=new")
    if manter_aberto:
        opts.add_experimental_option("detach", True)
    if pasta_download:
        opts.add_experimental_option("prefs", {
            "download.default_directory": pasta_download,
            "download.prompt_for_download": False,
            "download.directory_upgrade": True,
            "safebrowsing.enabled": True,
            "plugins.always_open_pdf_externally": True,
            # permite "fazer o download de vários arquivos" sem perguntar
            "profile.default_content_setting_values.automatic_downloads": 1,
        })
    driver = cls(service=svc, options=opts)
    if pasta_download:
        try:  # necessário no modo oculto (headless)
            driver.execute_cdp_cmd("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": pasta_download})
        except Exception:
            pass
    return driver


# ---------------------------------------------------------------------- robô
class SimnacRobo:
    def __init__(self, log: Log = print, cancelado: Callable[[], bool] = lambda: False,
                 progresso: Callable[[int, int], None] = lambda a, t: None,
                 headless: bool | None = None, manter_aberto: bool = False):
        self.log = log
        self.cancelado = cancelado
        self.progresso = progresso
        self.cfg = carregar_config()
        self.driver = criar_driver(headless=headless, manter_aberto=manter_aberto)
        self.wait = WebDriverWait(self.driver, 30)

    # ------------------------------------------------------------ utilidades
    def _checar_cancelamento(self):
        if self.cancelado():
            raise Cancelado("Atualização cancelada pelo usuário.")

    def _js(self, script, *args):
        return self.driver.execute_script(script, *args)

    def _aguardar_carregando(self, timeout=60):
        """Espera o overlay 'Carregando...' do SIMNAC sumir."""
        fim = time.time() + timeout
        time.sleep(0.3)
        while time.time() < fim:
            vis = self._js("const l=document.getElementById('loading');"
                           "return !!l && getComputedStyle(l).display!=='none';")
            if not vis:
                return
            time.sleep(0.3)

    def _primeiro(self, localizadores, timeout=15, clicavel=False):
        """Tenta vários localizadores (XPath da especificação primeiro) e devolve o 1º encontrado."""
        fim = time.time() + timeout
        cond = EC.element_to_be_clickable if clicavel else EC.presence_of_element_located
        while time.time() < fim:
            for loc in localizadores:
                try:
                    el = cond(loc)(self.driver)
                    if el:
                        return el
                except (NoSuchElementException, StaleElementReferenceException):
                    continue
            time.sleep(0.4)
        raise TimeoutException(f"Elemento não encontrado: {localizadores[0][1]}")

    def _clicar(self, el):
        try:
            el.click()
        except (ElementClickInterceptedException, StaleElementReferenceException):
            self._js("arguments[0].scrollIntoView({block:'center'}); arguments[0].click();", el)

    # ----------------------------------------------------------------- login
    def login(self, usuario: str, senha: str) -> dict:
        self.log("Abrindo o SIMNAC…")
        self.driver.get(URL)
        campo_u = self._primeiro([(By.XPATH, XP_USUARIO),
                                  (By.XPATH, "//app-root//form//input[not(@type='password')][1]")], timeout=40)
        campo_s = self._primeiro([(By.XPATH, XP_SENHA),
                                  (By.XPATH, "//app-root//form//input[@type='password']")])
        campo_u.clear(); campo_u.send_keys(usuario)
        campo_s.clear(); campo_s.send_keys(senha)
        self.log("Entrando com o usuário da empresa…")
        campo_s.send_keys(Keys.ENTER)

        # se o ENTER não submeter, tenta o botão do formulário
        time.sleep(2)
        if not self._logado():
            try:
                btn = self.driver.find_element(By.XPATH, "//app-root//form//button[not(@disabled)]")
                self._clicar(btn)
            except NoSuchElementException:
                pass

        limite = int(self.cfg.get("timeout_login_seg", 180))
        self.log(f"Aguardando o menu (até {limite}s — se aparecer captcha/aviso, resolva na janela do navegador)…")
        fim = time.time() + limite
        while time.time() < fim:
            self._checar_cancelamento()
            if self._logado():
                info = self._js(JS_INFO_EMPRESA) or {}
                self.log(f"Login OK: {info.get('razao_social', '')} {info.get('cnpj', '')}".strip())
                return info
            erro = self._mensagem_erro_login()
            if erro:
                raise ErroSimnac(f"Login recusado pelo SIMNAC: {erro}")
            time.sleep(1)
        raise ErroSimnac("Não foi possível entrar no SIMNAC (tempo esgotado). Confira login e senha.")

    def _logado(self) -> bool:
        try:
            return bool(self.driver.find_elements(By.CSS_SELECTOR, "app-menu nav"))
        except Exception:
            return False

    def _mensagem_erro_login(self) -> str:
        try:
            txt = self._js(
                "const e=[...document.querySelectorAll('.toast-message,.alert-danger,.text-danger,.swal2-html-container')]"
                ".filter(x=>x.offsetParent!==null).map(x=>x.innerText.trim()).filter(Boolean);return e.join(' | ');")
            return txt if txt and re.search(r"inv[áa]lid|incorret|bloquead|n[ãa]o encontrad", txt, re.I) else ""
        except JavascriptException:
            return ""

    # ------------------------------------------------------------ navegação
    def ir_para_confirmar_recebimento(self):
        self.log("Abrindo Destinatario > Confirmar Recebimento da Mercadoria…")
        try:
            link = self._primeiro([(By.XPATH, XP_MENU_CONFIRMAR),
                                   (By.CSS_SELECTOR, "a[href='#/confirmar-recebimento-mercadoria']")], timeout=10)
            if not link.is_displayed():
                menu = self._primeiro([(By.XPATH, XP_MENU_DESTINATARIO),
                                       (By.XPATH, "//app-menu//a[.//strong[normalize-space()='Destinatario']]")],
                                      timeout=10)
                self._clicar(menu)
                time.sleep(0.8)
            self._clicar(link)
        except TimeoutException:
            self.driver.get(URL_CONFIRMAR)

        self._primeiro([(By.CSS_SELECTOR, CSS_GRID)], timeout=40)
        self._aguardar_carregando()
        # A grade costuma vir carregada; se vier vazia, aciona "Buscar"
        if not self._aguardar_linhas(10):
            try:
                btn = self.driver.find_element(
                    By.XPATH, "//app-confirmar-recebimento-mercadoria//button[@type='submit' and contains(.,'Buscar')]")
                self._clicar(btn)
                self._aguardar_carregando()
                self._aguardar_linhas(20)
            except NoSuchElementException:
                pass

    def _aguardar_linhas(self, timeout) -> bool:
        fim = time.time() + timeout
        while time.time() < fim:
            r = self._js(JS_RODAPE_GRID)
            if r and r["linhas"] > 0:
                return True
            time.sleep(0.5)
        return False

    def _total_registros(self) -> int:
        r = self._js(JS_RODAPE_GRID) or {}
        m = re.search(r"de\s+(\d+)\s+ite", r.get("texto", ""))
        return int(m.group(1)) if m else r.get("linhas", 0)

    def _maximizar_pagina(self, css_select: str, rodape_js: str | None = None):
        """Seleciona 100 resultados por página."""
        try:
            sel = self.driver.find_element(By.CSS_SELECTOR, css_select)
            if sel.get_attribute("value") == "100":
                return
            antes = self._js(rodape_js) if rodape_js else None
            Select(sel).select_by_value("100")
            self._aguardar_carregando()
            if rodape_js:
                fim = time.time() + 20
                while time.time() < fim and self._js(rodape_js) == antes:
                    time.sleep(0.4)
            time.sleep(0.5)
        except (NoSuchElementException, TimeoutException):
            pass

    def _proxima_pagina_grid(self) -> bool:
        antes = (self._js(JS_RODAPE_GRID) or {}).get("texto")
        ok = self._js(r"""
            const g = document.querySelector('app-confirmar-recebimento-mercadoria-grid > app-grid');
            const li = [...g.querySelectorAll('app-paginacao li')].find(li => /Próxima/i.test(li.innerText));
            if (!li || li.classList.contains('disabled')) return false;
            li.querySelector('a').click(); return true;""")
        if not ok:
            return False
        self._aguardar_carregando()
        fim = time.time() + 30
        while time.time() < fim and (self._js(JS_RODAPE_GRID) or {}).get("texto") == antes:
            time.sleep(0.4)
        time.sleep(0.5)
        return True

    # --------------------------------------------------------------- detalhe
    def _abrir_detalhe(self, linha: int, nf_esperada: str):
        botao = self.driver.find_element(
            By.CSS_SELECTOR, f"{CSS_GRID} table > tbody > tr:nth-child({linha}) > td:nth-child(2) a")
        self._clicar(botao)
        self._aguardar_carregando()
        fim = time.time() + 30
        while time.time() < fim:
            nf = self._js(JS_MODAL_ABERTO)
            if nf is not None and nf and (not nf_esperada or nf == nf_esperada):
                time.sleep(0.4)  # deixa a tabela de itens renderizar
                return
            time.sleep(0.3)
        raise TimeoutException(f"Modal 'Visualizar Itens' não abriu para a NF {nf_esperada}")

    def _fechar_detalhe(self):
        try:
            btn = self.driver.find_element(By.CSS_SELECTOR, f"{CSS_MODAL} .modal-footer button")
            self._clicar(btn)
        except NoSuchElementException:
            pass
        fim = time.time() + 15
        while time.time() < fim and self._js(JS_MODAL_ABERTO) is not None:
            time.sleep(0.3)

    def _ler_detalhe(self, qtd_itens_esperada: int) -> tuple[dict, list[dict]]:
        if qtd_itens_esperada > 10:
            self._maximizar_pagina("app-detalhar-nfe-confirmar app-itens-nfe-confirmar-grid app-resultado-por-paginas select")
            fim = time.time() + 20
            while time.time() < fim and len(self._js(JS_DETALHE)["itens"]) < min(qtd_itens_esperada, 100):
                time.sleep(0.4)

        dados = self._js(JS_DETALHE)
        detalhe, itens = dados["detalhe"], list(dados["itens"])
        paginas = 0
        while dados.get("itens_tem_proxima") and paginas < 50:
            paginas += 1
            primeiro = itens[-1] if itens else None
            self._js(r"""
                const ig = document.querySelector('app-detalhar-nfe-confirmar app-itens-nfe-confirmar-grid app-grid');
                const li = [...ig.querySelectorAll('app-paginacao li')].find(li => /Próxima/i.test(li.innerText));
                li.querySelector('a').click();""")
            self._aguardar_carregando()
            time.sleep(0.6)
            dados = self._js(JS_DETALHE)
            if dados["itens"] and dados["itens"][-1] == primeiro:
                break
            itens.extend(dados["itens"])
        return detalhe, itens

    # ------------------------------------------------------------- extração
    def extrair_notas(self) -> list[dict]:
        total = self._total_registros()
        self.log(f"Registros encontrados: {total}")
        if total == 0:
            return []
        if total > 10:
            self._maximizar_pagina(f"{CSS_GRID} app-resultado-por-paginas select", JS_RODAPE_GRID)

        notas, n = [], 0
        while True:
            linhas = self._js(JS_LINHAS_GRID)
            for lin in linhas:
                self._checar_cancelamento()
                n += 1
                nf = lin["Nº Nota Fiscal"]
                self.progresso(n, total)
                self.log(f"[{n}/{total}] NF {nf} — {lin['Razão Social']}")
                cor = lin.pop("_cor_portal")
                idx = lin.pop("_linha")
                nota = {"grid": lin, "cor_portal": cor, "detalhe": {}, "itens": [], "erro_detalhe": ""}
                try:
                    qtd = int(re.sub(r"\D", "", lin.get("Qtd de Itens", "")) or 0)
                    self._abrir_detalhe(idx, nf)
                    nota["detalhe"], nota["itens"] = self._ler_detalhe(qtd)
                except Exception as e:  # segue para a próxima nota; o erro fica registrado
                    nota["erro_detalhe"] = str(e).splitlines()[0][:300]
                    self.log(f"   ⚠ não consegui ler o detalhe: {nota['erro_detalhe']}")
                finally:
                    self._fechar_detalhe()
                notas.append(nota)
            if not self._proxima_pagina_grid():
                break
        return notas

    # ---------------------------------------------------------------- fluxo
    def executar_empresa(self, empresa: dict) -> tuple[dict, list[dict]]:
        info = self.login(empresa["Login"], empresa["Senha"])
        self._checar_cancelamento()
        self.ir_para_confirmar_recebimento()
        notas = self.extrair_notas()
        return info, notas

    def fechar(self):
        try:
            self.driver.quit()
        except Exception:
            pass


def abrir_simnac_logado(empresa: dict, log: Log = print):
    """Abre o navegador já logado na tela de Confirmar Recebimento e deixa a janela aberta para o usuário agir."""
    robo = SimnacRobo(log=log, headless=False, manter_aberto=True)
    robo.login(empresa["Login"], empresa["Senha"])
    robo.ir_para_confirmar_recebimento()
    log("Navegador aberto na tela de Confirmar Recebimento — pode trabalhar nele.")
    # não chama quit(): a janela fica aberta (detach)
