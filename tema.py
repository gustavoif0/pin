"""
Temas visuais (claro / escuro) do Liberação de PIN.

- Todas as cores da interface vêm daqui: a janela não depende do modo claro/escuro do Windows.
- A escolha do usuário fica salva no perfil dele no Windows (QSettings), não em arquivo do projeto.
- O padrão é o tema claro.
"""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QPalette

VERDE = "#00552b"          # cor da marca: topo e cabeçalho das tabelas nos dois temas

TEMAS = {
    "claro": {
        "janela": "#f3f4f6", "superficie": "#ffffff", "alternada": "#f9fafb",
        "borda": "#d1d5db", "borda_suave": "#e5e7eb", "borda_campo": "#cbd5e1",
        "texto": "#111827", "suave": "#6b7280", "desabilitado": "#9ca3af",
        "botao": "#f8fafc", "botao_hover": "#eef2f7", "botao_desab": "#f3f4f6",
        "aba": "#e5e7eb", "destaque": VERDE, "destaque_hover": "#0b6b3a",
        "grade": "#e5e7eb", "selecao": "#cfe8da", "selecao_texto": "#000000",
        "lista_hover": "#e6f0ea", "lista_sel": "#d1e7da", "borda_lista": "#94a3b8",
        "erro": "#b91c1c", "laranja": "#c2410c", "azul": "#1d4ed8", "icone": "#374151",
        "prioridade": {
            "vencida": ("#7f1d1d", "#fecaca"),
            "critica": ("#b91c1c", "#fde2e2"),
            "atencao": ("#a16207", "#fef3c7"),
            "normal": ("#166534", "#ffffff"),
            "fora": ("#6b7280", "#f3f4f6"),
        },
    },
    "escuro": {
        "janela": "#1b1d21", "superficie": "#25282d", "alternada": "#2a2d33",
        "borda": "#3a3f46", "borda_suave": "#343840", "borda_campo": "#454b53",
        "texto": "#e5e7eb", "suave": "#9ca3af", "desabilitado": "#6b7280",
        "botao": "#2f333a", "botao_hover": "#3a3f47", "botao_desab": "#24272c",
        "aba": "#2a2d33", "destaque": "#5cc98c", "destaque_hover": "#0b6b3a",
        "grade": "#353940", "selecao": "#1f4d33", "selecao_texto": "#ffffff",
        "lista_hover": "#24402f", "lista_sel": "#1f4d33", "borda_lista": "#4b5563",
        "erro": "#f87171", "laranja": "#fb923c", "azul": "#60a5fa", "icone": "#d1d5db",
        "prioridade": {
            "vencida": ("#fca5a5", "#4a1f1f"),
            "critica": ("#f87171", "#3d2020"),
            "atencao": ("#fbbf24", "#3a3014"),
            "normal": ("#5cc98c", "#25282d"),
            "fora": ("#9ca3af", "#2a2d33"),
        },
    },
}

_atual = "claro"
_CONFIG = ("Bemol", "LiberacaoPIN")


def atual() -> str:
    return _atual


def outro() -> str:
    return "escuro" if _atual == "claro" else "claro"


def cor(chave: str) -> str:
    return TEMAS[_atual][chave]


def prioridade(p: str) -> tuple[str, str]:
    """(cor do texto, cor de fundo) da prioridade no tema atual."""
    return TEMAS[_atual]["prioridade"][p]


def preferencia_salva() -> str:
    nome = QSettings(*_CONFIG).value("tema", "claro")
    return nome if nome in TEMAS else "claro"


def salvar_preferencia(nome: str) -> None:
    QSettings(*_CONFIG).setValue("tema", nome)


def paleta() -> QPalette:
    t = TEMAS[_atual]
    p = QPalette()
    p.setColor(QPalette.Window, QColor(t["janela"]))
    p.setColor(QPalette.WindowText, QColor(t["texto"]))
    p.setColor(QPalette.Base, QColor(t["superficie"]))
    p.setColor(QPalette.AlternateBase, QColor(t["alternada"]))
    p.setColor(QPalette.Text, QColor(t["texto"]))
    p.setColor(QPalette.PlaceholderText, QColor(t["suave"]))
    p.setColor(QPalette.Button, QColor(t["botao"]))
    p.setColor(QPalette.ButtonText, QColor(t["texto"]))
    p.setColor(QPalette.ToolTipBase, QColor(t["superficie"]))
    p.setColor(QPalette.ToolTipText, QColor(t["texto"]))
    p.setColor(QPalette.Highlight, QColor(t["selecao"]))
    p.setColor(QPalette.HighlightedText, QColor(t["selecao_texto"]))
    p.setColor(QPalette.Link, QColor(t["destaque"]))
    for papel in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, papel, QColor(t["desabilitado"]))
    return p


def estilo() -> str:
    t = TEMAS[_atual]
    return f"""
QMainWindow, QWidget {{ font-family: 'Segoe UI'; font-size: 10pt; }}
QToolTip {{ background: {t['superficie']}; color: {t['texto']}; border: 1px solid {t['borda']}; }}
QTabWidget::pane {{ border: 1px solid {t['borda']}; top: -1px; background: {t['superficie']}; }}
QTabBar::tab {{ padding: 7px 16px; background: {t['aba']}; color: {t['suave']}; border: 1px solid {t['borda']};
                border-bottom: none; }}
QTabBar::tab:selected {{ background: {t['superficie']}; color: {t['destaque']}; font-weight: 600; }}
QPushButton {{ padding: 6px 12px; border: 1px solid {t['borda_campo']}; border-radius: 4px; background: {t['botao']};
               color: {t['texto']}; }}
QPushButton:hover {{ background: {t['botao_hover']}; }}
QPushButton#primario {{ background: {VERDE}; color: white; border-color: {VERDE}; font-weight: 600; }}
QPushButton#primario:hover {{ background: {t['destaque_hover']}; }}
QPushButton#primario:disabled {{ background: {t['botao_desab']}; color: {t['desabilitado']}; border-color: {t['borda']}; }}
QPushButton#perigo {{ color: {t['erro']}; }}
QPushButton:disabled {{ color: {t['desabilitado']}; background: {t['botao_desab']}; }}
QPushButton#tema {{ background: transparent; color: {t['destaque']}; border: 1px solid {t['destaque']};
                    border-radius: 12px; padding: 3px 14px; margin: 0 2px 3px 0; font-weight: 600; }}
QPushButton#tema:hover {{ background: {t['lista_hover']}; }}
QHeaderView::section {{ background: {VERDE}; color: white; padding: 5px; border: none;
                        border-right: 1px solid #0b6b3a; font-weight: 600; }}
QTableWidget {{ background: {t['superficie']}; color: {t['texto']}; gridline-color: {t['grade']};
                selection-background-color: {t['selecao']}; selection-color: {t['selecao_texto']}; }}
QTableCornerButton::section {{ background: {VERDE}; border: none; }}
QGroupBox {{ font-weight: 600; border: 1px solid {t['borda']}; border-radius: 6px; margin-top: 10px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {t['destaque']}; }}
QLineEdit, QComboBox, QPlainTextEdit {{ padding: 4px; border: 1px solid {t['borda_campo']}; border-radius: 4px;
                                       background: {t['superficie']}; color: {t['texto']}; }}
QLineEdit:disabled, QComboBox:disabled, QPlainTextEdit:disabled {{ color: {t['desabilitado']}; }}
QComboBox {{ combobox-popup: 0; }}
QComboBox QAbstractItemView {{ background: {t['superficie']}; color: {t['texto']}; border: 1px solid {t['borda_lista']};
                               outline: 0; selection-background-color: {t['lista_hover']};
                               selection-color: {t['destaque']}; padding: 2px; }}
QComboBox QAbstractItemView::item {{ min-height: 24px; padding: 2px 8px; color: {t['texto']}; background: {t['superficie']}; }}
QComboBox QAbstractItemView::item:hover {{ background: {t['lista_hover']}; color: {t['destaque']}; }}
QComboBox QAbstractItemView::item:selected {{ background: {t['lista_sel']}; color: {t['destaque']}; font-weight: 600; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: {t['superficie']}; }}
QLabel[suave="true"] {{ color: {t['suave']}; }}
QFrame#cartao {{ background: {t['superficie']}; border: 1px solid {t['borda_suave']}; border-radius: 6px; }}
QFrame#cartao QLabel {{ border: none; background: transparent; }}
"""


def aplicar(app, nome: str) -> None:
    """Aplica o tema à aplicação inteira (paleta + stylesheet + esquema de cor do Qt)."""
    global _atual
    _atual = nome if nome in TEMAS else "claro"
    if hasattr(app.styleHints(), "setColorScheme"):           # Qt >= 6.8: não segue o modo do Windows
        app.styleHints().setColorScheme(Qt.ColorScheme.Light if _atual == "claro" else Qt.ColorScheme.Dark)
    app.setPalette(paleta())
    app.setStyleSheet(estilo())
