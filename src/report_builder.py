"""
Générateur de rapport d'audit premium.
Lit les vraies données : BDD, fichiers JSON archivés, logs de collecte.
"""

import io
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, cm
from reportlab.platypus import (
    Image, PageBreak, Paragraph, SimpleDocTemplate,
    Spacer, Table, TableStyle, HRFlowable,
)

from src.config import RAW_DIR, REPORTS_DIR

logger = logging.getLogger(__name__)

# ─── Palette de couleurs ────────────────────────────────────────
C_DARK   = colors.HexColor("#0D1B2A")
C_BLUE   = colors.HexColor("#1B4F72")
C_TEAL   = colors.HexColor("#148F77")
C_ORANGE = colors.HexColor("#E67E22")
C_RED    = colors.HexColor("#C0392B")
C_GREEN  = colors.HexColor("#1E8449")
C_GREY   = colors.HexColor("#717D7E")
C_LIGHT  = colors.HexColor("#EBF5FB")
C_WHITE  = colors.white


def _fig_to_image(fig, width=6*inch, height=3*inch) -> Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return Image(buf, width=width, height=height)


# ════════════════════════════════════════════════════════════════
# 1. COLLECTE DES VRAIES DONNÉES
# ════════════════════════════════════════════════════════════════

def get_db_inventory(session) -> List[Dict]:
    """Retourne l'inventaire complet de toutes les tables de la BDD."""
    from sqlalchemy import text, inspect
    inspector = inspect(session.bind)
    inventory = []

    for table_name in inspector.get_table_names():
        columns = inspector.get_columns(table_name)
        col_names = [c["name"] for c in columns]
        nb_cols = len(col_names)

        try:
            total = session.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar() or 0
        except Exception:
            total = 0

        # Calculer les nulls par colonne
        null_counts = {}
        if total > 0:
            for col in col_names:
                try:
                    n = session.execute(
                        text(f'SELECT COUNT(*) FROM "{table_name}" WHERE "{col}" IS NULL')
                    ).scalar() or 0
                    null_counts[col] = n
                except Exception:
                    null_counts[col] = 0

        total_cells = total * nb_cols if total > 0 else 0
        total_nulls = sum(null_counts.values())
        fill_rate = round(100 * (1 - total_nulls / total_cells), 1) if total_cells > 0 else 100.0

        inventory.append({
            "table": table_name,
            "nb_cols": nb_cols,
            "nb_rows": total,
            "columns": col_names,
            "null_counts": null_counts,
            "total_nulls": total_nulls,
            "fill_rate": fill_rate,
        })

    return sorted(inventory, key=lambda x: x["nb_rows"], reverse=True)


def get_collection_audit() -> List[Dict]:
    """Scanne data/raw/ et construit l'audit de toutes les requêtes archivées."""
    audit = []
    if not RAW_DIR.is_dir():
        return audit

    for source_dir in sorted(RAW_DIR.iterdir()):
        if not source_dir.is_dir() or source_dir.name == ".gitkeep":
            continue
        source = source_dir.name

        for ts_dir in sorted(source_dir.iterdir(), reverse=True):
            if not ts_dir.is_dir():
                continue
            timestamp_str = ts_dir.name

            for json_file in sorted(ts_dir.glob("*.json")):
                route_name = json_file.stem.replace("_", " ")
                size_bytes = json_file.stat().st_size

                try:
                    with open(json_file, encoding="utf-8") as f:
                        data = json.load(f)
                    nb_records = len(data) if isinstance(data, list) else (1 if data else 0)
                    has_data = nb_records > 0
                except Exception as e:
                    nb_records = 0
                    has_data = False

                audit.append({
                    "source": source.upper(),
                    "timestamp": timestamp_str,
                    "route": route_name,
                    "file": str(json_file),
                    "size_bytes": size_bytes,
                    "nb_records": nb_records,
                    "has_data": has_data,
                    "status": "SUCCESS" if has_data else "EMPTY",
                })

    return audit


def get_insertion_summary(session) -> Dict[str, int]:
    """Compte les lignes par table principale."""
    from sqlalchemy import text
    tables = ["macro_indicators", "fx_rates", "price_daily",
              "countries", "exchanges", "data_collection_log"]
    result = {}
    for t in tables:
        try:
            result[t] = session.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar() or 0
        except Exception:
            result[t] = 0
    return result


# ════════════════════════════════════════════════════════════════
# 2. GÉNÉRATEUR PDF
# ════════════════════════════════════════════════════════════════

class AuditReportGenerator:
    """Génère le rapport d'audit PDF premium depuis les vraies données."""

    def __init__(self, output_dir: Optional[Path] = None):
        self.output_dir = output_dir or REPORTS_DIR
        if not self.output_dir.is_dir():
            raise FileNotFoundError(
                f"Dossier reports absent: {self.output_dir}. Créez-le manuellement."
            )
        self.styles = getSampleStyleSheet()
        self._init_styles()

    def _init_styles(self):
        self.styles.add(ParagraphStyle("ReportTitle",
            fontSize=28, fontName="Helvetica-Bold",
            textColor=C_WHITE, alignment=1, spaceAfter=8))
        self.styles.add(ParagraphStyle("ReportSubtitle",
            fontSize=13, fontName="Helvetica",
            textColor=colors.HexColor("#AED6F1"), alignment=1, spaceAfter=4))
        self.styles.add(ParagraphStyle("SectionTitle",
            fontSize=16, fontName="Helvetica-Bold",
            textColor=C_BLUE, spaceBefore=12, spaceAfter=6))
        self.styles.add(ParagraphStyle("SubTitle",
            fontSize=11, fontName="Helvetica-Bold",
            textColor=C_TEAL, spaceBefore=8, spaceAfter=4))
        self.styles.add(ParagraphStyle("AuditBody",
            fontSize=9, fontName="Helvetica",
            textColor=C_DARK, leading=13))
        self.styles.add(ParagraphStyle("AuditSmall",
            fontSize=8, fontName="Helvetica",
            textColor=C_GREY, leading=10))
        self.styles.add(ParagraphStyle("AuditCaption",
            fontSize=8, fontName="Helvetica-Oblique",
            textColor=C_GREY, alignment=1))

    def _header_table(self, data, col_widths=None) -> Table:
        """Table avec en-tête coloré bleu foncé."""
        style = TableStyle([
            ("BACKGROUND",  (0, 0), (-1, 0), C_BLUE),
            ("TEXTCOLOR",   (0, 0), (-1, 0), C_WHITE),
            ("FONTNAME",    (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE",    (0, 0), (-1, 0), 9),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [C_LIGHT, C_WHITE]),
            ("FONTSIZE",    (0, 1), (-1, -1), 8),
            ("FONTNAME",    (0, 1), (-1, -1), "Helvetica"),
            ("GRID",        (0, 0), (-1, -1), 0.3, C_GREY),
            ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING",  (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ])
        t = Table(data, colWidths=col_widths, repeatRows=1)
        t.setStyle(style)
        return t

    def _status_color(self, status: str) -> colors.Color:
        return {
            "SUCCESS": C_GREEN,
            "EMPTY":   C_ORANGE,
            "FAILED":  C_RED,
            "SKIPPED": C_GREY,
        }.get(status, C_DARK)

    # ── Page de garde ────────────────────────────────────────────
    def _cover_page(self) -> List:
        now = datetime.now().strftime("%d %B %Y — %H:%M")

        # Fond coloré simulé via tableau
        cover_data = [[""]]
        cover_table = Table(cover_data, colWidths=[7.2*inch], rowHeights=[2.5*inch])
        cover_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), C_DARK),
        ]))

        title_block = Table([[
            Paragraph("AFRICA DATA PLATFORM", self.styles["ReportTitle"]),
            Paragraph("Rapport d'Audit Financier", self.styles["ReportSubtitle"]),
            Paragraph(f"Généré le {now}", self.styles["AuditSmall"]),
        ]], colWidths=[7.2*inch])
        title_block.setStyle(TableStyle([
            ("BACKGROUND",   (0, 0), (-1, -1), C_DARK),
            ("TOPPADDING",   (0, 0), (-1, -1), 20),
            ("BOTTOMPADDING",(0, 0), (-1, -1), 20),
            ("ALIGN",        (0, 0), (-1, -1), "CENTER"),
        ]))

        return [
            Spacer(1, 1.5*inch),
            title_block,
            Spacer(1, 0.5*inch),
            HRFlowable(width="100%", thickness=2, color=C_TEAL),
            Spacer(1, 0.3*inch),
            Paragraph(
                "Ce document retrace exhaustivement chaque requête effectuée vers les APIs financières africaines, "
                "les données reçues, insérées ou rejetées, ainsi que l'état complet de la base de données TimescaleDB.",
                self.styles["AuditBody"]
            ),
        ]

    # ── Section 1 : Audit des collectes ─────────────────────────
    def _section_audit(self, audit_rows: List[Dict]) -> List:
        elems = [
            Paragraph("1. Audit des Collectes API", self.styles["SectionTitle"]),
            HRFlowable(width="100%", thickness=1, color=C_TEAL),
            Spacer(1, 0.15*inch),
            Paragraph(
                f"{len(audit_rows)} requêtes tracées depuis les archives JSON dans <b>data/raw/</b>.",
                self.styles["AuditBody"]
            ),
            Spacer(1, 0.1*inch),
        ]

        if not audit_rows:
            elems.append(Paragraph("Aucune archive trouvée. Lancez une collecte d'abord.", self.styles["AuditBody"]))
            return elems

        # Tableau principal
        header = ["Source", "Horodatage", "Requête / Route", "Enreg. reçus", "Statut"]
        rows = [header]
        for r in audit_rows:
            ts = r["timestamp"]
            try:
                ts = datetime.strptime(ts, "%Y%m%d_%H%M%S").strftime("%d/%m %H:%M:%S")
            except Exception:
                pass
            rows.append([
                r["source"],
                ts,
                r["route"][:45],
                str(r["nb_records"]),
                r["status"],
            ])

        t = self._header_table(rows, col_widths=[0.9*inch, 1.1*inch, 2.8*inch, 0.9*inch, 0.9*inch])

        # Colorier les cellules statut
        for i, r in enumerate(audit_rows, start=1):
            c = self._status_color(r["status"])
            t._argW  # force layout
            t.setStyle(TableStyle([
                ("TEXTCOLOR", (4, i), (4, i), c),
                ("FONTNAME",  (4, i), (4, i), "Helvetica-Bold"),
            ]))

        elems.append(t)
        elems.append(Spacer(1, 0.15*inch))

        # Graphe résumé par source
        by_source: Dict[str, Dict] = {}
        for r in audit_rows:
            s = r["source"]
            if s not in by_source:
                by_source[s] = {"success": 0, "empty": 0, "total": 0}
            by_source[s]["total"] += 1
            if r["has_data"]:
                by_source[s]["success"] += 1
            else:
                by_source[s]["empty"] += 1

        fig, ax = plt.subplots(figsize=(8, 2.5))
        sources = list(by_source.keys())
        success = [by_source[s]["success"] for s in sources]
        empty   = [by_source[s]["empty"]   for s in sources]
        x = range(len(sources))
        bars1 = ax.bar(x, success, label="Avec données", color="#148F77", width=0.4)
        bars2 = ax.bar([i + 0.42 for i in x], empty, label="Vides/Erreur", color="#E67E22", width=0.4)
        ax.set_xticks([i + 0.2 for i in x])
        ax.set_xticklabels(sources, fontsize=10)
        ax.set_title("Résultats de collecte par source", fontsize=11, fontweight="bold")
        ax.legend(fontsize=8)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        for bar in bars1:
            if bar.get_height() > 0:
                ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.1,
                        str(int(bar.get_height())), ha="center", fontsize=8)
        for bar in bars2:
            if bar.get_height() > 0:
                ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.1,
                        str(int(bar.get_height())), ha="center", fontsize=8)
        elems.append(_fig_to_image(fig, width=6.5*inch, height=2.5*inch))

        # Légende raisons d'exclusion
        elems.append(Spacer(1, 0.1*inch))
        elems.append(Paragraph("Notes d'exclusion :", self.styles["SubTitle"]))
        exclusions = [r for r in audit_rows if not r["has_data"]]
        if exclusions:
            for ex in exclusions[:10]:
                reason = "Réponse vide (quota plan API dépassé ou endpoint non autorisé)"
                elems.append(Paragraph(
                    f"• <b>{ex['source']} / {ex['route'][:40]}</b> → {reason}",
                    self.styles["AuditSmall"]
                ))
        else:
            elems.append(Paragraph("• Toutes les requêtes ont retourné des données.", self.styles["AuditSmall"]))

        return elems

    # ── Section 2 : Traçabilité insertion ────────────────────────
    def _section_insertion(self, insertion_summary: Dict[str, int]) -> List:
        elems = [
            Paragraph("2. Traçabilité des Insertions en Base", self.styles["SectionTitle"]),
            HRFlowable(width="100%", thickness=1, color=C_TEAL),
            Spacer(1, 0.15*inch),
            Paragraph(
                "Ce tableau montre la correspondance entre chaque source de données et la table cible.",
                self.styles["AuditBody"]
            ),
            Spacer(1, 0.1*inch),
        ]

        mapping = [
            ["Source",     "Route / Indicateur",               "Table cible",          "Lignes insérées", "Pourquoi"],
            ["WorldBank",  "PIB, Inflation, IDE...",            "macro_indicators",     str(insertion_summary.get("macro_indicators", 0)),  "Indicateurs macroéco. par pays/date"],
            ["FCS API",    "Forex Latest (USD/NGN, ZAR...)",   "fx_rates",             str(insertion_summary.get("fx_rates", 0)),           "Taux de change spot africains"],
            ["OpenBB",     "Equity (NSE, JSE...)",              "price_daily",          str(insertion_summary.get("price_daily", 0)),         "Cours boursiers quotidiens"],
            ["WorldBank",  "Métadonnées pays",                  "countries",            str(insertion_summary.get("countries", 0)),           "Référentiel pays (FK)"],
            ["Système",    "Logs pipeline",                     "data_collection_log",  str(insertion_summary.get("data_collection_log", 0)), "Traçabilité de chaque collecte"],
        ]

        t = self._header_table(mapping,
            col_widths=[0.9*inch, 1.7*inch, 1.5*inch, 1.1*inch, 2.4*inch])
        elems.append(t)
        elems.append(Spacer(1, 0.15*inch))

        # Graphe en secteurs
        labels = [r[2] for r in mapping[1:]]
        values = [int(r[3]) for r in mapping[1:]]
        if any(v > 0 for v in values):
            fig, ax = plt.subplots(figsize=(5, 3))
            nonzero = [(l, v) for l, v in zip(labels, values) if v > 0]
            ax.pie(
                [v for _, v in nonzero],
                labels=[l for l, _ in nonzero],
                autopct="%1.0f%%",
                startangle=140,
                colors=["#148F77","#1B4F72","#E67E22","#C0392B","#717D7E"],
            )
            ax.set_title("Répartition des lignes insérées par table", fontsize=10, fontweight="bold")
            elems.append(_fig_to_image(fig, width=5*inch, height=3*inch))

        elems.append(Spacer(1, 0.1*inch))
        elems.append(Paragraph(
            "⚠ Les données non insérées sont dues à : quota API dépassé, endpoint non autorisé "
            "sur le plan gratuit, ou données vides retournées par l'API source.",
            self.styles["AuditSmall"]
        ))
        return elems

    # ── Section 3 : État de la BDD ───────────────────────────────
    def _section_db_state(self, inventory: List[Dict]) -> List:
        elems = [
            Paragraph("3. État Actuel de la Base de Données", self.styles["SectionTitle"]),
            HRFlowable(width="100%", thickness=1, color=C_TEAL),
            Spacer(1, 0.15*inch),
            Paragraph(
                f"Snapshot de {len(inventory)} tables — TimescaleDB — "
                f"{datetime.now().strftime('%d/%m/%Y %H:%M')}",
                self.styles["AuditBody"]
            ),
            Spacer(1, 0.1*inch),
        ]

        # Tableau récap
        header = ["Table", "Colonnes", "Lignes", "Cellules nulles", "Taux de remplissage"]
        rows = [header]
        for t in inventory:
            fill = t["fill_rate"]
            fill_str = f"{fill}%"
            rows.append([
                t["table"],
                str(t["nb_cols"]),
                f"{t['nb_rows']:,}",
                str(t["total_nulls"]),
                fill_str,
            ])

        tbl = self._header_table(rows, col_widths=[1.8*inch, 0.9*inch, 0.9*inch, 1.2*inch, 1.8*inch])

        # Colorier le taux de remplissage
        for i, inv in enumerate(inventory, start=1):
            fill = inv["fill_rate"]
            c = C_GREEN if fill >= 95 else (C_ORANGE if fill >= 70 else C_RED)
            tbl.setStyle(TableStyle([
                ("TEXTCOLOR", (4, i), (4, i), c),
                ("FONTNAME",  (4, i), (4, i), "Helvetica-Bold"),
            ]))

        elems.append(tbl)
        elems.append(Spacer(1, 0.2*inch))

        # Graphe barres horizontales des lignes
        names  = [t["table"][:20] for t in inventory if t["nb_rows"] > 0]
        counts = [t["nb_rows"] for t in inventory if t["nb_rows"] > 0]

        if names:
            fig, ax = plt.subplots(figsize=(7, max(2.5, len(names)*0.4)))
            bars = ax.barh(names, counts, color="#1B4F72")
            ax.set_xlabel("Nombre de lignes", fontsize=9)
            ax.set_title("Volume par table (lignes)", fontsize=11, fontweight="bold")
            for bar, val in zip(bars, counts):
                ax.text(bar.get_width() + max(counts)*0.01, bar.get_y() + bar.get_height()/2,
                        f"{val:,}", va="center", fontsize=8)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            elems.append(_fig_to_image(fig, width=6.5*inch, height=max(2.5, len(names)*0.4)*inch))

        # Détail colonnes pour les tables non vides
        elems.append(Spacer(1, 0.15*inch))
        elems.append(Paragraph("Détail des colonnes par table :", self.styles["SubTitle"]))
        for inv in inventory:
            if inv["nb_rows"] == 0:
                continue
            elems.append(Spacer(1, 0.05*inch))
            elems.append(Paragraph(f"▶ {inv['table']}", self.styles["SubTitle"]))
            col_header = ["Colonne", "Valeurs nulles", "Valeurs remplies", "Complétude"]
            col_rows = [col_header]
            for col in inv["columns"]:
                nulls = inv["null_counts"].get(col, 0)
                filled = inv["nb_rows"] - nulls
                pct = round(100 * filled / inv["nb_rows"], 1) if inv["nb_rows"] > 0 else 100
                col_rows.append([col, str(nulls), str(filled), f"{pct}%"])

            col_tbl = self._header_table(col_rows,
                col_widths=[2.2*inch, 1.2*inch, 1.3*inch, 1.1*inch])

            for i, col in enumerate(inv["columns"], start=1):
                nulls = inv["null_counts"].get(col, 0)
                pct = 100 * (inv["nb_rows"] - nulls) / inv["nb_rows"] if inv["nb_rows"] > 0 else 100
                c = C_GREEN if pct >= 95 else (C_ORANGE if pct >= 50 else C_RED)
                col_tbl.setStyle(TableStyle([
                    ("TEXTCOLOR", (3, i), (3, i), c),
                    ("FONTNAME",  (3, i), (3, i), "Helvetica-Bold"),
                ]))
            elems.append(col_tbl)

        return elems

    # ── Génération finale ─────────────────────────────────────────
    def generate(self, session=None) -> str:
        """Point d'entrée principal. Retourne le chemin du PDF généré."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = self.output_dir / f"audit_report_{timestamp}.pdf"

        doc = SimpleDocTemplate(
            str(filepath), pagesize=A4,
            rightMargin=1.5*cm, leftMargin=1.5*cm,
            topMargin=1.5*cm, bottomMargin=1.5*cm,
        )
        elements: List[Any] = []

        # Collecter les données réelles
        audit_rows       = get_collection_audit()
        inventory        = get_db_inventory(session) if session else []
        insertion_summary = get_insertion_summary(session) if session else {}

        # Construire le rapport
        elements.extend(self._cover_page())
        elements.append(PageBreak())

        elements.extend(self._section_audit(audit_rows))
        elements.append(PageBreak())

        elements.extend(self._section_insertion(insertion_summary))
        elements.append(PageBreak())

        elements.extend(self._section_db_state(inventory))

        doc.build(elements)
        logger.info(f"Rapport d'audit généré : {filepath}")
        return str(filepath)
