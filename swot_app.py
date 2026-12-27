"""SWOT dashboard. Run:  streamlit run swot_app.py
Personal study use only. Check each website's terms before automated access."""
import html, re
import xml.etree.ElementTree as ET
import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup

BASE = "https://www.screener.in"
UA = {"User-Agent": "Mozilla/5.0"}
Q = {"Strength": "#d9f2e3", "Weakness": "#fde0dc", "Opportunity": "#dcebff", "Threat": "#fff0c9"}

def get(url, **params):
    r = requests.get(url, params=params, headers=UA, timeout=20)
    r.raise_for_status()
    return r

def num(text):
    try:
        return float(re.sub(r"[,%₹\s]|Cr\.", "", text))
    except ValueError:
        return None

def row(soup, section, label):
    """Numbers from one row of a Screener table, oldest first."""
    for tr in soup.select(f"#{section} table tbody tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if cells and cells[0].rstrip(" +").lower() == label.lower():
            return [v for v in map(num, cells[1:]) if v is not None]
    return []

@st.cache_data(ttl=3600)
def fetch(path):
    soup = BeautifulSoup(get(BASE + path).text, "html.parser")
    if not row(soup, "profit-loss", "Sales") and "consolidated" in path:
        path = path.replace("consolidated/", "")
        soup = BeautifulSoup(get(BASE + path).text, "html.parser")
    top = {}
    for li in soup.select("#top-ratios li"):
        n, v = li.select_one(".name"), li.select_one(".number")
        if n and v:
            top[n.get_text(strip=True)] = num(v.get_text())
    growth = {}
    for t in soup.select("table.ranges-table"):
        title = t.find("th").get_text(strip=True)
        for tr in t.find_all("tr"):
            td = [c.get_text(strip=True) for c in tr.find_all("td")]
            if len(td) == 2:
                growth[(title, td[0].rstrip(":"))] = num(td[1])
    d = {k: row(soup, s, k) for s, k in [
        ("profit-loss", "Sales"), ("profit-loss", "OPM %"), ("profit-loss", "Interest"),
        ("profit-loss", "Operating Profit"), ("balance-sheet", "Borrowings"),
        ("balance-sheet", "Equity Capital"), ("balance-sheet", "Reserves"),
        ("cash-flow", "Cash from Operating Activity"), ("profit-loss", "Net Profit"),
        ("ratios", "Debtor Days"), ("shareholding", "Promoters")]}
    pros = [li.get_text(strip=True) for li in soup.select(".pros li")]
    cons = [li.get_text(strip=True) for li in soup.select(".cons li")]
    return top, growth, d, pros, cons

def analyse(top, growth, d, pros, cons):
    pts = []
    def add(q, text, impact=3, source="Screener ratios"):
        pts.append(dict(Quadrant=q, Point=text, Source=source, Impact=impact, Likelihood=4))
    def judge(value, good, bad, label, unit="%", impact=4):
        if value is None:
            return
        if value >= good:
            add("Strength", f"{label} is healthy at {value:.1f}{unit}", impact)
        elif value <= bad:
            add("Weakness", f"{label} is low at {value:.1f}{unit}", impact)

    judge(top.get("ROCE"), 15, 10, "ROCE", impact=5)
    judge(top.get("ROE"), 15, 8, "ROE")
    judge(growth.get(("Compounded Sales Growth", "3 Years")), 12, 5, "3-year sales CAGR")
    judge(growth.get(("Compounded Profit Growth", "3 Years")), 15, 5, "3-year profit CAGR")

    last = lambda k: d[k][-1] if d.get(k) else None
    debt, eq, res = last("Borrowings"), last("Equity Capital"), last("Reserves")
    if debt is not None and eq is not None and res is not None and eq + res > 0:
        de = debt / (eq + res)
        if de < 0.5: add("Strength", f"Low debt-equity of {de:.2f}", 4)
        elif de > 1.5: add("Weakness", f"High debt-equity of {de:.2f}", 5)
    op, intr = last("Operating Profit"), last("Interest")
    if op is not None and intr and op / intr < 3:
        add("Threat", f"Operating profit covers interest only {op/intr:.1f} times", 5)
    cfo, pat = d["Cash from Operating Activity"][-3:], d["Net Profit"][-4:]
    # Screener P&L ends with a TTM column, cash flow does not
    pat = pat[:-1] if len(pat) == 4 else pat
    if cfo and pat and sum(pat) > 0:
        r = sum(cfo) / sum(pat)
        if r >= 1: add("Strength", f"Operating cash flow is {r:.1f}x profit (about 3 years)", 4)
        elif r < 0.7: add("Weakness", f"Weak cash conversion: {r:.1f}x profit", 4)
    pr = d["Promoters"]
    if len(pr) > 1 and abs(pr[-1] - pr[0]) >= 2:
        up = pr[-1] > pr[0]
        add("Strength" if up else "Threat",
            f"Promoter holding {'rose' if up else 'fell'} from {pr[0]}% to {pr[-1]}%", 3)
    for p in pros: add("Strength", p, 3, "Screener pros")
    for c in cons: add("Weakness", c, 3, "Screener cons")
    return pts

def news(name):
    """Google News headlines, sorted by crude keyword matching. Verify each one."""
    out = []
    groups = {"Opportunity": "order|expan|capex|approval|launch|wins|demand|PLI|acqui",
              "Threat": "probe|penalty|fraud|downgrade|falls|decline|tariff|strike|dumping|resign"}
    try:
        xml = get("https://news.google.com/rss/search", q=f'"{name}"', hl="en-IN",
                  gl="IN", ceid="IN:en").content
        for item in ET.fromstring(xml).findall(".//item")[:40]:
            title = item.findtext("title", "")
            for q, words in groups.items():
                if re.search(rf"\b({words})", title, re.I):
                    out.append(dict(Quadrant=q, Point=title, Source="News",
                                    Impact=3, Likelihood=3))
                    break
    except Exception as e:
        st.warning(f"News could not be loaded: {e}")
    return out[:10]

st.set_page_config("SWOT dashboard", "📊", layout="wide")
st.title("📊 Company SWOT dashboard")
query = st.text_input("Company name", placeholder="e.g. Tata Steel")

if query:
    try:
        hits = get(BASE + "/api/company/search/", q=query).json()
        hits = [h for h in hits if str(h.get("url", "")).startswith("/company/")
                and "search" not in h["url"]]
    except Exception as e:
        st.error(f"Screener search failed: {e}"); st.stop()
    if not hits:
        st.error("No company found. Try a shorter name."); st.stop()
    pick = st.selectbox("Select the company", hits, format_func=lambda h: h["name"])
    if st.button("Build SWOT", type="primary"):
        try:
            data = fetch(pick["url"])
        except Exception as e:
            st.error(f"Could not read Screener: {e}"); st.stop()
        st.session_state.result = (pick, data, analyse(*data) + news(pick["name"]))

if "result" in st.session_state:
    pick, (top, growth, d, pros, cons), pts = st.session_state.result
    st.header(pick["name"])
    cols = st.columns(5)
    for c, k in zip(cols, ["Market Cap", "Current Price", "Stock P/E", "ROCE", "ROE"]):
        c.metric(k, "NA" if top.get(k) is None else f"{top[k]:,.1f}")

    st.subheader("Review and add points")
    st.caption("Edit, delete or add rows: competitors, demand trends, PESTLE, supply chain, "
               "technology, talent, governance, brand. Priority = Impact × Likelihood (1–5 each).")
    df = st.data_editor(
        pd.DataFrame(pts, columns=["Quadrant", "Point", "Source", "Impact", "Likelihood"]),
        num_rows="dynamic", use_container_width=True, key="ed" + pick["url"],
        column_config={
            "Quadrant": st.column_config.SelectboxColumn(options=list(Q), required=True),
            "Impact": st.column_config.NumberColumn(min_value=1, max_value=5, default=3),
            "Likelihood": st.column_config.NumberColumn(min_value=1, max_value=5, default=3)})
    df = df.dropna(subset=["Quadrant", "Point"]).fillna({"Impact": 3, "Likelihood": 3})
    df["Priority"] = df.Impact * df.Likelihood
    df = df.sort_values("Priority", ascending=False)

    left, right = st.columns(2)
    for i, (q, colour) in enumerate(Q.items()):
        items = "".join(f"<li>{html.escape(str(r.Point))} <b>({int(r.Priority)})</b></li>"
                        for r in df[df.Quadrant == q].head(7).itertuples())
        (left if i % 2 == 0 else right).markdown(
            f"<div style='background:{colour};color:#14213d;padding:16px;border-radius:12px;"
            f"margin-bottom:14px'><h4 style='color:#14213d'>{q}</h4>"
            f"<ul>{items or '<li>Nothing found. Add your own.</li>'}</ul></div>",
            unsafe_allow_html=True)

    st.subheader("TOWS pairings")
    best = lambda q: next(iter(df[df.Quadrant == q].Point), "add a point")
    for a, b, action in [("Strength", "Opportunity", "SO: use the strength to capture it"),
                         ("Weakness", "Opportunity", "WO: fix the gap to capture it"),
                         ("Strength", "Threat", "ST: use the strength as a defence"),
                         ("Weakness", "Threat", "WT: reduce the exposure")]:
        with st.expander(action, expanded=True):
            st.write(f"{a}: {best(a)}")
            st.write(f"{b}: {best(b)}")

    st.subheader("Stock market tips")
    score = lambda q: df[df.Quadrant == q].Priority.sum()
    good, bad = score("Strength") + score("Opportunity"), score("Weakness") + score("Threat")
    share = good / (good + bad) if good + bad else 0.5
    if share >= 0.65: st.success("Positives dominate. Study valuation before deciding.")
    elif share >= 0.45: st.warning("Mixed picture. Keep on a watchlist and track the weak points.")
    else: st.error("Risks dominate. Be cautious until they improve.")
    if (top.get("Stock P/E") or 0) > 40:
        st.write("P/E is above 40: compare with peers and the company's own history.")
    st.write("Check peers, read the annual report and auditor's report, size positions "
             "sensibly and avoid acting on one headline.")
    st.caption("Rule-based screen for learning, not investment advice. Thresholds do not "
               "suit banks, NBFCs or insurers.")
    st.download_button("Download points (CSV)", df.to_csv(index=False), "swot.csv")
