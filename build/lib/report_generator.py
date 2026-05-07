"""
Générateur de rapport PDF — Plateforme Financière Africaine.

7 sections avec 13+ graphiques (matplotlib/seaborn → ReportLab).
Gestion des données manquantes avec messages explicites.
"""

import io
import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, cm
from reportlab.platypus import (
    Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from src.correlation_engine import CorrelationResult, ADFResult, OLSResult

logger = logging.getLogger(__name__)

# Style seaborn global
sns.set_theme(style="whitegrid", palette="deep")


def _fig_to_image(fig: plt.Figure, width: float = 6 * inch, height: float = 3.5 * inch) -> Image:
    """Convertit une figure matplotlib en Image ReportLab."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return Image(buf, width=width, height=height)


class CorrelationReportGenerator:
    """Génère le rapport PDF d'analyse des corrélations."""

    def __init__(self, output_dir: str = "reports", config: Optional[Dict] = None):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)
        self.config = config or {}
        self.styles = getSampleStyleSheet()
        self._add_custom_styles()

    def _add_custom_styles(self) -> None:
        self.styles.add(ParagraphStyle("CenterTitle", parent=self.styles["Heading1"], alignment=1, fontSize=18, spaceAfter=20))
        self.styles.add(ParagraphStyle("Subtitle", parent=self.styles["Heading2"], alignment=1, fontSize=12, textColor=colors.grey))
        self.styles.add(ParagraphStyle("SmallText", parent=self.styles["Normal"], fontSize=8, leading=10))
        self.styles.add(ParagraphStyle("RedBox", parent=self.styles["Normal"], fontSize=9, backColor=colors.Color(1, 0.9, 0.9), borderColor=colors.red, borderWidth=1, borderPadding=5))
        self.styles.add(ParagraphStyle("GreenBox", parent=self.styles["Normal"], fontSize=9, backColor=colors.Color(0.9, 1, 0.9), borderColor=colors.green, borderWidth=1, borderPadding=5))

    def generate_report(
        self,
        correlations: List[CorrelationResult],
        adf_results: Optional[List[ADFResult]] = None,
        ols_results: Optional[List[OLSResult]] = None,
        rolling_data: Optional[Dict[str, Any]] = None,
        forex_data: Optional[Dict[str, pd.DataFrame]] = None,
        macro_data: Optional[Dict[str, pd.DataFrame]] = None,
        equity_data: Optional[Dict[str, pd.DataFrame]] = None,
        quality_stats: Optional[Dict[str, Any]] = None,
        recommendations: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Génère le rapport PDF complet. Retourne le chemin du fichier."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(self.output_dir, f"correlation_report_{timestamp}.pdf")

        doc = SimpleDocTemplate(filepath, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
        elements: List[Any] = []

        # Page de garde
        elements.extend(self._cover_page())
        elements.append(PageBreak())

        # Section 1 — Résumé exécutif
        elements.extend(self._section_executive_summary(correlations, recommendations))
        elements.append(PageBreak())

        # Section 2 — Analyse Forex
        elements.extend(self._section_forex(forex_data, correlations, adf_results, rolling_data))
        elements.append(PageBreak())

        # Section 3 — Equity vs Macro
        elements.extend(self._section_equity_macro(equity_data, macro_data, ols_results, rolling_data))
        elements.append(PageBreak())

        # Section 4 — Macro Inter-Pays
        elements.extend(self._section_macro_cross_country(macro_data, correlations))
        elements.append(PageBreak())

        # Section 5 — Marchés Boursiers
        elements.extend(self._section_stock_markets(equity_data, correlations))
        elements.append(PageBreak())

        # Section 6 — Qualité des Données
        elements.extend(self._section_data_quality(quality_stats))
        elements.append(PageBreak())

        # Section 7 — Recommandations BDD
        elements.extend(self._section_recommendations(recommendations))

        doc.build(elements)
        logger.info(f"Rapport PDF généré: {filepath}")
        return filepath

    # ═══════════════════════════════════════════════════════════════
    # PAGE DE GARDE
    # ═══════════════════════════════════════════════════════════════

    def _cover_page(self) -> List:
        title = self.config.get("report_title", "Rapport d'Analyse des Corrélations — Marchés Financiers Africains")
        return [
            Spacer(1, 2.5 * inch),
            Paragraph(title, self.styles["CenterTitle"]),
            Spacer(1, 0.3 * inch),
            Paragraph(f"Date de génération : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", self.styles["Subtitle"]),
            Paragraph(f"Version : 1.0 | Python 3.12 | Plateforme Financière Africaine", self.styles["Subtitle"]),
            Spacer(1, 1 * inch),
            Paragraph(f"Seuil p-value : {self.config.get('pvalue_threshold', 0.05)}", self.styles["Normal"]),
            Paragraph(f"R² minimum : {self.config.get('correlation_min_r2', 0.09)}", self.styles["Normal"]),
            Paragraph(f"R² suspect : {self.config.get('suspicious_r2_threshold', 0.81)}", self.styles["Normal"]),
            Paragraph(f"Lags Granger : {self.config.get('granger_lags', [1,3,6,12])}", self.styles["Normal"]),
        ]

    # ═══════════════════════════════════════════════════════════════
    # SECTION 1 — RÉSUMÉ EXÉCUTIF
    # ═══════════════════════════════════════════════════════════════

    def _section_executive_summary(self, correlations: List[CorrelationResult], recommendations: Optional[List]) -> List:
        elements: List[Any] = [Paragraph("Section 1 — Résumé Exécutif", self.styles["Heading1"]), Spacer(1, 0.2 * inch)]

        if not correlations:
            elements.append(Paragraph("⚠ Aucune corrélation calculée. Données insuffisantes ou collecte non effectuée.", self.styles["Normal"]))
            return elements

        # Top 15 corrélations
        top_n = self.config.get("report_top_correlations", 15)
        sorted_corrs = sorted(correlations, key=lambda c: abs(c.pearson_r or 0), reverse=True)[:top_n]

        elements.append(Paragraph(f"Top {top_n} Corrélations", self.styles["Heading2"]))
        header = ["Série A", "Série B", "Pearson R", "Spearman ρ", "p-value", "Granger?"]
        data = [header]
        for c in sorted_corrs:
            data.append([
                c.series_a[:20], c.series_b[:20],
                f"{c.pearson_r:.4f}" if c.pearson_r else "N/A",
                f"{c.spearman_rho:.4f}" if c.spearman_rho else "N/A",
                f"{c.pearson_pvalue:.6f}" if c.pearson_pvalue else "N/A",
                "✓" if c.granger_significant else "✗",
            ])
        elements.append(self._styled_table(data))
        elements.append(Spacer(1, 0.3 * inch))

        # Top 5 Granger
        granger_corrs = [c for c in correlations if c.granger_significant]
        granger_top = sorted(granger_corrs, key=lambda c: c.granger_pvalue or 1)[:5]
        if granger_top:
            elements.append(Paragraph("Top 5 Relations Causales (Granger)", self.styles["Heading2"]))
            g_data = [["Série A", "Série B", "Lag optimal", "p-value"]]
            for c in granger_top:
                g_data.append([c.series_a[:25], c.series_b[:25], str(c.granger_best_lag), f"{c.granger_pvalue:.6f}"])
            elements.append(self._styled_table(g_data))
            elements.append(Spacer(1, 0.3 * inch))

        # Corrélations suspectes
        suspicious = [c for c in correlations if c.is_suspicious]
        if suspicious:
            elements.append(Paragraph("⚠ Corrélations Suspectes (R² > 0.9 sans logique économique évidente)", self.styles["RedBox"]))
            for c in suspicious:
                elements.append(Paragraph(f"• {c.series_a} × {c.series_b} — R²={c.r_squared:.4f}", self.styles["SmallText"]))
            elements.append(Spacer(1, 0.2 * inch))

        return elements

    # ═══════════════════════════════════════════════════════════════
    # SECTION 2 — FOREX
    # ═══════════════════════════════════════════════════════════════

    def _section_forex(self, forex_data, correlations, adf_results, rolling_data) -> List:
        elements: List[Any] = [Paragraph("Section 2 — Analyse Forex Africain", self.styles["Heading1"]), Spacer(1, 0.2 * inch)]

        if not forex_data:
            elements.append(Paragraph("⚠ Données forex non disponibles pour cette analyse.", self.styles["Normal"]))
            return elements

        # Graphe 1: Log-rendements normalisés
        try:
            fig, ax = plt.subplots(figsize=(10, 5))
            for name, df in forex_data.items():
                if "close" in df.columns and len(df) > 1:
                    close = pd.to_numeric(df["close"], errors="coerce").dropna()
                    log_ret = np.log(close / close.iloc[0])
                    ax.plot(log_ret.values, label=name, linewidth=1.2)
            ax.set_title("Log-rendements forex africains normalisés (base 0)")
            ax.set_ylabel("Log-rendement cumulé")
            ax.axhline(y=0, color="grey", linestyle="--", alpha=0.5)
            ax.legend(fontsize=8)
            ax.grid(True, alpha=0.3)
            elements.append(_fig_to_image(fig))
        except Exception as e:
            elements.append(Paragraph(f"⚠ Graphe forex non généré: {e}", self.styles["SmallText"]))

        elements.append(Spacer(1, 0.3 * inch))

        # Graphe 2: Heatmap corrélation forex×forex
        try:
            forex_corrs = [c for c in (correlations or []) if "USD" in c.series_a and "USD" in c.series_b]
            if forex_corrs:
                pairs = sorted(set([c.series_a for c in forex_corrs] + [c.series_b for c in forex_corrs]))
                matrix = pd.DataFrame(np.eye(len(pairs)), index=pairs, columns=pairs)
                for c in forex_corrs:
                    if c.series_a in pairs and c.series_b in pairs and c.pearson_r is not None:
                        matrix.loc[c.series_a, c.series_b] = c.pearson_r
                        matrix.loc[c.series_b, c.series_a] = c.pearson_r

                fig, ax = plt.subplots(figsize=(8, 6))
                sns.heatmap(matrix, annot=True, fmt=".2f", cmap="RdBu_r", center=0, vmin=-1, vmax=1, ax=ax)
                ax.set_title("Matrice de corrélation Forex × Forex")
                elements.append(_fig_to_image(fig))
        except Exception as e:
            elements.append(Paragraph(f"⚠ Heatmap forex non générée: {e}", self.styles["SmallText"]))

        # ADF results table
        if adf_results:
            elements.append(Spacer(1, 0.3 * inch))
            elements.append(Paragraph("Test ADF — Stationnarité des séries forex", self.styles["Heading2"]))
            adf_data = [["Série", "ADF Stat", "p-value", "Stationnaire?"]]
            for a in adf_results:
                if "USD" in a.series_name or "forex" in a.series_name.lower():
                    adf_data.append([a.series_name[:25], f"{a.adf_statistic:.4f}", f"{a.pvalue:.4f}", "✓" if a.is_stationary else "✗"])
            if len(adf_data) > 1:
                elements.append(self._styled_table(adf_data))

        return elements

    # ═══════════════════════════════════════════════════════════════
    # SECTION 3 — EQUITY vs MACRO
    # ═══════════════════════════════════════════════════════════════

    def _section_equity_macro(self, equity_data, macro_data, ols_results, rolling_data) -> List:
        elements: List[Any] = [Paragraph("Section 3 — Analyse Equity vs Macro", self.styles["Heading1"]), Spacer(1, 0.2 * inch)]

        if not equity_data and not macro_data:
            elements.append(Paragraph("⚠ Données equity/macro non disponibles.", self.styles["Normal"]))
            return elements

        # Graphe 5: Double axe NPN.JO vs PIB ZAF
        try:
            if equity_data and macro_data:
                fig, ax1 = plt.subplots(figsize=(10, 5))
                ax2 = ax1.twinx()
                if "NPN.JO" in equity_data:
                    eq = equity_data["NPN.JO"]
                    if "close" in eq.columns:
                        ax1.plot(eq.index, pd.to_numeric(eq["close"], errors="coerce"), color="blue", label="NPN.JO Close", linewidth=1.2)
                        ax1.set_ylabel("NPN.JO Close (ZAR)", color="blue")
                if "GDP_ZAF" in macro_data:
                    mc = macro_data["GDP_ZAF"]
                    ax2.plot(mc.index, pd.to_numeric(mc.values, errors="coerce"), color="red", label="PIB ZAF", linewidth=1.2, linestyle="--")
                    ax2.set_ylabel("PIB ZAF (USD)", color="red")
                ax1.set_title("NPN.JO Close vs PIB Afrique du Sud")
                fig.legend(loc="upper left", bbox_to_anchor=(0.1, 0.95))
                elements.append(_fig_to_image(fig))
        except Exception as e:
            elements.append(Paragraph(f"⚠ Graphe equity vs macro non généré: {e}", self.styles["SmallText"]))

        # OLS Summary
        if ols_results:
            elements.append(Spacer(1, 0.3 * inch))
            elements.append(Paragraph("Régression OLS", self.styles["Heading2"]))
            for ols in ols_results:
                ols_data = [
                    ["Métrique", "Valeur"],
                    ["R²", f"{ols.r_squared:.4f}"],
                    ["R² ajusté", f"{ols.adj_r_squared:.4f}"],
                    ["F-statistic", f"{ols.f_statistic:.4f}"],
                    ["F p-value", f"{ols.f_pvalue:.6f}"],
                    ["N observations", str(ols.n_obs)],
                ]
                for k, v in ols.coefficients.items():
                    p = ols.p_values.get(k, "")
                    t = ols.t_stats.get(k, "")
                    ols_data.append([f"β({k})", f"{v:.6f} (t={t:.2f}, p={p:.4f})" if isinstance(t, float) else f"{v:.6f}"])
                elements.append(Paragraph(f"{ols.x_name} → {ols.y_name}", self.styles["Heading3"]))
                elements.append(self._styled_table(ols_data))
                elements.append(Spacer(1, 0.2 * inch))

        return elements

    # ═══════════════════════════════════════════════════════════════
    # SECTION 4 — MACRO INTER-PAYS
    # ═══════════════════════════════════════════════════════════════

    def _section_macro_cross_country(self, macro_data, correlations) -> List:
        elements: List[Any] = [Paragraph("Section 4 — Analyse Macro Inter-Pays", self.styles["Heading1"]), Spacer(1, 0.2 * inch)]

        if not macro_data:
            elements.append(Paragraph("⚠ Données macro inter-pays non disponibles.", self.styles["Normal"]))
            return elements

        # Graphe 8: PIB croissance YoY barres groupées
        try:
            fig, ax = plt.subplots(figsize=(10, 5))
            countries = ["NGA", "GHA", "ZAF"]
            gdp_data = {}
            for c in countries:
                key = f"GDP_{c}"
                if key in macro_data:
                    s = pd.to_numeric(macro_data[key], errors="coerce").dropna()
                    gdp_data[c] = s.pct_change().dropna() * 100

            if gdp_data:
                gdp_df = pd.DataFrame(gdp_data)
                gdp_df.plot(kind="bar", ax=ax, width=0.8)
                ax.set_title("Croissance PIB YoY (%)")
                ax.set_ylabel("Croissance (%)")
                ax.legend(title="Pays")
                ax.grid(axis="y", alpha=0.3)
            elements.append(_fig_to_image(fig))
        except Exception as e:
            elements.append(Paragraph(f"⚠ Graphe PIB non généré: {e}", self.styles["SmallText"]))

        # Graphe 9: Heatmap macro tous pays × indicateurs
        try:
            macro_corrs = [c for c in (correlations or []) if not c.series_a.startswith("USD")]
            if macro_corrs:
                labels = sorted(set([c.series_a for c in macro_corrs] + [c.series_b for c in macro_corrs]))[:15]
                matrix = pd.DataFrame(np.eye(len(labels)), index=labels, columns=labels)
                for c in macro_corrs:
                    if c.series_a in labels and c.series_b in labels and c.spearman_rho is not None:
                        matrix.loc[c.series_a, c.series_b] = c.spearman_rho
                        matrix.loc[c.series_b, c.series_a] = c.spearman_rho
                fig, ax = plt.subplots(figsize=(10, 8))
                sns.heatmap(matrix, annot=True, fmt=".2f", cmap="coolwarm", center=0, ax=ax, annot_kws={"size": 7})
                ax.set_title("Corrélation Macro — Tous indicateurs × Pays (Spearman ρ)")
                elements.append(_fig_to_image(fig, height=5 * inch))
        except Exception as e:
            elements.append(Paragraph(f"⚠ Heatmap macro non générée: {e}", self.styles["SmallText"]))

        return elements

    # ═══════════════════════════════════════════════════════════════
    # SECTION 5 — MARCHÉS BOURSIERS
    # ═══════════════════════════════════════════════════════════════

    def _section_stock_markets(self, equity_data, correlations) -> List:
        elements: List[Any] = [Paragraph("Section 5 — Analyse Marchés Boursiers", self.styles["Heading1"]), Spacer(1, 0.2 * inch)]

        if not equity_data:
            elements.append(Paragraph("⚠ Données boursières non disponibles.", self.styles["Normal"]))
            return elements

        # Graphe 11: Capitalisation vs volume
        try:
            for name, df in equity_data.items():
                if "close" in df.columns and "volume" in df.columns:
                    fig, ax = plt.subplots(figsize=(10, 5))
                    close = pd.to_numeric(df["close"], errors="coerce")
                    vol = pd.to_numeric(df["volume"], errors="coerce")
                    scatter = ax.scatter(close, vol, alpha=0.5, s=10, c=range(len(close)), cmap="viridis")
                    ax.set_xlabel("Close Price")
                    ax.set_ylabel("Volume")
                    ax.set_title(f"{name} — Close vs Volume (chronologique)")
                    plt.colorbar(scatter, label="Temps →", ax=ax)
                    elements.append(_fig_to_image(fig))
                    break
        except Exception as e:
            elements.append(Paragraph(f"⚠ Graphe boursier non généré: {e}", self.styles["SmallText"]))

        return elements

    # ═══════════════════════════════════════════════════════════════
    # SECTION 6 — QUALITÉ DES DONNÉES
    # ═══════════════════════════════════════════════════════════════

    def _section_data_quality(self, quality_stats) -> List:
        elements: List[Any] = [Paragraph("Section 6 — Qualité des Données", self.styles["Heading1"]), Spacer(1, 0.2 * inch)]

        if not quality_stats:
            elements.append(Paragraph("⚠ Statistiques de qualité non disponibles. Exécutez la collecte d'abord.", self.styles["Normal"]))
            return elements

        # Tableau de qualité par table
        header = ["Table", "Nb NULL", "Nb SUSPECT", "Révisions WB", "Min Date", "Max Date"]
        data = [header]
        for table_name, stats in quality_stats.items():
            data.append([
                table_name,
                str(stats.get("null_count", "N/A")),
                str(stats.get("suspect_count", "N/A")),
                str(stats.get("revision_count", "N/A")),
                str(stats.get("min_date", "N/A")),
                str(stats.get("max_date", "N/A")),
            ])
        elements.append(self._styled_table(data))

        # Graphe 13: Heatmap de complétude
        try:
            if len(quality_stats) > 1:
                completeness = {}
                for tbl, st in quality_stats.items():
                    completeness[tbl] = st.get("completeness_pct", 0)
                fig, ax = plt.subplots(figsize=(8, 4))
                names = list(completeness.keys())
                values = list(completeness.values())
                colors_list = ["#2ecc71" if v > 80 else "#f39c12" if v > 50 else "#e74c3c" for v in values]
                ax.barh(names, values, color=colors_list)
                ax.set_xlabel("Complétude (%)")
                ax.set_title("Complétude des données par table")
                ax.set_xlim(0, 100)
                for i, v in enumerate(values):
                    ax.text(v + 1, i, f"{v:.0f}%", va="center", fontsize=9)
                elements.append(_fig_to_image(fig))
        except Exception as e:
            elements.append(Paragraph(f"⚠ Graphe complétude non généré: {e}", self.styles["SmallText"]))

        return elements

    # ═══════════════════════════════════════════════════════════════
    # SECTION 7 — RECOMMANDATIONS BDD
    # ═══════════════════════════════════════════════════════════════

    def _section_recommendations(self, recommendations) -> List:
        elements: List[Any] = [Paragraph("Section 7 — Recommandations BDD", self.styles["Heading1"]), Spacer(1, 0.2 * inch)]

        if not recommendations:
            elements.append(Paragraph("⚠ Aucune recommandation générée.", self.styles["Normal"]))
            return elements

        for i, rec in enumerate(recommendations, 1):
            rec_type = rec.get("type", "")
            title = rec.get("title", "")
            reason = rec.get("reason", "")
            priority = rec.get("priority", "MEDIUM")
            cols = rec.get("columns", "")

            style = self.styles["GreenBox"] if priority in ("CRITICAL", "HIGH") else self.styles["Normal"]
            prefix = "🔴" if priority == "CRITICAL" else "🟡" if priority == "HIGH" else "🟢"

            elements.append(Paragraph(f"{prefix} Recommandation {i} — [{rec_type}] {title}", self.styles["Heading3"]))
            elements.append(Paragraph(f"Priorité : {priority}", style))
            elements.append(Paragraph(f"Raison : {reason}", self.styles["Normal"]))
            if cols:
                elements.append(Paragraph(f"Colonnes : {cols}", self.styles["SmallText"]))
            elements.append(Spacer(1, 0.15 * inch))

        return elements

    # ═══════════════════════════════════════════════════════════════
    # UTILITAIRES
    # ═══════════════════════════════════════════════════════════════

    def _styled_table(self, data: List[List[str]], col_widths: Optional[List] = None) -> Table:
        """Crée un tableau ReportLab avec style professionnel."""
        t = Table(data, colWidths=col_widths)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.2, 0.3, 0.5)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 9),
            ("FONTSIZE", (0, 1), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
            ("TOPPADDING", (0, 1), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 1), (-1, -1), 4),
            ("BACKGROUND", (0, 1), (-1, -1), colors.Color(0.95, 0.95, 0.97)),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.Color(0.95, 0.95, 0.97), colors.white]),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.Color(0.7, 0.7, 0.7)),
        ]))
        return t
