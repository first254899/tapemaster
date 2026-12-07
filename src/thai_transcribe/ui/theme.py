from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


def apply_theme(app: QApplication, theme: str) -> None:
    app.setStyle("Fusion")
    dark = theme == "dark"
    background, surface, text, edge, accent, accent_text = (
        ("#171e22", "#202a30", "#edf2f3", "#47565c", "#82dfcb", "#112725") if dark else
        ("#f3f6f5", "#ffffff", "#172c2c", "#b6c9c7", "#11675b", "#ffffff")
    )
    palette = app.style().standardPalette()
    for role in ("Window", "Button", "AlternateBase"):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(background))
    for role in ("WindowText", "ButtonText", "Text", "ToolTipText"):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(text))
    for role in ("Base", "ToolTipBase"):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(surface))
    for role in ("Link", "Highlight"):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(accent))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(accent_text))
    app.setPalette(palette)
    app.setStyleSheet(f"""
        QToolBar {{ padding: 7px 14px; spacing: 7px; border-bottom: 1px solid {edge}; }}
        QToolButton {{ padding: 6px 10px; }}
        QLabel[role="section"] {{ font-size: 15pt; font-weight: 600; }}
        QPushButton, QComboBox, QLineEdit {{ padding: 5px 9px; }}
        QPushButton#drop {{ border: 1px dashed {edge}; border-radius: 9px;
                            background: {surface}; padding: 19px 8px; color: {accent}; }}
        QPushButton#drop:hover, QPushButton#drop:focus {{ border-color: {accent}; }}
        QPushButton#primary:enabled {{ background: {accent}; color: {accent_text};
                                       border: 1px solid {accent}; border-radius: 4px; }}
        QPushButton#primary:focus {{ border: 1px dotted {accent_text}; }}
        QProgressBar {{ background: {surface}; border: 1px solid {edge};
                        border-radius: 4px; min-height: 8px; max-height: 8px; }}
        QProgressBar::chunk {{ background: {accent}; border-radius: 3px; }}
        QListWidget::item {{ min-height: 34px; padding: 3px 5px; }}
    """)
