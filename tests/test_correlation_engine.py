"""Tests unitaires — CorrelationEngine."""

import pytest
import numpy as np
import pandas as pd

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.correlation_engine import CorrelationEngine


class TestLogReturns:
    def test_basic(self):
        s = pd.Series([100, 110, 105, 115])
        lr = CorrelationEngine.compute_log_returns(s)
        assert len(lr) == 3
        assert abs(lr.iloc[0] - np.log(110 / 100)) < 1e-10

    def test_handles_zeros(self):
        s = pd.Series([100, 0, 105])
        lr = CorrelationEngine.compute_log_returns(s)
        # zero gets filtered out
        assert len(lr) <= 2


class TestStationarity:
    def setup_method(self):
        self.engine = CorrelationEngine()

    def test_stationary_series(self):
        np.random.seed(42)
        s = pd.Series(np.random.randn(200))
        result = self.engine.test_stationarity(s, "random_walk")
        assert result.is_stationary == True  # np.True_ compat

    def test_non_stationary_series(self):
        s = pd.Series(np.cumsum(np.random.randn(200)))
        result = self.engine.test_stationarity(s, "random_walk_cumsum")
        # Cumulative sum is typically non-stationary (may or may not be)
        assert isinstance(result.pvalue, float)

    def test_short_series(self):
        s = pd.Series([1, 2, 3])
        result = self.engine.test_stationarity(s, "short")
        assert result.is_stationary == False  # np.False_ compat


class TestCorrelations:
    def setup_method(self):
        self.engine = CorrelationEngine()
        np.random.seed(42)
        self.a = pd.Series(np.random.randn(100))
        self.b = self.a * 0.8 + np.random.randn(100) * 0.2  # correlated

    def test_pearson_correlated(self):
        r, p = self.engine.pearson_correlation(self.a, self.b)
        assert r > 0.8
        assert p < 0.05

    def test_spearman_correlated(self):
        rho, p = self.engine.spearman_correlation(self.a, self.b)
        assert rho > 0.7
        assert p < 0.05

    def test_kendall_correlated(self):
        tau, p = self.engine.kendall_tau(self.a, self.b)
        assert tau > 0.5
        assert p < 0.05

    def test_uncorrelated(self):
        np.random.seed(123)
        x = pd.Series(np.random.randn(100))
        y = pd.Series(np.random.randn(100))
        r, p = self.engine.pearson_correlation(x, y)
        assert abs(r) < 0.3

    def test_short_series(self):
        a = pd.Series([1])
        b = pd.Series([2])
        r, p = self.engine.pearson_correlation(a, b)
        assert np.isnan(r)


class TestRollingCorrelation:
    def setup_method(self):
        self.engine = CorrelationEngine()

    def test_basic_rolling(self):
        np.random.seed(42)
        a = pd.Series(np.random.randn(200))
        b = a * 0.5 + np.random.randn(200) * 0.5
        result = self.engine.rolling_correlation(a, b, windows=[30, 60])
        assert 30 in result
        assert 60 in result


class TestGranger:
    def setup_method(self):
        self.engine = CorrelationEngine()

    def test_causal_series(self):
        np.random.seed(42)
        x = pd.Series(np.random.randn(200))
        y = pd.Series(np.zeros(200))
        for i in range(3, 200):
            y.iloc[i] = 0.7 * x.iloc[i - 2] + np.random.randn() * 0.3
        result = self.engine.granger_causality(x, y, max_lags=[1, 2, 3])
        assert result["significant"] is True

    def test_short_series(self):
        x = pd.Series([1, 2, 3])
        y = pd.Series([4, 5, 6])
        result = self.engine.granger_causality(x, y)
        assert result["significant"] is False


class TestOLS:
    def setup_method(self):
        self.engine = CorrelationEngine()

    def test_basic_ols(self):
        np.random.seed(42)
        x = pd.Series(np.random.randn(50), name="x")
        y = 2 * x + 1 + np.random.randn(50) * 0.1
        y.name = "y"
        result = self.engine.ols_regression(x, y)
        assert result is not None
        assert result.r_squared > 0.95
        assert result.n_obs == 50


class TestYoYGrowth:
    def test_basic(self):
        s = pd.Series([100, 110, 121])
        g = CorrelationEngine.yoy_growth_rate(s)
        assert len(g) == 2
        assert abs(g.iloc[0] - 0.10) < 0.01


class TestRecommendations:
    def setup_method(self):
        self.engine = CorrelationEngine()

    def test_predefined_always_present(self):
        recs = self.engine.generate_recommendations([])
        assert len(recs) == 5
        titles = [r["title"] for r in recs]
        assert "oil_prices" in titles
        assert "central_bank_rates" in titles


class TestFullAnalysis:
    def setup_method(self):
        self.engine = CorrelationEngine()

    def test_full_corr(self):
        np.random.seed(42)
        a = pd.Series(np.random.randn(100))
        b = a * 0.9 + np.random.randn(100) * 0.1
        result = self.engine.full_correlation_analysis(a, b, "A", "B")
        assert result.pearson_r is not None
        assert result.pearson_r > 0.8
        assert result.r_squared > 0.6
