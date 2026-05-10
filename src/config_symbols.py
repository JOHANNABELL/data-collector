"""
Référentiel des symboles yfinance corrects pour les marchés africains.
Mise à jour quand un symbole change ou meurt.
"""

YFINANCE_SYMBOLS = {
    # Prix equity JSE
    "equity_jse": [
        "NPN.JO", "SBK.JO", "MTN.JO", "SOL.JO", "BHP.JO",
        "FSR.JO", "AGL.JO", "ABG.JO", "DSY.JO", "REM.JO",
    ],
    # Prix equity NGX (disponibles via yfinance, partiels)
    "equity_ngx": [
        "DANGCEM.LG", "MTNN.LG", "AIRTELAFRI.LG",
        "GTCO.LG", "ZENITHBANK.LG", "ACCESS.LG",
    ],
    # Forex
    "forex": [
        "USDNGN=X", "USDZAR=X", "USDXOF=X",
        "USDKES=X", "USDGHS=X", "EURUSD=X",
        "USDMAD=X", "USDEGP=X",
    ],
    # Indices africains — SYMBOLES VÉRIFIÉS
    "indices": {
        "^J203.JO":   "JSE All Share",           # ✅ Fonctionne
        "^NGSEINDX":  "NGX All Share",            # ✅ Fonctionne
        # "^EGX30":  MORT → utiliser alternative :
        "EGXOIL.CA":  "EGX Oil & Gas Index",      # Alternative EGX
        # Si ^EGX30 toujours mort, utiliser:
        "EGX30.CA":   "Egypt EGX30 (alt)",        # À tester
    },
    # Commodités et sentiment global
    "global": [
        "BZ=F",    # Brent Crude — driver NGN critique
        "CL=F",    # WTI
        "GC=F",    # Gold — corrélé ZAR
        "NG=F",    # Natural Gas
        "^VIX",    # Peur globale — drain marchés émergents
    ],
}

# URL CORRECTE de Mansa Markets (bug corrigé)
MANSA_BASE_URL = "https://mansaapi.com/api/v1/markets"
# ❌ FAUSSE : "https://api.mansamarkets.com"  ← DNS fail
# ✅ CORRECTE : "https://mansaapi.com/api/v1/markets"

# Collecte quotidienne des prix (via yfinance)
DAILY_PRICE_SYMBOLS = (
    YFINANCE_SYMBOLS["equity_jse"] +
    YFINANCE_SYMBOLS["equity_ngx"] +
    YFINANCE_SYMBOLS["forex"] +
    list(YFINANCE_SYMBOLS["indices"].keys()) +
    YFINANCE_SYMBOLS["global"]
)
