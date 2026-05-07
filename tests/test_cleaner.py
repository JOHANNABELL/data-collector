"""Tests unitaires — DataCleaner."""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timezone
from unittest.mock import MagicMock

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.cleaner import DataCleaner


class TestOpenBBCleaner:
    """Tests pour le nettoyage des données OpenBB/yfinance."""

    def setup_method(self):
        self.cleaner = DataCleaner(db_session=None)

    def test_split_ratio_default(self):
        df = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=3), "close": [100, 101, 102]})
        result = self.cleaner.clean_openbb_prices(df)
        assert (result["split_ratio"] == 1.0).all()

    def test_dividend_default(self):
        df = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=3), "close": [100, 101, 102]})
        result = self.cleaner.clean_openbb_prices(df)
        assert (result["dividend"] == 0.0).all()

    def test_outlier_detection(self):
        df = pd.DataFrame({
            "date": pd.date_range("2024-01-01", periods=5),
            "close": [100.0, 102.0, 200.0, 98.0, 99.0],  # 200 is outlier (>50%)
        })
        result = self.cleaner.clean_openbb_prices(df)
        suspect = result[result["data_quality"] == "SUSPECT"]
        assert len(suspect) >= 1

    def test_source_tag(self):
        df = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=2), "close": [10, 11]})
        result = self.cleaner.clean_openbb_prices(df)
        assert (result["source"] == "openbb_yfinance").all()

    def test_usd_close_same_when_usd(self):
        df = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=2), "close": [50.0, 51.0]})
        result = self.cleaner.clean_openbb_prices(df, currency="USD")
        assert (result["close_usd"] == result["close"]).all()

    def test_empty_dataframe(self):
        df = pd.DataFrame()
        result = self.cleaner.clean_openbb_prices(df)
        assert result.empty


class TestWorldBankCleaner:
    """Tests pour le nettoyage des données World Bank."""

    def setup_method(self):
        self.cleaner = DataCleaner(db_session=None)

    def test_null_value_preserved(self):
        records = [{"country": {"id": "NGA"}, "indicator": {"value": "GDP"}, "value": None, "date": "2023"}]
        df = self.cleaner.clean_worldbank(records, "NY.GDP.MKTP.CD")
        assert df.iloc[0]["value"] is None

    def test_date_standardized(self):
        records = [{"country": {"id": "NGA"}, "indicator": {"value": "GDP"}, "value": 1000, "date": "2023"}]
        df = self.cleaner.clean_worldbank(records, "NY.GDP.MKTP.CD")
        assert str(df.iloc[0]["date"]) == "2023-12-31"

    def test_percent_normalization(self):
        records = [{"country": {"id": "NGA"}, "indicator": {"value": "CPI"}, "value": 8.2, "date": "2023"}]
        df = self.cleaner.clean_worldbank(records, "FP.CPI.TOTL.ZG")
        assert abs(df.iloc[0]["value_normalized"] - 0.082) < 0.001

    def test_source_tag(self):
        records = [{"country": {"id": "NGA"}, "indicator": {"value": "X"}, "value": 1, "date": "2020"}]
        df = self.cleaner.clean_worldbank(records, "NY.GDP.MKTP.CD")
        assert df.iloc[0]["source"] == "worldbank"

    def test_empty_records(self):
        df = self.cleaner.clean_worldbank([], "NY.GDP.MKTP.CD")
        assert df.empty


class TestFCSCleaner:
    """Tests pour le nettoyage des données FCS API."""

    def setup_method(self):
        self.cleaner = DataCleaner(db_session=None)

    def test_flatten_active(self):
        data = {"active": {"o": "1.5", "h": "1.6", "l": "1.4", "c": "1.55", "v": "1000"}, "s": "FCM:USDZAR"}
        result = self.cleaner.clean_fcs(data)
        assert result["open"] == 1.5
        assert result["close"] == 1.55
        assert result["volume"] == 1000

    def test_ticker_parsing(self):
        data = {"s": "FCM:USDZAR", "active": {}}
        result = self.cleaner.clean_fcs(data)
        assert result["exchange"] == "FCM"
        assert result["pair"] == "USDZAR"

    def test_ticker_without_exchange(self):
        data = {"s": "USDZAR", "active": {}}
        result = self.cleaner.clean_fcs(data)
        assert result["exchange"] is None
        assert result["pair"] == "USDZAR"

    def test_update_time_parsing(self):
        data = {"updateTime": "2026-05-06 00:11:57", "active": {}, "s": "X"}
        result = self.cleaner.clean_fcs(data)
        assert isinstance(result["update_time"], datetime)

    def test_source_tag(self):
        data = {"active": {}, "s": "X"}
        result = self.cleaner.clean_fcs(data)
        assert result["source"] == "fcs_api"

    def test_empty_data(self):
        result = self.cleaner.clean_fcs({})
        assert result == {}


class TestGeneralRules:
    """Tests pour les règles générales."""

    def setup_method(self):
        self.cleaner = DataCleaner(db_session=None)

    def test_collected_at_added(self):
        df = pd.DataFrame({"a": [1, 2]})
        result = self.cleaner.apply_general_rules(df, "test")
        assert "collected_at" in result.columns

    def test_source_added(self):
        df = pd.DataFrame({"a": [1, 2]})
        result = self.cleaner.apply_general_rules(df, "worldbank")
        assert (result["source"] == "worldbank").all()
