import streamlit as st
import pandas as pd
import numpy as np
import yfinance as yf
import requests
import io

# --- Page Configuration ---
st.set_page_config(page_title="Damodaran-Style Valuation", layout="wide")
st.title("🎓 Comprehensive Valuation Tool (Damodaran Style)")
st.markdown("""
> *"Valuation is not a search for the true value, but a search for a value that you can justify with a narrative."* — Aswath Damodaran

This app auto-fetches **risk-free rates & equity risk premium** from Damodaran/Yahoo,
and lets you run **DCF (FCFF & FCFE)** and **Relative Valuation**.
""")

# --- DATA FETCHING ENGINE ---

@st.cache_data(ttl=24 * 3600)  # Cache data for 24 hours
def get_risk_free_rate():
    """Fetches the current 10-Year US Treasury Yield from Yahoo Finance (^TNX)."""
    try:
        treasury = yf.Ticker("^TNX")
        hist = treasury.history(period="1d")
        if not hist.empty:
            return float(hist["Close"].iloc[-1]) / 100.0  # TNX is quoted in %
        return 0.0425  # Fallback (4.25%)
    except Exception:
        return 0.0425


@st.cache_data(ttl=24 * 3600)
def get_damodaran_betas():
    """Fetches Industry Betas directly from Damodaran's Website."""
    url = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/betas.xls"
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        response = requests.get(url, headers=headers, timeout=20)
        response.raise_for_status()

        df = pd.read_excel(io.BytesIO(response.content), sheet_name=0, header=0)

        # Clean the data
        df = df.dropna(how="all")

        # Find the row that contains "Industry Name" to use as header
        header_row_idx = df[
            df.apply(lambda row: row.astype(str).str.contains("Industry Name").any(), axis=1)
        ].index

        if not header_row_idx.empty:
            header_idx = header_row_idx[0]
            df.columns = df.iloc[header_idx]
            df = df.iloc[header_idx + 1 :]

        # Keep only important columns (names may change; adjust if needed)
        df = df[["Industry Name", "Beta", "Cost of Equity", "Tax rate"]].dropna(how="any")

        # Convert numeric columns
        cols = ["Beta", "Cost of Equity", "Tax rate"]
        for c in cols:
            df[c] = pd.to_numeric(df[c], errors="coerce")

        df = df.dropna(subset=["Industry Name", "Beta"])
        return df.set_index("Industry Name")
    except Exception as e:
        st.sidebar.warning(f"Could not fetch Damodaran betas: {e}")
        return pd.DataFrame()


@st.cache_data(ttl=24 * 3600)
def get_damodaran_erp():
    """Fetches the Historical Implied ERP (Damodaran)."""
    url = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/histimpl.xls"
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        response = requests.get(url, headers=headers, timeout=20)
        response.raise_for_status()

        df = pd.read_excel(io.BytesIO(response.content), sheet_name=0)
        df = df.dropna(how="all")

        # Simple heuristic: take the last numeric value of the last column if < 1 (i.e. 4.5% as 0.045)
        last_val = df.iloc[-1, -1]
        if isinstance(last_val, (int, float)) and last_val < 1:
            return float(last_val)

        # Fallback if file structure changed
        return 0.045
    except Exception:
        return 0.045


# --- LOAD DATA ---
with st.spinner("Fetching live data from Yahoo Finance & NYU Stern..."):
    rf_market = get_risk_free_rate()
    erp_market = get_damodaran_erp()
    industry_data = get_damodaran_betas()

# --- SIDEBAR: Global Assumptions ---
st.sidebar.header("1. Live Market Inputs (Auto-Fetched)")
st.sidebar.metric("Risk-Free Rate (10y Treasury)", f"{rf_market:.2%}")
st.sidebar.metric("Implied ERP (Damodaran)", f"{erp_market:.2%}")

# Industry selection to pre-fill beta & tax
st.sidebar.header("2. Industry Selection (Damodaran Betas)")
if not industry_data.empty:
    selected_industry = st.sidebar.selectbox(
        "Choose Target Industry", industry_data.index.unique()
    )
    ind_stats = industry_data.loc[selected_industry]
    default_beta = float(ind_stats["Beta"])
    default_tax = float(ind_stats.get("Tax rate", 0.25))  # assume decimal
else:
    st.sidebar.info("Industry beta dataset unavailable – using manual defaults.")
    selected_industry = "Custom"
    default_beta = 1.10
    default_tax = 0.25

# Risk & discount rate inputs – default to live rf & ERP + industry tax/beta
st.sidebar.header("3. Risk & Discount Rate Inputs")
st.sidebar.caption("Builds your Cost of Equity & Capital from the bottom up.")

rf_rate = (
    st.sidebar.number_input(
        "Risk-Free Rate (%)",
        value=float(round(rf_market * 100, 2)),
        help="Typically the 10-year Govt Bond Rate",
    )
    / 100.0
)
erp = (
    st.sidebar.number_input(
        "Equity Risk Premium (ERP) (%)",
        value=float(round(erp_market * 100, 2)),
        help="Premium stocks earn over risk-free rate",
    )
    / 100.0
)
beta = st.sidebar.number_input(
    "Beta (Levered)",
    value=float(round(default_beta, 2)),
    help="Measure of relative risk",
)
pre_tax_cost_of_debt = (
    st.sidebar.number_input("Pre-tax Cost of Debt (%)", value=6.0) / 100.0
)
tax_rate = (
    st.sidebar.number_input(
        "Marginal Tax Rate (%)",
        value=float(round(default_tax * 100, 1)),
    )
    / 100.0
)
debt_to_capital = (
    st.sidebar.slider("Debt Ratio (D / (D+E)) %", 0, 90, 20) / 100.0
)

# Calculate Discount Rates
cost_of_equity = rf_rate + beta * erp
after_tax_cost_of_debt = pre_tax_cost_of_debt * (1 - tax_rate)
wacc = (cost_of_equity * (1 - debt_to_capital)) + (after_tax_cost_of_debt * debt_to_capital)

st.sidebar.markdown("---")
st.sidebar.metric(label="Calculated Cost of Equity (Ke)", value=f"{cost_of_equity:.1%}")
st.sidebar.metric(label="Calculated WACC", value=f"{wacc:.1%}")

# --- Methodology Selector ---
methodology = st.selectbox(
    "Select Valuation Methodology",
    ("DCF: FCFF (Firm Valuation)", "DCF: FCFE (Equity Valuation)", "Relative Valuation (Multiples)"),
)

st.divider()

# --- HELPER FUNCTIONS ---
def calculate_terminal_value(final_cf, g_stable, discount_rate, rf_for_cap):
    """
    Damodaran Constraint: Stable growth cannot exceed Risk Free Rate.
    Returns: (terminal_value, effective_g, error_msg)
    """
    effective_g = min(g_stable, rf_for_cap)

    if discount_rate <= effective_g:
        return 0.0, effective_g, "Error: Discount Rate <= Growth Rate for terminal value."

    val = (final_cf * (1 + effective_g)) / (discount_rate - effective_g)
    return val, effective_g, None


# --- MAIN LOGIC ---

# 1. FCFF (Firm Valuation)
if methodology == "DCF: FCFF (Firm Valuation)":
    st.subheader("🏛️ Free Cash Flow to Firm (FCFF)")
    st.info("Values the operating assets of the firm. Best for firms with changing leverage or high debt.")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.markdown("#### Current Fundamentals")
        ebit = st.number_input("Current EBIT", value=100.0)
        current_roic = st.number_input("Current ROIC (%)", value=15.0) / 100.0

    with col2:
        st.markdown("#### High Growth Phase (Next 5–10 yrs)")
        growth_years = int(
            st.number_input("Length of High Growth (Years)", min_value=1, value=5)
        )
        reinvestment_rate_input = (
            st.slider(
                "Reinvestment Rate (%)",
                0,
                100,
                50,
                help="How much of NOPAT is plowed back?",
            )
            / 100.0
        )

        # Implied growth = ROIC * Reinvestment
        implied_growth = current_roic * reinvestment_rate_input
        st.metric(label="Implied Growth (ROIC × Reinv)", value=f"{implied_growth:.1%}")

    with col3:
        st.markdown("#### Stable Growth Phase (Terminal)")
        terminal_roic = (
            st.number_input(
                "Stable Period ROIC (%)",
                value=10.0,
                help="Should converge toward WACC in long run",
            )
            / 100.0
        )
        terminal_growth_input = st.number_input("Target Stable Growth (%)", value=3.0) / 100.0

        stable_reinvestment = (
            terminal_growth_input / terminal_roic if terminal_roic > 0 else 0.0
        )
        st.caption(f"Implied Stable Reinvestment: {stable_reinvestment:.1%}")
        if stable_reinvestment > 1:
            st.warning(
                "Implied stable reinvestment exceeds 100% of NOPAT – check ROIC / growth assumptions."
            )

    st.markdown("#### Adjustments (Bridge to Equity)")
    acol1, acol2, acol3 = st.columns(3)
    cash = acol1.number_input("Cash & Non-Operating Assets", value=50.0)
    debt_value = acol2.number_input("Market Value of Debt", value=200.0)
    minority_interests = acol3.number_input(
        "Minority Interests / Options",
        value=10.0,
        help="Subtract value of ESOPs and minority stakes",
    )
    shares = st.number_input(
        "Shares Outstanding (Millions)",
        value=20.0,
        min_value=0.1,
    )

    if st.button("Calculate Intrinsic Value (FCFF)"):
        # 1. Base Year NOPAT
        nopat = ebit * (1 - tax_rate)

        # 2. Projection Phase
        future_fcffs_pv = []
        data_rows = []

        current_nopat = nopat

        st.write("---")
        st.write("#### 📅 Year-by-Year Forecast (FCFF)")

        for yr in range(1, growth_years + 1):
            current_nopat = current_nopat * (1 + implied_growth)
            reinvestment = current_nopat * reinvestment_rate_input
            fcff = current_nopat - reinvestment

            df = 1 / ((1 + wacc) ** yr)
            pv = fcff * df

            future_fcffs_pv.append(pv)
            data_rows.append([yr, current_nopat, reinvestment, fcff, pv])

        # Display forecast table
        st.table(
            {
                "Year": [r[0] for r in data_rows],
                "NOPAT": [f"{r[1]:,.1f}" for r in data_rows],
                "Reinvestment": [f"{r[2]:,.1f}" for r in data_rows],
                "FCFF": [f"{r[3]:,.1f}" for r in data_rows],
                "PV @ WACC": [f"{r[4]:,.1f}" for r in data_rows],
            }
        )

        sum_pv_growth = sum(future_fcffs_pv)

        # 3. Terminal Value Calculation
        last_fcff = data_rows[-1][3]
        term_val_raw, used_g, term_error = calculate_terminal_value(
            last_fcff, terminal_growth_input, wacc, rf_rate
        )

        if term_error:
            st.error(term_error)

        if used_g < terminal_growth_input:
            st.warning(
                f"⚠️ Note: Terminal growth capped at Risk-Free Rate ({rf_rate:.1%}) per Damodaran's rule."
            )

        pv_terminal = term_val_raw / ((1 + wacc) ** growth_years)

        # 4. Final Bridge
        operating_asset_value = sum_pv_growth + pv_terminal
        equity_value = operating_asset_value + cash - debt_value - minority_interests
        value_per_share = equity_value / shares

        res_col1, res_col2 = st.columns(2)
        with res_col1:
            st.metric("Estimated Value / Share", f"${value_per_share:,.2f}")
            st.write(f"**PV of Growth Period:** ${sum_pv_growth:,.1f}")
            st.write(f"**PV of Terminal Value:** ${pv_terminal:,.1f}")
        with res_col2:
            st.write(f"**Enterprise Value (Operating Assets):** ${operating_asset_value:,.1f}")
            st.write(f"+ Cash: ${cash:,.1f}")
            st.write(f"- Debt: ${debt_value:,.1f}")
            st.write(f"- Options/Minority: ${minority_interests:,.1f}")
            st.write(f"**= Equity Value:** ${equity_value:,.1f}")

# 2. FCFE (Equity Valuation)
elif methodology == "DCF: FCFE (Equity Valuation)":
    st.subheader("📈 Free Cash Flow to Equity (FCFE)")
    st.info("Values equity directly by stripping out debt payments and adding net borrowing.")

    col1, col2 = st.columns(2)
    with col1:
        net_income = st.number_input("Net Income (Base Year)", value=100.0)
        current_roe = st.number_input("Current ROE (%)", value=18.0) / 100.0
        equity_reinv_rate = (
            st.slider(
                "Equity Reinvestment Rate (%)",
                0,
                100,
                40,
                help="(CapEx - Depr + Chg WC - Net Debt Issues) / Net Income",
            )
            / 100.0
        )

    with col2:
        growth_years = int(
            st.number_input("High Growth Years", min_value=1, value=5)
        )
        stable_growth = st.number_input("Stable Growth (%)", value=3.0) / 100.0
        shares = st.number_input("Shares Outstanding (Millions)", min_value=0.1, value=20.0)

    implied_equity_growth = current_roe * equity_reinv_rate
    st.metric("Implied Equity Growth (ROE × Reinv)", f"{implied_equity_growth:.1%}")

    if st.button("Calculate FCFE Value"):
        current_ni = net_income
        pv_fcfes = 0.0

        for i in range(1, growth_years + 1):
            current_ni *= (1 + implied_equity_growth)
            fcfe = current_ni * (1 - equity_reinv_rate)
            pv_fcfes += fcfe / ((1 + cost_of_equity) ** i)

        # Terminal
        last_fcfe = current_ni * (1 - equity_reinv_rate)
        eff_stable_g = min(stable_growth, rf_rate)

        denom = cost_of_equity - eff_stable_g
        if denom <= 0:
            st.error(
                "Cost of equity must exceed stable growth for terminal value to be valid."
            )
        else:
            term_val = (last_fcfe * (1 + eff_stable_g)) / denom
            pv_term = term_val / ((1 + cost_of_equity) ** growth_years)

            total_equity = pv_fcfes + pv_term
            pps = total_equity / shares

            st.success(f"Value Per Share: ${pps:,.2f}")
            if stable_growth > rf_rate:
                st.warning(
                    f"⚠️ Terminal growth was capped at Risk-Free Rate {rf_rate:.1%}"
                )

# 3. Relative Valuation
elif methodology == "Relative Valuation (Multiples)":
    st.subheader("⚖️ Relative Valuation & Fundamentals")
    st.info("Checks if the market multiple makes sense given the company's fundamentals.")

    mult_type = st.selectbox("Metric", ["PE Ratio", "EV/EBITDA", "PBV Ratio"])

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("#### Peer Comparison")
        peer_median = st.number_input(f"Industry Average {mult_type}", value=15.0)
        company_metric = st.number_input(
            f"Company Metric (EPS / EBITDA / BV per share)", value=5.0
        )

    with col2:
        st.markdown("#### Fundamental Drivers")
        if mult_type == "PE Ratio":
            g_expected = st.number_input("Expected Growth (%)", value=8.0) / 100.0
            payout = st.number_input("Payout Ratio (%)", value=40.0) / 100.0

            # Justified PE = (Payout * (1+g)) / (Ke - g)
            denom = cost_of_equity - g_expected
            if denom > 0:
                justified_pe = (payout * (1 + g_expected)) / denom
                st.metric(
                    "Justified PE (Fundamental)",
                    f"{justified_pe:.1f}x",
                    delta=justified_pe - peer_median,
                )

                if justified_pe < peer_median:
                    st.error("Stock might be **overvalued** compared to fundamentals.")
                else:
                    st.success("Stock might be **undervalued** compared to fundamentals.")
            else:
                st.warning("Growth rate equals/exceeds Cost of Equity – PE formula invalid.")

        else:
            st.caption(
                "For EV/EBITDA & PBV, you can still compare company vs peer multiple, "
                "but a full 'justified' formula is not implemented here."
            )

    if st.button("Valuation (Relative)"):
        market_price = company_metric * peer_median
        st.write(f"**Implied Price based on Peer Group ({mult_type}):** ${market_price:,.2f}")

# --- OPTIONAL: Industry Beta Snapshot at bottom ---
st.markdown("---")
st.subheader("📊 Industry Beta Snapshot (Damodaran)")
if not industry_data.empty:
    st.dataframe(
        industry_data.style.format(
            {"Beta": "{:.2f}", "Tax rate": "{:.1%}", "Cost of Equity": "{:.2%}"}
        )
    )
else:
    st.info("No industry beta data available in this session.")
