"""
Moteur d'analyse des corrélations — Plateforme Financière Africaine.

Méthodes statistiques : Pearson, Spearman, Kendall, Granger, ADF, OLS.
Rolling correlations, cross-frequency alignment, outlier-robust methods.
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy import stats

logger = logging.getLogger(__name__)


@dataclass
class CorrelationResult:
    """Résultat d'une analyse de corrélation."""
    series_a: str
    series_b: str
    pearson_r: Optional[float] = None
    pearson_pvalue: Optional[float] = None
    spearman_rho: Optional[float] = None
    spearman_pvalue: Optional[float] = None
    kendall_tau: Optional[float] = None
    kendall_pvalue: Optional[float] = None
    r_squared: Optional[float] = None
    granger_significant: bool = False
    granger_best_lag: Optional[int] = None
    granger_pvalue: Optional[float] = None
    is_suspicious: bool = False
    notes: str = ""


@dataclass
class ADFResult:
    """Résultat du test Augmented Dickey-Fuller."""
    series_name: str
    adf_statistic: float
    pvalue: float
    is_stationary: bool
    lags_used: int
    n_obs: int
    critical_values: Dict[str, float] = field(default_factory=dict)


@dataclass
class OLSResult:
    """Résultat d'une régression OLS."""
    x_name: str
    y_name: str
    r_squared: float
    adj_r_squared: float
    f_statistic: float
    f_pvalue: float
    coefficients: Dict[str, float] = field(default_factory=dict)
    std_errors: Dict[str, float] = field(default_factory=dict)
    t_stats: Dict[str, float] = field(default_factory=dict)
    p_values: Dict[str, float] = field(default_factory=dict)
    conf_int_lower: Dict[str, float] = field(default_factory=dict)
    conf_int_upper: Dict[str, float] = field(default_factory=dict)
    n_obs: int = 0


class CorrelationEngine:
    """Moteur de calcul des corrélations pour séries financières africaines."""

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        """
        Args:
            config: Configuration depuis analysis_config.yaml.
        """
        self.config = config or {}
        self.pvalue_threshold = self.config.get("pvalue_threshold", 0.05)
        self.suspicious_r2 = self.config.get("suspicious_r2_threshold", 0.81)
        self.granger_lags = self.config.get("granger_lags", [1, 3, 6, 12])
        self.rolling_windows = self.config.get("rolling_windows", [30, 90, 180, 365])
        self.min_r2 = self.config.get("correlation_min_r2", 0.09)

    # ═══════════════════════════════════════════════════════════════
    # TRANSFORMATIONS
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def compute_log_returns(series: pd.Series) -> pd.Series:
        """
        Calcule les log-rendements : r_t = ln(P_t / P_{t-1}).
        OBLIGATOIRE avant toute corrélation pour stationnariser les prix.
        """
        numeric = pd.to_numeric(series, errors="coerce")
        positive = numeric[numeric > 0]
        log_ret = np.log(positive / positive.shift(1)).dropna()
        return log_ret

    @staticmethod
    def yoy_growth_rate(series: pd.Series) -> pd.Series:
        """Calcule le taux de croissance Year-over-Year : g_t = (X_t - X_{t-1}) / X_{t-1}."""
        numeric = pd.to_numeric(series, errors="coerce").dropna()
        growth = numeric.pct_change().dropna()
        return growth

    # ═══════════════════════════════════════════════════════════════
    # TESTS DE STATIONNARITÉ
    # ═══════════════════════════════════════════════════════════════

    def test_stationarity(self, series: pd.Series, name: str = "series") -> ADFResult:
        """
        Test de stationnarité ADF (Augmented Dickey-Fuller).
        Si p-value > 0.05, la série n'est pas stationnaire.
        """
        from statsmodels.tsa.stattools import adfuller

        clean = pd.to_numeric(series, errors="coerce").dropna()

        if len(clean) < 20:
            logger.warning(f"ADF test: {name} a seulement {len(clean)} observations (min 20)")
            return ADFResult(
                series_name=name, adf_statistic=np.nan, pvalue=1.0,
                is_stationary=False, lags_used=0, n_obs=len(clean),
            )

        result = adfuller(clean, autolag="AIC")
        adf_stat, pvalue, lags, nobs, crit_vals, _ = result

        is_stationary = pvalue < self.pvalue_threshold

        logger.info(
            f"ADF {name}: stat={adf_stat:.4f}, p={pvalue:.4f}, "
            f"stationary={is_stationary}"
        )

        return ADFResult(
            series_name=name,
            adf_statistic=float(adf_stat),
            pvalue=float(pvalue),
            is_stationary=is_stationary,
            lags_used=int(lags),
            n_obs=int(nobs),
            critical_values={k: float(v) for k, v in crit_vals.items()},
        )

    def ensure_stationary(self, series: pd.Series, name: str = "series") -> Tuple[pd.Series, ADFResult]:
        """Teste et différencie la série si nécessaire."""
        adf = self.test_stationarity(series, name)
        if adf.is_stationary:
            return series, adf

        logger.info(f"Différenciation d'ordre 1 pour {name}")
        diff_series = series.diff().dropna()
        adf_diff = self.test_stationarity(diff_series, f"{name}_diff1")
        return diff_series, adf_diff

    # ═══════════════════════════════════════════════════════════════
    # CORRÉLATIONS
    # ═══════════════════════════════════════════════════════════════

    def pearson_correlation(self, a: pd.Series, b: pd.Series) -> Tuple[float, float]:
        """Corrélation de Pearson sur données stationnaires."""
        aligned = pd.concat([a, b], axis=1).dropna()
        if len(aligned) < 3:
            return np.nan, 1.0
        r, p = stats.pearsonr(aligned.iloc[:, 0], aligned.iloc[:, 1])
        return float(r), float(p)

    def spearman_correlation(self, a: pd.Series, b: pd.Series) -> Tuple[float, float]:
        """Corrélation de Spearman (robuste aux outliers)."""
        aligned = pd.concat([a, b], axis=1).dropna()
        if len(aligned) < 3:
            return np.nan, 1.0
        rho, p = stats.spearmanr(aligned.iloc[:, 0], aligned.iloc[:, 1])
        return float(rho), float(p)

    def kendall_tau(self, a: pd.Series, b: pd.Series) -> Tuple[float, float]:
        """Test de Kendall tau comme validation croisée."""
        aligned = pd.concat([a, b], axis=1).dropna()
        if len(aligned) < 3:
            return np.nan, 1.0
        tau, p = stats.kendalltau(aligned.iloc[:, 0], aligned.iloc[:, 1])
        return float(tau), float(p)

    def rolling_correlation(
        self, a: pd.Series, b: pd.Series, windows: Optional[List[int]] = None
    ) -> Dict[int, pd.Series]:
        """Rolling correlation sur fenêtres configurables."""
        windows = windows or self.rolling_windows
        aligned = pd.concat([a.rename("a"), b.rename("b")], axis=1).dropna()

        results: Dict[int, pd.Series] = {}
        for w in windows:
            if len(aligned) >= w:
                results[w] = aligned["a"].rolling(window=w).corr(aligned["b"])
            else:
                logger.warning(f"Rolling {w}j: pas assez de données ({len(aligned)})")
        return results

    # ═══════════════════════════════════════════════════════════════
    # CAUSALITÉ DE GRANGER
    # ═══════════════════════════════════════════════════════════════

    def granger_causality(
        self, x: pd.Series, y: pd.Series, max_lags: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """
        Test de causalité de Granger.
        H0 : X ne cause pas Y au sens de Granger.
        Retient seulement si p-value < 0.05.
        """
        from statsmodels.tsa.stattools import grangercausalitytests

        lags_to_test = max_lags or self.granger_lags
        aligned = pd.concat([y.rename("y"), x.rename("x")], axis=1).dropna()

        if len(aligned) < max(lags_to_test) + 10:
            logger.warning("Granger: pas assez de données")
            return {"significant": False, "results": {}}

        max_lag = max(lags_to_test)
        try:
            test_results = grangercausalitytests(
                aligned[["y", "x"]], maxlag=max_lag, verbose=False
            )
        except Exception as e:
            logger.error(f"Granger test error: {e}")
            return {"significant": False, "results": {}, "error": str(e)}

        results: Dict[int, float] = {}
        best_lag = None
        best_pvalue = 1.0

        for lag in lags_to_test:
            if lag in test_results:
                f_test = test_results[lag][0]["ssr_ftest"]
                p_val = float(f_test[1])
                results[lag] = p_val
                if p_val < best_pvalue:
                    best_pvalue = p_val
                    best_lag = lag

        significant = best_pvalue < self.pvalue_threshold

        return {
            "significant": significant,
            "best_lag": best_lag,
            "best_pvalue": best_pvalue,
            "results": results,
        }

    # ═══════════════════════════════════════════════════════════════
    # RÉGRESSION OLS
    # ═══════════════════════════════════════════════════════════════

    def ols_regression(self, x: pd.Series, y: pd.Series) -> Optional[OLSResult]:
        """Régression linéaire OLS via statsmodels avec R², p-value, CI 95%."""
        import statsmodels.api as sm

        aligned = pd.concat([x.rename("x"), y.rename("y")], axis=1).dropna()
        if len(aligned) < 5:
            logger.warning("OLS: pas assez de données")
            return None

        X = sm.add_constant(aligned["x"])
        model = sm.OLS(aligned["y"], X).fit()

        return OLSResult(
            x_name=x.name if hasattr(x, "name") else "x",
            y_name=y.name if hasattr(y, "name") else "y",
            r_squared=float(model.rsquared),
            adj_r_squared=float(model.rsquared_adj),
            f_statistic=float(model.fvalue),
            f_pvalue=float(model.f_pvalue),
            coefficients=dict(zip(model.params.index.astype(str), model.params.values.astype(float))),
            std_errors=dict(zip(model.bse.index.astype(str), model.bse.values.astype(float))),
            t_stats=dict(zip(model.tvalues.index.astype(str), model.tvalues.values.astype(float))),
            p_values=dict(zip(model.pvalues.index.astype(str), model.pvalues.values.astype(float))),
            conf_int_lower=dict(zip(model.conf_int().index.astype(str), model.conf_int()[0].values.astype(float))),
            conf_int_upper=dict(zip(model.conf_int().index.astype(str), model.conf_int()[1].values.astype(float))),
            n_obs=int(model.nobs),
        )

    # ═══════════════════════════════════════════════════════════════
    # CROSS-FRÉQUENCE
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def cross_frequency_align(
        daily_prices: pd.Series, annual_macro: pd.Series
    ) -> Tuple[pd.Series, pd.Series]:
        """
        Aligne daily prices et annual macro en mensuel.
        - Forward-fill la série annuelle en mensuel (pas de daily)
        - Resample les prix en mensuel (mean close)
        """
        # Resample daily → monthly (mean)
        monthly_prices = daily_prices.resample("ME").mean().dropna()

        # Forward-fill annual → monthly
        monthly_macro = annual_macro.resample("ME").ffill().dropna()

        # Aligner les index
        common_idx = monthly_prices.index.intersection(monthly_macro.index)
        return monthly_prices.loc[common_idx], monthly_macro.loc[common_idx]

    # ═══════════════════════════════════════════════════════════════
    # ANALYSE RATIO → PRIX
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def financial_ratio_impact(
        ratios: pd.DataFrame, prices: pd.Series, window: int = 90
    ) -> pd.DataFrame:
        """
        Corrélation entre changement de ratio et performance prix +90j.
        Aligne sur les dates de publication des résultats.
        """
        if ratios.empty or prices.empty:
            return pd.DataFrame()

        results_rows = []

        for _, ratio_row in ratios.iterrows():
            pub_date = ratio_row.get("period_ending")
            if pub_date is None:
                continue

            # Performance prix dans les 90j après publication
            future_mask = (prices.index >= pub_date) & (
                prices.index <= pub_date + pd.Timedelta(days=window)
            )
            future_prices = prices[future_mask]

            if len(future_prices) < 2:
                continue

            perf_90d = (future_prices.iloc[-1] / future_prices.iloc[0]) - 1

            row = {"date": pub_date, "perf_90d": perf_90d}
            for col in ratios.columns:
                if col != "period_ending" and pd.api.types.is_numeric_dtype(ratios[col]):
                    row[f"ratio_{col}"] = ratio_row[col]
            results_rows.append(row)

        return pd.DataFrame(results_rows)

    # ═══════════════════════════════════════════════════════════════
    # ANALYSE COMPLÈTE
    # ═══════════════════════════════════════════════════════════════

    def full_correlation_analysis(
        self, a: pd.Series, b: pd.Series, name_a: str = "A", name_b: str = "B"
    ) -> CorrelationResult:
        """Analyse complète d'une paire de séries."""
        result = CorrelationResult(series_a=name_a, series_b=name_b)

        # Pearson
        r, p = self.pearson_correlation(a, b)
        result.pearson_r = r
        result.pearson_pvalue = p
        result.r_squared = r ** 2 if not np.isnan(r) else None

        # Spearman
        rho, p_s = self.spearman_correlation(a, b)
        result.spearman_rho = rho
        result.spearman_pvalue = p_s

        # Kendall
        tau, p_k = self.kendall_tau(a, b)
        result.kendall_tau = tau
        result.kendall_pvalue = p_k

        # Granger
        granger = self.granger_causality(a, b)
        result.granger_significant = granger["significant"]
        result.granger_best_lag = granger.get("best_lag")
        result.granger_pvalue = granger.get("best_pvalue")

        # Suspicious check
        if result.r_squared and result.r_squared > self.suspicious_r2:
            result.is_suspicious = True
            result.notes = f"R²={result.r_squared:.4f} > {self.suspicious_r2} — vérifier la logique économique"

        return result

    # ═══════════════════════════════════════════════════════════════
    # RECOMMANDATIONS BDD
    # ═══════════════════════════════════════════════════════════════

    def generate_recommendations(
        self, correlations: List[CorrelationResult]
    ) -> List[Dict[str, str]]:
        """
        Génère des recommandations BDD basées sur les corrélations.
        + 5 recommandations pré-définies toujours incluses.
        """
        recommendations: List[Dict[str, str]] = []

        # Recommandations dynamiques basées sur les corrélations
        for corr in correlations:
            if (corr.pearson_pvalue and corr.pearson_pvalue < self.pvalue_threshold
                    and corr.r_squared and corr.r_squared > self.min_r2):
                recommendations.append({
                    "type": "INDEX",
                    "title": f"Index composite {corr.series_a} × {corr.series_b}",
                    "reason": (
                        f"Corrélation significative R²={corr.r_squared:.4f}, "
                        f"p={corr.pearson_pvalue:.6f}"
                    ),
                    "priority": "HIGH" if corr.r_squared > 0.5 else "MEDIUM",
                })

        # 5 recommandations pré-définies
        recommendations.extend(self._predefined_recommendations())

        return recommendations

    @staticmethod
    def _predefined_recommendations() -> List[Dict[str, str]]:
        """5 recommandations pré-définies basées sur l'analyse économique africaine."""
        return [
            {
                "type": "TABLE",
                "title": "oil_prices",
                "reason": (
                    "Nigeria = 80%+ exportations en pétrole. Le Brent est un "
                    "déterminant structurel du NGN et des recettes fiscales. "
                    "Source: OpenBB commodity.price ou WB PA.NUS.FCRF."
                ),
                "columns": "date, brent_usd, wti_usd, opec_basket_usd",
                "priority": "CRITICAL",
            },
            {
                "type": "TABLE",
                "title": "market_sentiment",
                "reason": (
                    "Les marchés africains sont impactés par l'aversion au risque "
                    "global (VIX). Flight-to-safety draine les capitaux émergents."
                ),
                "columns": "date, vix, em_spread_bps (EMBI spread)",
                "priority": "HIGH",
            },
            {
                "type": "COLUMN",
                "title": "price_daily.relative_volume",
                "reason": (
                    "Volume relatif = volume / avg(volume 20j). Plus informatif que "
                    "le volume absolu pour les marchés africains à faible liquidité."
                ),
                "columns": "relative_volume NUMERIC(10,4)",
                "priority": "MEDIUM",
            },
            {
                "type": "TABLE",
                "title": "central_bank_rates",
                "reason": (
                    "Décisions CBN (Nigeria), SARB (ZAF), BOG (Ghana) précèdent les "
                    "mouvements forex/equity de 1-3 mois. Aucune table ne capture cela."
                ),
                "columns": "date, country_iso3, rate_type, rate_value, decision_type",
                "priority": "CRITICAL",
            },
            {
                "type": "COLUMN",
                "title": "macro_indicators.yoy_change / mom_change",
                "reason": (
                    "Stocker le taux de variation évite de le recalculer à chaque "
                    "requête analytique. Calcul automatique à l'insertion."
                ),
                "columns": "yoy_change NUMERIC(10,6), mom_change NUMERIC(10,6)",
                "priority": "MEDIUM",
            },
        ]
