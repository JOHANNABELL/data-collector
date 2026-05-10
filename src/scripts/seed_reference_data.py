"""
Script de seeding des tables référentielles.
À exécuter UNE SEULE FOIS au démarrage.
Ne dépend d'aucune API externe — données statiques fiables.
"""

from src.config import PROJECT_ROOT
from src.models import Currency, Country, Exchange, Instrument
from sqlalchemy.orm import Session

CURRENCIES = [
    {"code": "USD", "name": "US Dollar",          "country_iso3": "USA", "is_fiat": True,  "xof_fixed": False},
    {"code": "EUR", "name": "Euro",                "country_iso3": "EMU", "is_fiat": True,  "xof_fixed": False},
    {"code": "NGN", "name": "Nigerian Naira",      "country_iso3": "NGA", "is_fiat": True,  "xof_fixed": False},
    {"code": "ZAR", "name": "South African Rand",  "country_iso3": "ZAF", "is_fiat": True,  "xof_fixed": False},
    {"code": "GHS", "name": "Ghanaian Cedi",       "country_iso3": "GHA", "is_fiat": True,  "xof_fixed": False},
    {"code": "KES", "name": "Kenyan Shilling",     "country_iso3": "KEN", "is_fiat": True,  "xof_fixed": False},
    {"code": "XOF", "name": "CFA Franc UEMOA",     "country_iso3": "SEN", "is_fiat": True,  "xof_fixed": True,  "xof_rate": 655.957},
    {"code": "XAF", "name": "CFA Franc CEMAC",     "country_iso3": "CMR", "is_fiat": True,  "xof_fixed": True,  "xof_rate": 655.957},
    {"code": "EGP", "name": "Egyptian Pound",      "country_iso3": "EGY", "is_fiat": True,  "xof_fixed": False},
    {"code": "MAD", "name": "Moroccan Dirham",     "country_iso3": "MAR", "is_fiat": True,  "xof_fixed": False},
    {"code": "TZS", "name": "Tanzanian Shilling",  "country_iso3": "TZA", "is_fiat": True,  "xof_fixed": False},
    {"code": "ZMW", "name": "Zambian Kwacha",      "country_iso3": "ZMB", "is_fiat": True,  "xof_fixed": False},
    {"code": "GBP", "name": "British Pound",       "country_iso3": "GBR", "is_fiat": True,  "xof_fixed": False},
]

COUNTRIES = [
    {"iso3": "NGA", "iso2": "NG", "name": "Nigeria",       "region": "Sub-Saharan Africa", "income_level": "LIC", "currency_code": "NGN", "capital_city": "Abuja",      "wb_region_code": "SSF"},
    {"iso3": "ZAF", "iso2": "ZA", "name": "South Africa",  "region": "Sub-Saharan Africa", "income_level": "MIC", "currency_code": "ZAR", "capital_city": "Pretoria",   "wb_region_code": "SSF"},
    {"iso3": "GHA", "iso2": "GH", "name": "Ghana",         "region": "Sub-Saharan Africa", "income_level": "LIC", "currency_code": "GHS", "capital_city": "Accra",      "wb_region_code": "SSF"},
    {"iso3": "KEN", "iso2": "KE", "name": "Kenya",         "region": "Sub-Saharan Africa", "income_level": "LIC", "currency_code": "KES", "capital_city": "Nairobi",    "wb_region_code": "SSF"},
    {"iso3": "SEN", "iso2": "SN", "name": "Senegal",       "region": "Sub-Saharan Africa", "income_level": "LIC", "currency_code": "XOF", "capital_city": "Dakar",      "wb_region_code": "SSF"},
    {"iso3": "CIV", "iso2": "CI", "name": "Côte d'Ivoire", "region": "Sub-Saharan Africa", "income_level": "LIC", "currency_code": "XOF", "capital_city": "Yamoussoukro","wb_region_code": "SSF"},
    {"iso3": "CMR", "iso2": "CM", "name": "Cameroon",      "region": "Sub-Saharan Africa", "income_level": "LIC", "currency_code": "XAF", "capital_city": "Yaoundé",    "wb_region_code": "SSF"},
    {"iso3": "EGY", "iso2": "EG", "name": "Egypt",         "region": "Middle East & North Africa", "income_level": "MIC", "currency_code": "EGP", "capital_city": "Cairo", "wb_region_code": "MEA"},
    {"iso3": "MAR", "iso2": "MA", "name": "Morocco",       "region": "Middle East & North Africa", "income_level": "MIC", "currency_code": "MAD", "capital_city": "Rabat", "wb_region_code": "MEA"},
    {"iso3": "TZA", "iso2": "TZ", "name": "Tanzania",      "region": "Sub-Saharan Africa", "income_level": "LIC", "currency_code": "TZS", "capital_city": "Dodoma",    "wb_region_code": "SSF"},
    {"iso3": "ZMB", "iso2": "ZM", "name": "Zambia",        "region": "Sub-Saharan Africa", "income_level": "LIC", "currency_code": "ZMW", "capital_city": "Lusaka",    "wb_region_code": "SSF"},
    {"iso3": "USA", "iso2": "US", "name": "United States", "region": "North America",      "income_level": "HIC", "currency_code": "USD", "capital_city": "Washington", "wb_region_code": "NAC"},
    {"iso3": "GBR", "iso2": "GB", "name": "United Kingdom","region": "Europe",             "income_level": "HIC", "currency_code": "GBP", "capital_city": "London",    "wb_region_code": "ECS"},
]

EXCHANGES = [
    {"code": "NGX",  "name": "Nigerian Exchange Group",        "country_iso3": "NGA", "currency_code": "NGN", "timezone": "Africa/Lagos",      "open_time": "10:00", "close_time": "14:30", "source": "manual_seed"},
    {"code": "JSE",  "name": "Johannesburg Stock Exchange",    "country_iso3": "ZAF", "currency_code": "ZAR", "timezone": "Africa/Johannesburg","open_time": "09:00", "close_time": "17:00", "source": "manual_seed"},
    {"code": "GSE",  "name": "Ghana Stock Exchange",           "country_iso3": "GHA", "currency_code": "GHS", "timezone": "Africa/Accra",      "open_time": "09:30", "close_time": "15:00", "source": "manual_seed"},
    {"code": "NSE",  "name": "Nairobi Securities Exchange",    "country_iso3": "KEN", "currency_code": "KES", "timezone": "Africa/Nairobi",    "open_time": "09:00", "close_time": "15:00", "source": "manual_seed"},
    {"code": "BRVM", "name": "Bourse Régionale Valeurs Mobilières","country_iso3": "CIV","currency_code": "XOF","timezone": "Africa/Abidjan", "open_time": "09:00", "close_time": "15:00", "source": "manual_seed"},
    {"code": "EGX",  "name": "Egyptian Exchange",              "country_iso3": "EGY", "currency_code": "EGP", "timezone": "Africa/Cairo",      "open_time": "10:00", "close_time": "14:30", "source": "manual_seed"},
    {"code": "CSE",  "name": "Casablanca Stock Exchange",      "country_iso3": "MAR", "currency_code": "MAD", "timezone": "Africa/Casablanca", "open_time": "09:30", "close_time": "15:30", "source": "manual_seed"},
    {"code": "DSE",  "name": "Dar es Salaam Stock Exchange",   "country_iso3": "TZA", "currency_code": "TZS", "timezone": "Africa/Dar_es_Salaam","open_time":"10:00","close_time":"15:00", "source": "manual_seed"},
    {"code": "LuSE", "name": "Lusaka Securities Exchange",     "country_iso3": "ZMB", "currency_code": "ZMW", "timezone": "Africa/Lusaka",     "open_time": "09:00", "close_time": "13:00", "source": "manual_seed"},
    {"code": "FOREX","name": "Forex Market",                   "country_iso3": "USA", "currency_code": "USD", "timezone": "UTC",               "open_time": "00:00", "close_time": "23:59", "source": "manual_seed"},
]

# Instruments à tracker immédiatement (ceux sur lesquels ELOKO travaille déjà)
INSTRUMENTS = [
    # JSE — South Africa
    {"symbol": "NPN.JO",  "exchange_code": "JSE",  "name": "Naspers Limited",        "instrument_type": "equity", "currency_code": "ZAR", "country_iso3": "ZAF", "sector": "Technology",    "is_active": True},
    {"symbol": "SBK.JO",  "exchange_code": "JSE",  "name": "Standard Bank Group",    "instrument_type": "equity", "currency_code": "ZAR", "country_iso3": "ZAF", "sector": "Financials",    "is_active": True},
    {"symbol": "MTN.JO",  "exchange_code": "JSE",  "name": "MTN Group",              "instrument_type": "equity", "currency_code": "ZAR", "country_iso3": "ZAF", "sector": "Telecom",       "is_active": True},
    {"symbol": "SOL.JO",  "exchange_code": "JSE",  "name": "Sasol Limited",          "instrument_type": "equity", "currency_code": "ZAR", "country_iso3": "ZAF", "sector": "Energy",        "is_active": True},
    {"symbol": "BHP.JO",  "exchange_code": "JSE",  "name": "BHP Group",              "instrument_type": "equity", "currency_code": "ZAR", "country_iso3": "ZAF", "sector": "Materials",     "is_active": True},
    # NGX — Nigeria
    {"symbol": "DANGCEM.LG","exchange_code":"NGX", "name": "Dangote Cement",         "instrument_type": "equity", "currency_code": "NGN", "country_iso3": "NGA", "sector": "Materials",     "is_active": True},
    {"symbol": "MTNN.LG",  "exchange_code": "NGX", "name": "MTN Nigeria",            "instrument_type": "equity", "currency_code": "NGN", "country_iso3": "NGA", "sector": "Telecom",       "is_active": True},
    {"symbol": "GTCO.LG",  "exchange_code": "NGX", "name": "Guaranty Trust Holding", "instrument_type": "equity", "currency_code": "NGN", "country_iso3": "NGA", "sector": "Financials",    "is_active": True},
    {"symbol": "ZENITHBANK.LG","exchange_code":"NGX","name":"Zenith Bank",            "instrument_type": "equity", "currency_code": "NGN", "country_iso3": "NGA", "sector": "Financials",    "is_active": True},
    {"symbol": "ACCESS.LG","exchange_code": "NGX", "name": "Access Holdings",        "instrument_type": "equity", "currency_code": "NGN", "country_iso3": "NGA", "sector": "Financials",    "is_active": True},
    # BRVM — West Africa (XOF)
    {"symbol": "SNTS.BRVM","exchange_code": "BRVM","name": "Sonatel",                "instrument_type": "equity", "currency_code": "XOF", "country_iso3": "SEN", "sector": "Telecom",       "is_active": True},
    {"symbol": "ONTBV.BRVM","exchange_code":"BRVM","name": "Onatel Burkina Faso",    "instrument_type": "equity", "currency_code": "XOF", "country_iso3": "CIV", "sector": "Telecom",       "is_active": True},
    # Indices
    {"symbol": "^J203.JO", "exchange_code": "JSE",  "name": "JSE All Share Index",   "instrument_type": "index",  "currency_code": "ZAR", "country_iso3": "ZAF", "sector": None,            "is_active": True},
    {"symbol": "^NGSEINDX","exchange_code": "NGX",  "name": "NGX All Share Index",   "instrument_type": "index",  "currency_code": "NGN", "country_iso3": "NGA", "sector": None,            "is_active": True},
    # Forex
    {"symbol": "USDNGN=X", "exchange_code": "FOREX","name": "USD/NGN",               "instrument_type": "forex",  "currency_code": "NGN", "country_iso3": "NGA", "sector": None,            "is_active": True},
    {"symbol": "USDZAR=X", "exchange_code": "FOREX","name": "USD/ZAR",               "instrument_type": "forex",  "currency_code": "ZAR", "country_iso3": "ZAF", "sector": None,            "is_active": True},
    {"symbol": "USDXOF=X", "exchange_code": "FOREX","name": "USD/XOF",               "instrument_type": "forex",  "currency_code": "XOF", "country_iso3": "SEN", "sector": None,            "is_active": True},
    {"symbol": "EURUSD=X", "exchange_code": "FOREX","name": "EUR/USD",               "instrument_type": "forex",  "currency_code": "USD", "country_iso3": "USA", "sector": None,            "is_active": True},
    # Commodités
    {"symbol": "BZ=F",     "exchange_code": "FOREX","name": "Brent Crude Oil",       "instrument_type": "commodity","currency_code":"USD","country_iso3": "USA", "sector": "Energy",        "is_active": True},
    {"symbol": "GC=F",     "exchange_code": "FOREX","name": "Gold Futures",          "instrument_type": "commodity","currency_code":"USD","country_iso3": "USA", "sector": "Materials",     "is_active": True},
    {"symbol": "^VIX",     "exchange_code": "FOREX","name": "CBOE Volatility Index", "instrument_type": "index",  "currency_code": "USD", "country_iso3": "USA", "sector": None,            "is_active": True},
]


def seed_all(session: Session):
    """Peuple toutes les tables référentielles en gérant les contraintes d'unicité."""
    
    print("Seeding currencies...")
    for c in CURRENCIES:
        existing = session.query(Currency).filter_by(code=c["code"]).first()
        if existing:
            for k, v in c.items(): setattr(existing, k, v)
        else:
            session.add(Currency(**c))
    session.commit()
    print(f"  ✓ {len(CURRENCIES)} currencies")

    print("Seeding countries...")
    for c in COUNTRIES:
        existing = session.query(Country).filter_by(iso3=c["iso3"]).first()
        if existing:
            for k, v in c.items(): setattr(existing, k, v)
        else:
            session.add(Country(**c))
    session.commit()
    print(f"  ✓ {len(COUNTRIES)} countries")

    print("Seeding exchanges...")
    for e in EXCHANGES:
        existing = session.query(Exchange).filter_by(code=e["code"]).first()
        if existing:
            for k, v in e.items(): setattr(existing, k, v)
        else:
            session.add(Exchange(**e))
    session.commit()
    print(f"  ✓ {len(EXCHANGES)} exchanges")

    print("Seeding instruments...")
    for i in INSTRUMENTS:
        existing = session.query(Instrument).filter_by(symbol=i["symbol"]).first()
        if existing:
            for k, v in i.items(): setattr(existing, k, v)
        else:
            session.add(Instrument(**i))
    session.commit()
    print("\n✅ Référentiels peuplés. Les collecteurs peuvent maintenant insérer des données.")


if __name__ == "__main__":
    from src.database import get_db_session
    with get_db_session() as session:
        seed_all(session)
