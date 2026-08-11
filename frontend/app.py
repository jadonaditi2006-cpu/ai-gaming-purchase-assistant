"""
Streamlit frontend - talks to the FastAPI backend over HTTP.
Run with:  streamlit run frontend/app.py
(Keep `uvicorn main:app --reload` running in another terminal first.)

Field mappings below match the ACTUAL module outputs:
  - price_comparison/comparator.py -> cheapest_offer()
  - discount_prediction/predictor.py -> predict()
  - giveaway_tracker/tracker.py -> get_active_giveaways()  (raw GamerPower schema)
  - recommendations/engine.py -> recommend_by_text()
  - seller_analyzer/trust_score.py -> analyze_seller()
"""
import requests
import streamlit as st
import plotly.graph_objects as go

API = "http://127.0.0.1:8000/api"

st.set_page_config(page_title="GamerScout AI", page_icon="🎮", layout="wide")

# ----------------------------------------------------------------------------
# GLOBAL STYLES
# ----------------------------------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@500;600;700&family=Inter:wght@400;500;600&display=swap');

html, body, [class*="css"]  { font-family: 'Inter', sans-serif; }
h1, h2, h3 { font-family: 'Poppins', sans-serif; }

.stApp {
    background: radial-gradient(circle at 10% 0%, #161b2e 0%, #0b0e1a 55%, #0b0e1a 100%);
}

.hero {
    background: linear-gradient(120deg, #7c3aed 0%, #db2777 55%, #f97316 100%);
    padding: 28px 32px;
    border-radius: 18px;
    margin-bottom: 22px;
    box-shadow: 0 10px 30px rgba(124, 58, 237, 0.25);
}
.hero h1 { color: white; margin: 0; font-size: 34px; }
.hero p { color: rgba(255,255,255,0.85); margin: 6px 0 0 0; font-size: 15px; }

.card {
    background: #151a2e;
    border: 1px solid #262c47;
    border-radius: 16px;
    padding: 20px 22px;
    margin-bottom: 14px;
    box-shadow: 0 4px 18px rgba(0,0,0,0.25);
    transition: transform 0.15s ease, border-color 0.15s ease;
}
.card:hover { transform: translateY(-2px); border-color: #7c3aed; }

.card-title { font-family:'Poppins',sans-serif; font-size:21px; font-weight:600; color:#f1f2f8; margin-bottom:6px;}
.card-sub   { color:#9ca3c0; font-size:15px; margin-bottom:10px;}
.price-tag  { font-size:30px; font-weight:700; color:#4ade80; }
.strike     { text-decoration:line-through; color:#6b7280; font-size:14px; margin-left:8px;}
.giveaway-img { width:100%; border-radius:12px; margin-bottom:10px; object-fit:cover; height:130px;}

.badge { display:inline-block; padding:5px 14px; border-radius:999px; font-size:14px; font-weight:600; }
.badge-green  { background:rgba(74,222,128,0.15); color:#4ade80; border:1px solid rgba(74,222,128,0.4);}
.badge-red    { background:rgba(248,113,113,0.15); color:#f87171; border:1px solid rgba(248,113,113,0.4);}
.badge-yellow { background:rgba(250,204,21,0.15); color:#facc15; border:1px solid rgba(250,204,21,0.4);}
.badge-purple { background:rgba(167,139,250,0.15); color:#a78bfa; border:1px solid rgba(167,139,250,0.4);}
.badge-gray   { background:rgba(156,163,192,0.15); color:#9ca3c0; border:1px solid rgba(156,163,192,0.4);}

[data-testid="stSidebar"] { background:#0d1120; border-right:1px solid #1f2540;}
.sidebar-chip {
    display:inline-block; background:#1a1f38; color:#c3c7de; padding:5px 12px;
    border-radius:10px; font-size:13px; margin:3px 4px 3px 0; border:1px solid #262c47;
}

.stat-box { text-align:center; padding:14px; }
.stat-num { font-size:26px; font-weight:700; color:#f1f2f8; font-family:'Poppins',sans-serif;}
.stat-label { font-size:14px; color:#9ca3c0; text-transform:uppercase; letter-spacing:.05em;}

hr { border-color:#1f2540; }
</style>
""", unsafe_allow_html=True)

# ----------------------------------------------------------------------------
# HELPERS
# ----------------------------------------------------------------------------
@st.cache_data(ttl=86400)
def _absolute_url(url):
    """CheapShark sometimes returns relative image paths - make sure we always have a full URL."""
    if not url:
        return None
    if url.startswith("http"):
        return url
    return f"https://www.cheapshark.com{url if url.startswith('/') else '/' + url}"

def get_store_map():
    """CheapShark storeID -> {name, icon}. Falls back to common IDs if the API is unreachable."""
    fallback = {
        "1": {"name": "Steam", "icon": None}, "2": {"name": "GamersGate", "icon": None},
        "3": {"name": "GreenManGaming", "icon": None}, "7": {"name": "GOG", "icon": None},
        "8": {"name": "Origin", "icon": None}, "11": {"name": "Humble Store", "icon": None},
        "13": {"name": "Uplay", "icon": None}, "15": {"name": "Fanatical", "icon": None},
        "21": {"name": "WinGameStore", "icon": None}, "23": {"name": "GOG", "icon": None},
        "25": {"name": "Epic Games Store", "icon": None}, "27": {"name": "Gamesplanet", "icon": None},
    }
    try:
        resp = requests.get("https://www.cheapshark.com/api/1.0/stores", timeout=5)
        resp.raise_for_status()
        return {
            s["storeID"]: {"name": s["storeName"], "icon": _absolute_url(s.get("images", {}).get("icon"))}
            for s in resp.json()
        }
    except Exception:
        return fallback

def store_name(store_id):
    return get_store_map().get(str(store_id), {}).get("name", f"Store #{store_id}")

def store_icon(store_id):
    return get_store_map().get(str(store_id), {}).get("icon")

def gauge(value, title, color="#a78bfa"):
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=value,
        number={"suffix": "%", "font": {"size": 34, "color": "#f1f2f8"}},
        title={"text": title, "font": {"size": 14, "color": "#9ca3c0"}},
        gauge={
            "axis": {"range": [0, 100], "tickcolor": "#4b5170"},
            "bar": {"color": color, "thickness": 0.35},
            "bgcolor": "#151a2e",
            "borderwidth": 0,
            "steps": [
                {"range": [0, 33], "color": "#3d1f2e"},
                {"range": [33, 66], "color": "#3d341a"},
                {"range": [66, 100], "color": "#1a3d2a"},
            ],
        },
    ))
    fig.update_layout(height=230, margin=dict(l=20, r=20, t=40, b=10),
                       paper_bgcolor="rgba(0,0,0,0)", font_color="#f1f2f8")
    st.plotly_chart(fig, use_container_width=True)

def price_position_chart(stats: dict):
    """Horizontal bar showing current price relative to historical low/(average)/high."""
    if stats.get("average") is not None:
        labels = ["Lowest", "Average", "Current", "Highest"]
        values = [stats["lowest"], stats["average"], stats["current"], stats["highest"]]
        colors = ["#4ade80", "#a78bfa", "#f97316", "#f87171"]
    else:
        labels = ["Lowest", "Current", "Highest"]
        values = [stats["lowest"], stats["current"], stats["highest"]]
        colors = ["#4ade80", "#f97316", "#f87171"]
    fig = go.Figure(go.Bar(
        x=values, y=labels, orientation="h",
        marker_color=colors, text=[f"₹{v}" for v in values], textposition="outside",
    ))
    fig.update_layout(
        height=220, margin=dict(l=10, r=30, t=20, b=10),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font_color="#e6e8f2", xaxis=dict(showgrid=False), yaxis=dict(showgrid=False),
    )
    st.plotly_chart(fig, use_container_width=True)

def raw_expander(data):
    with st.expander("🔍 View raw API response"):
        st.json(data)

PLATFORM_ICONS = {
    "epic-games-store": "🟣", "epic games store": "🟣",
    "steam": "🔵", "gog": "🟠", "pc": "🖥️",
    "prime gaming": "🟡", "ubisoft": "⚪",
}

def platform_icon(name: str):
    return PLATFORM_ICONS.get(str(name).lower().strip(), "🎮")

VERDICT_STYLE = {
    "BUY_NOW":  ("badge-green", "✅ BUY NOW"),
    "WAIT":     ("badge-yellow", "⏳ WAIT FOR A SALE"),
    "NOT_ENOUGH_DATA": ("badge-gray", "❓ NOT ENOUGH DATA"),
    "TRUSTED":  ("badge-green", "✅ Trusted Seller"),
    "CAUTION":  ("badge-yellow", "⚠️ Proceed with Caution"),
    "HIGH_RISK": ("badge-red", "🚫 High Risk Seller"),
}

# ----------------------------------------------------------------------------
# SIDEBAR  (informational only — not meant to be clickable)
# ----------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🎮 AI Gaming Purchase Assistant")
    st.caption("Smarter buying decisions, powered by AI")
    st.markdown("---")
    st.markdown("**Stores covered**")
    stores = ["Steam", "Epic Games Store", "GOG", "Fanatical", "Humble Bundle", "GreenManGaming"]
    st.markdown("".join(f"<span class='sidebar-chip'>{s}</span>" for s in stores), unsafe_allow_html=True)
    st.markdown("---")
    st.markdown("**Giveaway platforms tracked**")
    platforms = ["Epic Games Store", "Steam", "GOG", "PC"]
    st.markdown(
        "".join(f"<span class='sidebar-chip'>{platform_icon(p)} {p}</span>" for p in platforms),
        unsafe_allow_html=True,
    )
    st.markdown("---")
    st.caption("Backend: FastAPI  •  Frontend: Streamlit\nAI: Sentence-Transformers + Plotly")

# ----------------------------------------------------------------------------
# HERO HEADER
# ----------------------------------------------------------------------------
hero_html = (
    '<div class="hero">'
    '<h1>🎮 GamerScout AI</h1>'
    '<p>Compare prices, predict discounts, verify sellers, and never miss a free game again.</p>'
    '</div>'
)
st.markdown(hero_html, unsafe_allow_html=True)

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
    ["💰 Price Comparison", "📉 Discount Prediction", "🎁 Free Giveaways",
     "🧠 Recommendations", "🛡️ Seller Trust", "❤️ Wishlist"]
)

# ----------------------------------------------------------------------------
# TAB 1 — PRICE COMPARISON   (fields: title, store_id, price, retail_price,
#                              savings_percent, deal_id)
# ----------------------------------------------------------------------------
with tab1:
    st.subheader("Best Deal Finder")
    col1, col2 = st.columns([3, 1])
    with col1:
        title = st.text_input("Game title", "Hollow Knight")
    with col2:
        st.write("")
        st.write("")
        search = st.button("🔍 Compare prices", use_container_width=True)

    if search:
        with st.spinner("Finding matching games..."):
            r = requests.get(f"{API}/price-comparison-candidates/{title}")
        candidates = r.json() if r.ok else []
        st.session_state["pc_candidates"] = candidates
        st.session_state["pc_selected_id"] = candidates[0]["game_id"] if candidates else None

    candidates = st.session_state.get("pc_candidates")
    if candidates:
        if len(candidates) > 1:
            options = {c["title"]: c["game_id"] for c in candidates}
            choice = st.selectbox("Multiple matches found — which one did you mean?", list(options.keys()))
            st.session_state["pc_selected_id"] = options[choice]

        selected_id = st.session_state.get("pc_selected_id")
        with st.spinner("Scanning stores for the best deal..."):
            r2 = requests.get(f"{API}/price-comparison-by-id/{selected_id}/all")

        if r2.ok and r2.json():
            offers = r2.json()
            game_title = offers[0].get("title", title)
            game_thumb = offers[0].get("thumbnail")
            st.markdown(f"##### Showing {len(offers)} store offer(s) for **{game_title}**")
            st.caption("🇮🇳 Steam, GOG, and Epic show India's actual regional price. Other stores don't expose regional pricing publicly, so those are shown as the US price converted at today's exchange rate (usually higher than real local pricing).")
            if game_thumb:
                st.image(game_thumb, width=200)

            cols = st.columns(3)
            for i, offer in enumerate(offers):
                store = store_name(offer.get("store_id"))
                logo = store_icon(offer.get("store_id"))
                price = offer.get("price")
                retail_price = offer.get("retail_price")
                savings = offer.get("savings_percent", 0)
                deal_id = offer.get("deal_id")
                is_real_inr = offer.get("is_real_inr")
                deal_url = f"https://www.cheapshark.com/redirect?dealID={deal_id}" if deal_id else None
                is_cheapest = i == 0

                badge_html = '<span class="badge badge-green">✅ Best price</span>' if is_cheapest else ''
                savings_badge = f'<span class="badge badge-purple">🔥 {savings}% off</span>' if savings else ''
                real_price_badge = '<span class="badge badge-green">🇮🇳 Real price</span>' if is_real_inr else '<span class="badge badge-gray">~ Estimated</span>'
                strike_html = f'<span class="strike">₹{retail_price}</span>' if retail_price and retail_price != price else ''
                logo_html = f'<img src="{logo}" style="height:28px;border-radius:6px;margin-bottom:8px;">' if logo else ''

                card_html = (
                    f'<a href="{deal_url}" target="_blank" style="text-decoration:none;color:inherit;display:block;cursor:pointer;">'
                    '<div class="card">'
                    f'{badge_html}'
                    f'{savings_badge}'
                    f'{real_price_badge}'
                    f'<div style="margin-top:10px;">{logo_html}</div>'
                    f'<div class="card-title">{store}</div>'
                    f'<div class="price-tag">₹{price} {strike_html}</div>'
                    '</div>'
                    '</a>'
                ) if deal_url else (
                    '<div class="card">'
                    f'{badge_html}'
                    f'{savings_badge}'
                    f'{real_price_badge}'
                    f'<div style="margin-top:10px;">{logo_html}</div>'
                    f'<div class="card-title">{store}</div>'
                    f'<div class="price-tag">₹{price} {strike_html}</div>'
                    '</div>'
                )
                with cols[i % 3]:
                    st.markdown(card_html, unsafe_allow_html=True)
        else:
            st.warning("Found a matching game, but no current store offers for it.")
    elif candidates is not None:
        st.warning("No matching games found for this title.")

# ----------------------------------------------------------------------------
# TAB 2 — DISCOUNT PREDICTION  (fields: verdict, further_discount_probability,
#                                message, stats{lowest,highest,average,current,samples})
# ----------------------------------------------------------------------------
with tab2:
    st.subheader("Should You Buy?")
    game_title = st.text_input("Game name", placeholder="e.g. Hollow Knight")

    if st.button("📊 Predict") and game_title.strip():
        title_clean = game_title.strip()
        with st.spinner("Checking your catalogue..."):
            r = requests.get(f"{API}/discount-prediction-catalogue-check/{title_clean}")
        catalogue_data = r.json() if r.ok else {"found": False}

        if catalogue_data.get("found"):
            st.session_state["dp_result"] = catalogue_data
            st.session_state["dp_candidates"] = None
        else:
            with st.spinner("Finding matching games..."):
                r2 = requests.get(f"{API}/price-comparison-candidates/{title_clean}")
            candidates = r2.json() if r2.ok else []
            st.session_state["dp_candidates"] = candidates
            st.session_state["dp_selected_id"] = candidates[0]["game_id"] if candidates else None
            st.session_state["dp_result"] = None if candidates else {
                "verdict": "GAME_NOT_FOUND",
                "message": f"Couldn't find '{title_clean}' in the local catalogue or on CheapShark.",
            }

    candidates = st.session_state.get("dp_candidates")
    if candidates:
        if len(candidates) > 1:
            options = {c["title"]: c["game_id"] for c in candidates}
            choice = st.selectbox("Multiple matches found — which one did you mean?", list(options.keys()), key="dp_choice")
            st.session_state["dp_selected_id"] = options[choice]
        selected_id = st.session_state.get("dp_selected_id")
        with st.spinner("Analyzing pricing trends..."):
            r3 = requests.get(f"{API}/discount-prediction-by-id/{selected_id}")
        st.session_state["dp_result"] = r3.json() if r3.ok else {
            "verdict": "GAME_NOT_FOUND", "message": "Could not fetch prediction for this game.",
        }

    data = st.session_state.get("dp_result")
    if data:
        verdict = data.get("verdict", "NOT_ENOUGH_DATA")
        message = data.get("message", "")
        stats = data.get("stats")
        timing = data.get("timing")
        matched_title = data.get("matched_title")

        if verdict == "GAME_NOT_FOUND":
            st.warning(f"🔍 {message}")
        else:
            source = data.get("source")
            if matched_title and matched_title.lower() != game_title.strip().lower():
                st.caption(f"Showing results for **{matched_title}**")
            if source == "cheapshark_live" and stats and not stats.get("is_real_inr"):
                st.caption("⚠️ Price shown is US price converted at today's exchange rate — real India-region pricing may be lower.")

            if verdict == "NOT_ENOUGH_DATA":
                st.info(f"📭 {message or 'No price history logged yet for this game.'}")
            else:
                badge_class, badge_text = VERDICT_STYLE.get(verdict, ("badge-gray", verdict))
                verdict_card_html = (
                    '<div class="card">'
                    f'<span class="badge {badge_class}">{badge_text}</span>'
                    f'<div class="card-sub" style="margin-top:8px;">{message}</div>'
                    '</div>'
                )
                st.markdown(verdict_card_html, unsafe_allow_html=True)

                if stats:
                    price_position_chart(stats)

                    store_label = stats.get("store") or (
                        store_name(stats["current_store_id"]) if stats.get("current_store_id") else None
                    )
                    deal_id = stats.get("deal_id")
                    if store_label and deal_id:
                        st.link_button(f"🛒 Buy at {store_label} for ₹{stats['current']}",
                                        f"https://www.cheapshark.com/redirect?dealID={deal_id}",
                                        use_container_width=True)
                    elif store_label:
                        st.caption(f"💳 Cheapest at **{store_label}**")

                if timing and timing.get("has_estimate"):
                    st.markdown("##### ⏳ When's the next discount likely?")
                    days_until = timing["estimated_days_until_next_discount"]
                    t1, t2, t3 = st.columns(3)
                    t1.markdown(
                        f'<div class="stat-box"><div class="stat-num">{timing["average_days_between_discounts"]}</div>'
                        '<div class="stat-label">Avg. days between sales</div></div>',
                        unsafe_allow_html=True,
                    )
                    t2.markdown(
                        f'<div class="stat-box"><div class="stat-num">{timing["days_since_last_discount"]}</div>'
                        '<div class="stat-label">Days since last sale</div></div>',
                        unsafe_allow_html=True,
                    )
                    t3.markdown(
                        f'<div class="stat-box"><div class="stat-num">{max(days_until, 0)}</div>'
                        '<div class="stat-label">Est. days until next</div></div>',
                        unsafe_allow_html=True,
                    )
                    st.caption(timing["message"])


# ----------------------------------------------------------------------------
# TAB 3 — FREE GIVEAWAYS  (raw GamerPower schema: title, worth, thumbnail,
#                           description, platforms, end_date, open_giveaway_url)
# ----------------------------------------------------------------------------
with tab3:
    st.subheader("Free Game & Giveaway Tracker")
    if st.button("🎁 Load active giveaways"):
        with st.spinner("Checking Epic, Steam, GOG & more..."):
            r = requests.get(f"{API}/giveaways")
        if r.ok:
            giveaways = r.json()[:15]
            if not giveaways:
                st.info("No active giveaways right now — check back soon!")
            cols = st.columns(3)
            for i, g in enumerate(giveaways):
                gtitle = g.get("title", "Untitled")
                platforms_val = g.get("platforms", "")
                end_date = g.get("end_date", "N/A")
                desc = g.get("description", "")
                worth = g.get("worth", "N/A")
                thumb = g.get("thumbnail")
                claim_url = g.get("open_giveaway_url") or g.get("gamerpower_url")
                icon = platform_icon(str(platforms_val).split(",")[0] if platforms_val else "")

                with cols[i % 3]:
                    img_html = f'<img class="giveaway-img" src="{thumb}">' if thumb else ""
                    worth_badge = f'<span class="badge badge-green">Worth: {worth}</span>' if worth and worth != 'N/A' else ''
                    desc_trimmed = f"{str(desc)[:100]}{'...' if len(str(desc)) > 100 else ''}"

                    giveaway_card_html = (
                        '<div class="card">'
                        f'{img_html}'
                        f'<span class="badge badge-purple">{icon} {platforms_val}</span>'
                        f'{worth_badge}'
                        f'<div class="card-title" style="margin-top:8px;">{gtitle}</div>'
                        f'<div class="card-sub">Ends: {end_date}</div>'
                        f'<div style="color:#c3c7de; font-size:13px;">{desc_trimmed}</div>'
                        '</div>'
                    )
                    st.markdown(giveaway_card_html, unsafe_allow_html=True)
                    if claim_url:
                        st.link_button("🎁 Claim now", claim_url, use_container_width=True)

        else:
            st.warning("Could not load giveaways right now.")

# ----------------------------------------------------------------------------
# TAB 4 — RECOMMENDATIONS  (fields: title, genre, similarity 0-1)
# ----------------------------------------------------------------------------
with tab4:
    st.subheader("Play Your Vibe")
    query = st.text_input("Describe what you feel like playing", "cozy relaxing farming game")

    if st.button("✨ Recommend"):
        with st.spinner("Finding games that match your vibe..."):
            r = requests.get(f"{API}/recommendations/search", params={"query": query})
        if r.ok:
            recs = r.json()
            if not recs:
                st.info("No matches found — try a different description, or seed more games in your catalogue.")
            cols = st.columns(3)
            for i, g in enumerate(recs):
                gtitle = g.get("title", "Untitled")
                genre = g.get("genre", "")
                score = g.get("similarity")
                thumbnail = g.get("thumbnail")
                deal_url = g.get("deal_url")
                why = g.get("why", "")
                with cols[i % 3]:
                    score_badge = f'<span class="badge badge-purple">🎯 {round(score * 100)}% match</span>' if score is not None else ""
                    img_html = f'<img class="giveaway-img" src="{thumbnail}">' if thumbnail else ""
                    why_html = f'<div class="card-sub" style="margin-top:8px;">💡 {why}</div>' if why else ""
                    inner_card_html = (
                        '<div class="card">'
                        f'{img_html}'
                        f'{score_badge}'
                        f'<div class="card-title" style="margin-top:8px;">{gtitle}</div>'
                        f'<div class="card-sub">{genre}</div>'
                        f'{why_html}'
                        '</div>'
                    )
                    if deal_url:
                        rec_card_html = f'<a href="{deal_url}" target="_blank" style="text-decoration:none;">{inner_card_html}</a>'
                    else:
                        rec_card_html = inner_card_html
                    st.markdown(rec_card_html, unsafe_allow_html=True)

        else:
            st.warning("Recommendation service unavailable.")

# ----------------------------------------------------------------------------
# TAB 5 — SELLER TRUST  (fields: trust_score 0-100, verdict, flagged_reviews,
#                         reviews_analyzed)
# ----------------------------------------------------------------------------
TRUSTED_STORES = [
    {"name": "Steam", "url": "https://store.steampowered.com", "note": "Valve's official platform — the largest and most established PC game storefront."},
    {"name": "Epic Games Store", "url": "https://store.epicgames.com", "note": "Official storefront run by Epic Games."},
    {"name": "GOG", "url": "https://www.gog.com", "note": "CD Projekt's DRM-free storefront, known for classic and modern titles."},
    {"name": "Fanatical", "url": "https://www.fanatical.com", "note": "Officially licensed key reseller, partnered directly with publishers."},
    {"name": "Humble Bundle", "url": "https://www.humblebundle.com", "note": "Long-running official bundle and storefront, also supports charity."},
    {"name": "GreenManGaming", "url": "https://www.greenmangaming.com", "note": "Officially licensed key reseller and storefront."},
]

with tab5:
    st.subheader("Gamer Approved")
    st.caption("Officially licensed storefronts and resellers — verified platforms, not third-party or unofficial key sites.")

    cols = st.columns(3)
    for i, store in enumerate(TRUSTED_STORES):
        icon = platform_icon(store["name"])
        store_card_html = (
            '<div class="card">'
            '<span class="badge badge-green">✅ Trusted</span>'
            f'<div class="card-title" style="margin-top:10px;">{icon} {store["name"]}</div>'
            f'<div class="card-sub">{store["note"]}</div>'
            '</div>'
        )
        with cols[i % 3]:
            st.markdown(store_card_html, unsafe_allow_html=True)
            st.link_button("🔗 Visit store", store["url"], use_container_width=True)

# ----------------------------------------------------------------------------
# TAB 6 — WISHLIST  (add any real game by name via the same candidate-picker
#                     flow as Price Comparison; shows current price, flags
#                     items on sale or at/below the target price)
# ----------------------------------------------------------------------------
with tab6:
    st.subheader("❤️ Wishlist")
    user_name = st.text_input("Your name", value="guest", key="wl_user")

    st.markdown("##### Add a game")
    with st.form("wl_search_form", clear_on_submit=False):
        wl_col1, wl_col3 = st.columns([3, 1])
        with wl_col1:
            wl_title_input = st.text_input("Game title", key="wl_title_input", label_visibility="collapsed",
                                            placeholder="e.g. Hollow Knight")
        with wl_col3:
            wl_search_clicked = st.form_submit_button("🔍 Find it", use_container_width=True)

    if wl_search_clicked and wl_title_input.strip():
        with st.spinner("Finding matching games..."):
            r = requests.get(f"{API}/price-comparison-candidates/{wl_title_input.strip()}")
        wl_candidates = r.json() if r.ok else []
        st.session_state["wl_candidates"] = wl_candidates
        st.session_state["wl_selected_id"] = wl_candidates[0]["game_id"] if wl_candidates else None

    wl_candidates = st.session_state.get("wl_candidates")
    if wl_candidates:
        if len(wl_candidates) > 1:
            wl_options = {c["title"]: c["game_id"] for c in wl_candidates}
            wl_choice = st.selectbox("Multiple matches found — which one did you mean?",
                                      list(wl_options.keys()), key="wl_choice")
            st.session_state["wl_selected_id"] = wl_options[wl_choice]
            chosen_title = wl_choice
        else:
            chosen_title = wl_candidates[0]["title"]

        if st.button(f"➕ Add \"{chosen_title}\" to wishlist", key="wl_confirm_add"):
            add_resp = requests.post(
                f"{API}/wishlist/{user_name}",
                params={
                    "title": chosen_title,
                    "cheapshark_game_id": st.session_state.get("wl_selected_id"),
                },
            )
            if add_resp.ok:
                st.success(f"Added **{chosen_title}** to {user_name}'s wishlist.")
                st.session_state["wl_candidates"] = None
                st.session_state.pop("wl_selected_id", None)
            else:
                st.error("Couldn't add that to the wishlist.")
    elif wl_candidates is not None:
        st.warning("No matching games found for this title.")

    st.divider()
    st.markdown(f"##### {user_name}'s wishlist")

    wl_resp = requests.get(f"{API}/wishlist/{user_name}")
    wl_items = wl_resp.json() if wl_resp.ok else []

    if not wl_items:
        st.info("Nothing on the wishlist yet — search for a game above to add one.")
    else:
        for wl_item in wl_items:
            offer = wl_item.get("current_offer")
            thumbnail = offer.get("thumbnail") if offer else None
            cols = st.columns([3, 1])
            with cols[0]:
                badges = '<span class="badge badge-purple" style="font-size:1.05rem;">🔥 On sale</span>' if wl_item.get("on_sale") else ""
                price_line = f"₹{offer['price']}" if offer else "Price unavailable"
                store_line = f" at <b>{store_name(offer['store_id'])}</b>" if offer else ""
                img_html = f'<img src="{thumbnail}" style="width:180px;border-radius:8px;flex-shrink:0;">' if thumbnail else ''
                item_card_html = (
                    '<div class="card" style="display:flex;align-items:center;justify-content:space-between;gap:20px;">'
                    '<div>'
                    f'{badges}'
                    f'<div class="card-title" style="margin-top:10px;font-size:1.6rem;">{wl_item["title"]}</div>'
                    f'<div style="margin-top:8px;font-size:1.4rem;color:#4ade80;font-weight:600;">{price_line}</div>'
                    f'<div class="card-sub" style="font-size:1.15rem;">{store_line}</div>'
                    '</div>'
                    f'{img_html}'
                    '</div>'
                )
                st.markdown(item_card_html, unsafe_allow_html=True)
                if offer and offer.get("deal_id"):
                    st.link_button("🛒 Buy now", f"https://www.cheapshark.com/redirect?dealID={offer['deal_id']}",
                                    use_container_width=True)
            with cols[1]:
                st.write("")
                if st.button("🗑️ Remove", key=f"wl_remove_{wl_item['id']}", use_container_width=True):
                    requests.delete(f"{API}/wishlist/item/{wl_item['id']}")
                    st.rerun()