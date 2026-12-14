# BazaarLab v8
    pip install -r requirements.txt
    python app.py        # open http://127.0.0.1:8000

Python 3.10+. Saved alphas stay in your browser. Block-built alphas are applied across a universe each day, then turned into portfolio weights.
Caveats: universes are today's approximate members (survivorship bias); overnight shorting of cash
equities is not possible in India, so market neutral is research only (or needs futures); indices
have no reliable volume and cannot be bought directly. Costs are a flat estimate. Not investment advice.


NSE snapshot source: github.com/BennyThadikaran/eod2_data (price only, no dividends; TMPV history before its demerger removed).
