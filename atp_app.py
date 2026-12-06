import io
import os
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import urllib.request
import json
from datetime import datetime, timedelta, timezone

# Configurazione pagina
st.set_page_config(
    page_title="ATP Tennis Tip & Stats Analyzer",
    page_icon="🎾",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Stile CSS personalizzato
st.markdown("""
<style>
    .metric-card {
        background-color: #1E2129;
        border-radius: 10px;
        padding: 16px;
        border: 1px solid #2E3340;
        text-align: center;
    }
    .tip-badge {
        background-color: #133929;
        color: #2CEAA3;
        padding: 8px 14px;
        border-radius: 8px;
        font-weight: bold;
        border: 1px solid #2CEAA3;
        display: inline-block;
        margin: 4px;
    }
</style>
""", unsafe_allow_html=True)

DATA_FILE = "atp_storico.csv"

@st.cache_data(ttl=3600)
def carica_dati():
    df = pd.read_csv(DATA_FILE, encoding="utf-8-sig")
    df['Data_dt'] = pd.to_datetime(df['Data'], dayfirst=True, errors='coerce')
    df = df.dropna(subset=['Data_dt', 'Vincitore', 'Sconfitto']).sort_values(['Data_dt', 'ID_Torneo']).reset_index(drop=True)
    df['Vincitore'] = df['Vincitore'].astype(str).str.strip()
    df['Sconfitto'] = df['Sconfitto'].astype(str).str.strip()
    df['Superficie'] = df['Superficie'].fillna('Hard').astype(str).str.strip()
    df['Stato_Match'] = df['Stato_Match'].fillna('Completed').astype(str).str.strip()
    return df

@st.cache_data(show_spinner=False)
def calcola_rating_elo(df_json_str, k_base=24.0, includi_ritiri=False):
    """Calcola Rating Elo generale e per superficie in ordine cronologico, salvando anche le predizioni pre-match per il backtest."""
    df_s = pd.read_json(io.StringIO(df_json_str))
    df_s['Data_dt'] = pd.to_datetime(df_s['Data_dt'], errors='coerce')
    df_s = df_s.sort_values(['Data_dt', 'ID_Torneo']).reset_index(drop=True)

    elo_gen = {}
    elo_sup = {'Hard': {}, 'Clay': {}, 'Grass': {}, 'Carpet': {}}
    last_date = {}
    stats_giocatore = {}

    storico_pred = []

    winners = df_s['Vincitore'].values
    losers = df_s['Sconfitto'].values
    surfaces = df_s['Superficie'].values
    stati = df_s['Stato_Match'].values
    dates = df_s['Data_dt'].values
    stagioni = df_s['Stagione'].values
    date_str = df_s['Data'].values
    tornei = df_s['Torneo'].values
    turni = df_s['Turno'].values
    best_of = df_s['Al_Meglio_Di'].values
    media_v = df_s['Media_V'].values if 'Media_V' in df_s.columns else np.full(len(df_s), np.nan)
    media_s = df_s['Media_S'].values if 'Media_S' in df_s.columns else np.full(len(df_s), np.nan)
    rank_v = df_s['Rank_Vincitore'].values if 'Rank_Vincitore' in df_s.columns else np.full(len(df_s), np.nan)
    rank_s = df_s['Rank_Sconfitto'].values if 'Rank_Sconfitto' in df_s.columns else np.full(len(df_s), np.nan)

    for i in range(len(df_s)):
        stato = stati[i]
        if stato == 'Walkover':
            continue
        if (not includi_ritiri) and (stato != 'Completed'):
            continue

        w = winners[i]
        l = losers[i]
        sup = surfaces[i] if surfaces[i] in elo_sup else 'Hard'
        dt_curr = dates[i]

        # Ritorno verso 1500 dopo lunga inattività (> 120 giorni)
        for p in (w, l):
            if p in last_date and pd.notna(dt_curr) and pd.notna(last_date[p]):
                giorni_stop = (dt_curr - last_date[p]) / np.timedelta64(1, 'D')
                if giorni_stop > 120:
                    decay_factor = min(0.25, (giorni_stop - 120) / 1000.0)
                    elo_gen[p] = elo_gen.get(p, 1500.0) * (1 - decay_factor) + 1500.0 * decay_factor
                    elo_sup[sup][p] = elo_sup[sup].get(p, 1500.0) * (1 - decay_factor) + 1500.0 * decay_factor

        rw_g = elo_gen.get(w, 1500.0)
        rl_g = elo_gen.get(l, 1500.0)
        rw_s = elo_sup[sup].get(w, 1500.0)
        rl_s = elo_sup[sup].get(l, 1500.0)

        # Blend 50% Elo generale + 50% Elo superficie
        rw_blend = 0.5 * rw_g + 0.5 * rw_s
        rl_blend = 0.5 * rl_g + 0.5 * rl_s

        prob_w = 1.0 / (1.0 + 10.0 ** ((rl_blend - rw_blend) / 400.0))
        if best_of[i] == 5:
            # Nel 3 su 5 il favorito ha un vantaggio leggermente maggiore
            p = prob_w
            prob_w = (p ** 3) * (1 + 3 * (1 - p) + 6 * ((1 - p) ** 2))

        # Calcolo game totali e tie-break reali del match (se presenti i parziali dei set)
        tot_games_real = 0.0
        has_games_real = False
        tb_count_real = 0
        for s_idx in range(1, 6):
            cw, cl = f"Set{s_idx}_V", f"Set{s_idx}_S"
            if cw in df_s.columns and cl in df_s.columns:
                vw = pd.to_numeric(df_s[cw].values[i], errors='coerce')
                vl = pd.to_numeric(df_s[cl].values[i], errors='coerce')
                if pd.notna(vw) and pd.notna(vl):
                    has_games_real = True
                    tot_games_real += float(vw) + float(vl)
                    if (int(vw) == 7 and int(vl) == 6) or (int(vw) == 6 and int(vl) == 7):
                        tb_count_real += 1

        storico_pred.append({
            'Stagione': int(stagioni[i]),
            'Data': date_str[i],
            'Torneo': tornei[i],
            'Superficie': sup,
            'Turno': turni[i],
            'Al_Meglio_Di': int(best_of[i]) if pd.notna(best_of[i]) else 3,
            'Stato_Match': stato,
            'Vincitore': w,
            'Sconfitto': l,
            'Rank_V': rank_v[i],
            'Rank_S': rank_s[i],
            'Elo_V': round(rw_blend, 1),
            'Elo_S': round(rl_blend, 1),
            'Prob_V': prob_w * 100.0,
            'Prob_S': (1.0 - prob_w) * 100.0,
            'Quota_V': media_v[i],
            'Quota_S': media_s[i],
            'Tot_Games_Real': tot_games_real if has_games_real else np.nan,
            'TB_Real': tb_count_real if has_games_real else np.nan
        })

        # Aggiornamento Elo
        k_match = k_base * (1.15 if best_of[i] == 5 else 1.0)
        exp_g = 1.0 / (1.0 + 10.0 ** ((rl_g - rw_g) / 400.0))
        exp_s = 1.0 / (1.0 + 10.0 ** ((rl_s - rw_s) / 400.0))

        elo_gen[w] = rw_g + k_match * (1.0 - exp_g)
        elo_gen[l] = rl_g + k_match * (0.0 - (1.0 - exp_g))
        elo_sup[sup][w] = rw_s + k_match * (1.0 - exp_s)
        elo_sup[sup][l] = rl_s + k_match * (0.0 - (1.0 - exp_s))

        last_date[w] = dt_curr
        last_date[l] = dt_curr

        if w not in stats_giocatore:
            stats_giocatore[w] = {'rank': np.nan, 'punti': np.nan, 'ultima_data': pd.NaT}
        if pd.notna(rank_v[i]):
            stats_giocatore[w]['rank'] = int(rank_v[i])
            stats_giocatore[w]['ultima_data'] = date_str[i]
        if 'Punti_Vincitore' in df_s.columns and pd.notna(df_s['Punti_Vincitore'].values[i]):
            stats_giocatore[w]['punti'] = int(df_s['Punti_Vincitore'].values[i])

        if l not in stats_giocatore:
            stats_giocatore[l] = {'rank': np.nan, 'punti': np.nan, 'ultima_data': pd.NaT}
        if pd.notna(rank_s[i]):
            stats_giocatore[l]['rank'] = int(rank_s[i])
            stats_giocatore[l]['ultima_data'] = date_str[i]
        if 'Punti_Sconfitto' in df_s.columns and pd.notna(df_s['Punti_Sconfitto'].values[i]):
            stats_giocatore[l]['punti'] = int(df_s['Punti_Sconfitto'].values[i])

    return elo_gen, elo_sup, stats_giocatore, pd.DataFrame(storico_pred)

def analizza_sfida_atp(df_all, elo_gen, elo_sup, g1, g2, superficie='Hard', al_meglio_di=3, quota_g1=0.0, quota_g2=0.0, soglia_tip=65.0):
    r1_g = elo_gen.get(g1, 1500.0)
    r2_g = elo_gen.get(g2, 1500.0)
    r1_s = elo_sup.get(superficie, {}).get(g1, 1500.0)
    r2_s = elo_sup.get(superficie, {}).get(g2, 1500.0)

    r1_blend = 0.5 * r1_g + 0.5 * r1_s
    r2_blend = 0.5 * r2_g + 0.5 * r2_s

    p1 = 1.0 / (1.0 + 10.0 ** ((r2_blend - r1_blend) / 400.0))
    if al_meglio_di == 5:
        p1 = (p1 ** 3) * (1 + 3 * (1 - p1) + 6 * ((1 - p1) ** 2))
    p2 = 1.0 - p1

    # Forma ultimi 10 match
    def forma_recente(giocatore, sup=None):
        sub = df_all[(df_all['Vincitore'] == giocatore) | (df_all['Sconfitto'] == giocatore)]
        if sup:
            sub = sub[sub['Superficie'] == sup]
        ultimi = sub.tail(10)
        if len(ultimi) == 0:
            return 0.0, 0
        vinte = (ultimi['Vincitore'] == giocatore).sum()
        return (vinte / len(ultimi)) * 100.0, len(ultimi)

    forma1_tot, n1_tot = forma_recente(g1)
    forma2_tot, n2_tot = forma_recente(g2)
    forma1_sup, n1_sup = forma_recente(g1, superficie)
    forma2_sup, n2_sup = forma_recente(g2, superficie)

    # Scontri diretti (H2H)
    h2h = df_all[((df_all['Vincitore'] == g1) & (df_all['Sconfitto'] == g2)) |
                 ((df_all['Vincitore'] == g2) & (df_all['Sconfitto'] == g1))]
    h2h_1 = int((h2h['Vincitore'] == g1).sum())
    h2h_2 = int((h2h['Vincitore'] == g2).sum())

    # Probabilità reale di 3° set nel Best-of-3 calibrata su storico ATP (~32%-40% in base al gap Elo)
    diff_elo = abs(r1_blend - r2_blend)
    prob_3_set = max(31.0, min(40.5, 40.0 - (diff_elo / 28.0)))

    # Calcolo media game a set storica del giocatore sulla superficie (se disponibile)
    def media_game_set(giocatore, sup):
        sub_w = df_all[(df_all['Vincitore'] == giocatore) & (df_all['Superficie'] == sup)].tail(25)
        sub_l = df_all[(df_all['Sconfitto'] == giocatore) & (df_all['Superficie'] == sup)].tail(25)
        games = []
        for s_idx in [1, 2, 3, 4, 5]:
            cw, cl = f"Set{s_idx}_V", f"Set{s_idx}_S"
            if cw in df_all.columns and cl in df_all.columns:
                gw = pd.to_numeric(sub_w[cw], errors='coerce').dropna()
                gl = pd.to_numeric(sub_l[cl], errors='coerce').dropna()
                if len(gw) > 0:
                    games.extend(gw.tolist())
                if len(gl) > 0:
                    games.extend(gl.tolist())
        return float(np.mean(games)) if len(games) >= 6 else 4.85

    mg1 = media_game_set(g1, superficie)
    mg2 = media_game_set(g2, superficie)
    # Media game totali per set completato (es. 6-4 = 10 game)
    media_game_set_tot = ((mg1 + mg2) / 2.0) * 2.0

    # Generazione Tip dinamica e coerente con la soglia impostata
    tips = []
    p1_pct = p1 * 100.0
    p2_pct = p2 * 100.0

    # 1. Vittoria secca / Scomposizione 2-0 vs 2-1 / Sfida aperta
    p3_frac = prob_3_set / 100.0
    if p1_pct >= soglia_tip:
        tips.append(f"Vittoria {g1} ({p1_pct:.1f}%)")
        if al_meglio_di == 3:
            p1_2_0 = p1_pct * (1.0 - p3_frac * 0.85)
            p1_2_1 = max(0.0, p1_pct - p1_2_0)
            if p1_pct >= 74.0 and p1_2_0 >= 58.0:
                tips.append(f"2-0 Secco {g1} (~{p1_2_0:.0f}% vs 2-1 ~{p1_2_1:.0f}%)")
            elif p1_2_1 >= 22.0:
                tips.append(f"Vittoria {g1} — possibile 2-1 (~{p1_2_1:.0f}%)")
    elif p2_pct >= soglia_tip:
        tips.append(f"Vittoria {g2} ({p2_pct:.1f}%)")
        if al_meglio_di == 3:
            p2_2_0 = p2_pct * (1.0 - p3_frac * 0.85)
            p2_2_1 = max(0.0, p2_pct - p2_2_0)
            if p2_pct >= 74.0 and p2_2_0 >= 58.0:
                tips.append(f"2-0 Secco {g2} (~{p2_2_0:.0f}% vs 2-1 ~{p2_2_1:.0f}%)")
            elif p2_2_1 >= 22.0:
                tips.append(f"Vittoria {g2} — possibile 2-1 (~{p2_2_1:.0f}%)")
    else:
        if al_meglio_di == 3:
            tips.append(f"Sfida aperta — Prob. 3° Set {prob_3_set:.0f}% (Quota equa ~{100.0/prob_3_set:.2f})")
        else:
            tips.append(f"Match equilibrato al meglio dei 5 set (Gap Elo {diff_elo:.0f} pt)")

    # 2. Vincitore 1° Set (leggera compressione verso il 50% + peso forma su superficie)
    forma_diff_1s = ((forma1_sup - forma2_sup) * 0.14) if (n1_sup >= 3 and n2_sup >= 3) else 0.0
    p1_1set_win = 50.0 + ((p1_pct - 50.0) * 0.86) + forma_diff_1s
    p1_1set_win = max(18.0, min(84.0, p1_1set_win))
    p2_1set_win = 100.0 - p1_1set_win
    soglia_1set_win = max(62.0, soglia_tip)
    if p1_1set_win >= soglia_1set_win:
        tips.append(f"1° Set {g1} ({p1_1set_win:.0f}%)")
    elif p2_1set_win >= soglia_1set_win:
        tips.append(f"1° Set {g2} ({p2_1set_win:.0f}%)")

    # 3. Vince Almeno 1 Set (+1.5 Set)
    def stima_1plus_set(p_match_pct, forma_sup_pct, n_sup):
        p_m = p_match_pct / 100.0
        if al_meglio_di == 3:
            base_1s = p_m + (1.0 - p_m) * p3_frac
        else:
            base_1s = p_m + (1.0 - p_m) * min(0.85, p3_frac * 1.55)
        if n_sup >= 5 and forma_sup_pct >= 70.0:
            base_1s += 0.03
        elif n_sup >= 5 and forma_sup_pct <= 30.0:
            base_1s -= 0.03
        return max(15.0, min(96.0, base_1s * 100.0))

    p1_1set = stima_1plus_set(p1_pct, forma1_sup, n1_sup)
    p2_1set = stima_1plus_set(p2_pct, forma2_sup, n2_sup)

    soglia_1set = max(72.0, soglia_tip + 7.0)
    if p1_pct < soglia_tip and p1_1set >= soglia_1set:
        tips.append(f"{g1} +1.5 Set / Almeno 1 Set ({p1_1set:.0f}%)")
    if p2_pct < soglia_tip and p2_1set >= soglia_1set:
        tips.append(f"{g2} +1.5 Set / Almeno 1 Set ({p2_1set:.0f}%)")

    # 4. Over / Under Game Totali con peso a media game/set, 3° set e equilibrio del match
    sbilanciamento = abs(p1_pct - p2_pct) / 100.0
    aggiust_equilibrio = (0.35 - sbilanciamento) * 1.4
    media_set_3 = max(8.5, media_game_set_tot * 0.96)
    game_attesi_match = (media_game_set_tot * 2.0) + (p3_frac * media_set_3) + aggiust_equilibrio

    if al_meglio_di == 3:
        if game_attesi_match >= 25.2:
            tips.append(f"Over 22.5 Game (~{game_attesi_match:.1f} attesi su {superficie})")
        elif game_attesi_match >= 23.9:
            tips.append(f"Over 21.5 Game (~{game_attesi_match:.1f} attesi su {superficie})")
        elif game_attesi_match <= 19.8:
            tips.append(f"Under 21.5 Game (~{game_attesi_match:.1f} attesi su {superficie})")
        elif game_attesi_match <= 21.0:
            tips.append(f"Under 22.5 Game (~{game_attesi_match:.1f} attesi su {superficie})")

    # 5. Sì Tie-Break nel Match (frequenza storica ~17.9% per set + superficie + intensità game)
    sup_tb_bonus = {'Grass': 0.065, 'Hard': 0.02, 'Clay': -0.045}.get(superficie, 0.0)
    game_tb_adj = max(-0.045, min(0.085, (media_game_set_tot - 9.6) * 0.04))
    prob_tb_set = max(0.07, min(0.36, 0.179 + sup_tb_bonus + game_tb_adj))
    prob_tb_match = max(12.0, min(60.0, (1.0 - ((1.0 - prob_tb_set) ** (2.0 + p3_frac))) * 100.0))
    if prob_tb_match >= 38.0:
        tips.append(f"Sì Tie-Break Match ({prob_tb_match:.0f}%)")

    # 6. Segnale di forma recente su superficie
    if (forma1_sup - forma2_sup) >= 25.0 and n1_sup >= 5:
        tips.append(f"Vantaggio forma su {superficie}: {g1} ({forma1_sup:.0f}% vs {forma2_sup:.0f}%)")
    elif (forma2_sup - forma1_sup) >= 25.0 and n2_sup >= 5:
        tips.append(f"Vantaggio forma su {superficie}: {g2} ({forma2_sup:.0f}% vs {forma1_sup:.0f}%)")

    # 7. Value Bet su quote bookmaker inserite (con leggero margine di cautela sull'overround)
    if quota_g1 > 1.01:
        prob_imp_1 = (1.0 / quota_g1) * 0.96
        if (p1 - prob_imp_1) >= 0.06:
            edge1 = ((p1 / (1.0 / quota_g1)) - 1.0) * 100.0
            tips.append(f"Value Bet {g1} @ {quota_g1:.2f} (+{edge1:.1f}% edge)")
    if quota_g2 > 1.01:
        prob_imp_2 = (1.0 / quota_g2) * 0.96
        if (p2 - prob_imp_2) >= 0.06:
            edge2 = ((p2 / (1.0 / quota_g2)) - 1.0) * 100.0
            tips.append(f"Value Bet {g2} @ {quota_g2:.2f} (+{edge2:.1f}% edge)")

    return {
        'p1': p1 * 100.0,
        'p2': p2 * 100.0,
        'p1_1set': p1_1set,
        'p2_1set': p2_1set,
        'quota_equa_1': round(1.0 / p1, 2) if p1 > 0.01 else 99.0,
        'quota_equa_2': round(1.0 / p2, 2) if p2 > 0.01 else 99.0,
        'r1_g': r1_g, 'r2_g': r2_g,
        'r1_s': r1_s, 'r2_s': r2_s,
        'r1_blend': r1_blend, 'r2_blend': r2_blend,
        'forma1_tot': forma1_tot, 'forma2_tot': forma2_tot,
        'forma1_sup': forma1_sup, 'forma2_sup': forma2_sup,
        'h2h_1': h2h_1, 'h2h_2': h2h_2,
        'h2h_df': h2h,
        'prob_over_set': prob_3_set,
        'game_attesi': game_attesi_match,
        'prob_tb': prob_tb_match,
        'tips': tips
    }

def _normalizza_nome_espn_atp(nome_completo):
    """Converte 'Carlos Alcaraz' in 'Alcaraz C.' per abbinarlo al formato tennis-data."""
    parts = str(nome_completo).strip().split()
    if len(parts) < 2:
        return str(nome_completo).strip()
    iniziale = parts[0][0].upper() + "."
    cognome = " ".join(parts[1:])
    return f"{cognome} {iniziale}"

@st.cache_data(ttl=1800)
def scarica_prossimi_match_atp():
    """Scarica eventuali match ATP in programma o live dal tabellone ESPN."""
    partite = []
    try:
        req = urllib.request.Request(
            "https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard",
            headers={'User-Agent': 'Mozilla/5.0'}
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        for ev in data.get('events', []):
            torneo = ev.get('name', 'ATP Tour')
            for grp in ev.get('groupings', []):
                for comp in grp.get('competitions', []):
                    status_state = comp.get('status', {}).get('type', {}).get('state', '')
                    if status_state in ['pre', 'in']:
                        competitors = comp.get('competitors', [])
                        if len(competitors) >= 2:
                            p1_raw = competitors[0].get('athlete', {}).get('displayName', '')
                            p2_raw = competitors[1].get('athlete', {}).get('displayName', '')
                            dt_str = comp.get('date', '')
                            try:
                                dt_utc = datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
                                dt_it = dt_utc + timedelta(hours=1)
                                data_fmt = dt_it.strftime('%d/%m/%Y')
                                ora_fmt = dt_it.strftime('%H:%M')
                            except Exception:
                                data_fmt, ora_fmt = "", ""
                            if p1_raw and p2_raw:
                                partite.append({
                                    'Data': data_fmt,
                                    'Ora': ora_fmt,
                                    'Torneo': torneo,
                                    'G1_raw': p1_raw,
                                    'G2_raw': p2_raw,
                                    'G1': _normalizza_nome_espn_atp(p1_raw),
                                    'G2': _normalizza_nome_espn_atp(p2_raw),
                                    'Stato': '🔴 Live' if status_state == 'in' else '⏳ In programma'
                                })
    except Exception:
        pass
    return partite

# Caricamento dati
if not os.path.exists(DATA_FILE):
    st.error(f"File `{DATA_FILE}` non trovato nel repository. Carica `atp_storico.csv` su GitHub accanto ad `app.py`.")
    st.stop()

df_all = carica_dati()
data_max = df_all['Data_dt'].max()

# Sidebar: Controlli Motore
with st.sidebar:
    st.title("⚙️ Controlli Motore ATP")
    if st.button("🔄 Aggiorna Feed & Cache", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.divider()
    k_elo = st.slider(
        "Reattività Rating Elo (K-Factor)",
        min_value=12,
        max_value=40,
        value=24,
        help="Valori più alti danno più peso ai risultati delle ultime settimane rispetto allo storico."
    )
    includi_ritiri = st.checkbox(
        "Includi match terminati per ritiro (Retired)",
        value=False
    )
    soglia_tip_ver = st.slider(
        "Soglia minima probabilità per i Tip (%)",
        min_value=55,
        max_value=80,
        value=65,
        step=1
    )

cols_elo = ['Stagione', 'ID_Torneo', 'Data', 'Data_dt', 'Torneo', 'Superficie', 'Turno',
            'Al_Meglio_Di', 'Vincitore', 'Sconfitto', 'Rank_Vincitore', 'Rank_Sconfitto',
            'Punti_Vincitore', 'Punti_Sconfitto', 'Stato_Match', 'Media_V', 'Media_S',
            'Set1_V', 'Set1_S', 'Set2_V', 'Set2_S', 'Set3_V', 'Set3_S', 'Set4_V', 'Set4_S', 'Set5_V', 'Set5_S']
cols_elo = [c for c in cols_elo if c in df_all.columns]
elo_gen, elo_sup, stats_giocatore, df_pred_storico = calcola_rating_elo(
    df_all[cols_elo].to_json(),
    k_base=float(k_elo),
    includi_ritiri=includi_ritiri
)

# Intestazione principale
st.title("🎾 Analizzatore Match & Tip ATP Tennis")
st.caption(f"Database storico: {len(df_all)} partite (2000–2026) | Ultimo match registrato: {data_max.strftime('%d/%m/%Y')}")

tab_prossime, tab_confronto, tab_ranking, tab_verifica = st.tabs([
    "📅 Prossime Partite ATP (Automatico)",
    "🔍 Confronto Dettagliato 2 Giocatori",
    "🏆 Classifica Elo & Superfici",
    "📈 Verifica Tip Passati"
])

# Lista giocatori ordinata per attività recente (2025-2026 in cima)
df_rec = df_all[df_all['Stagione'].isin([2025, 2026])]
giocatori_attivi = sorted(set(df_rec['Vincitore']).union(set(df_rec['Sconfitto'])))
tutti_giocatori = sorted(set(df_all['Vincitore']).union(set(df_all['Sconfitto'])))
lista_giocatori = giocatori_attivi + [g for g in tutti_giocatori if g not in giocatori_attivi]

prossimi_atp = scarica_prossimi_match_atp()

with tab_prossime:
    st.subheader("🗓️ Match ATP in Programma / Live")
    if prossimi_atp:
        righe_p = []
        for m in prossimi_atp:
            res_p = analizza_sfida_atp(df_all, elo_gen, elo_sup, m['G1'], m['G2'], superficie='Hard')
            righe_p.append({
                "Stato": m['Stato'],
                "Data": m['Data'],
                "Ora": m['Ora'],
                "Torneo": m['Torneo'],
                "Giocatore 1": f"{m['G1']} ({m['G1_raw']})",
                "Giocatore 2": f"{m['G2']} ({m['G2_raw']})",
                "Prob 1": f"{res_p['p1']:.1f}%",
                "Prob 2": f"{res_p['p2']:.1f}%",
                "Quota Equa": f"{res_p['quota_equa_1']:.2f} - {res_p['quota_equa_2']:.2f}",
                "Tip": " | ".join(res_p['tips'])
            })
        st.dataframe(pd.DataFrame(righe_p), hide_index=True, use_container_width=True)
    else:
        st.info("Nessun torneo ATP del circuito maggiore in corso in questo momento (pausa off-season / dicembre). Usa la seconda scheda per simulare qualsiasi sfida ATP su Hard, Clay o Grass!")

with tab_confronto:
    def_g1 = "Alcaraz C." if "Alcaraz C." in lista_giocatori else lista_giocatori[0]
    def_g2 = "Sinner J." if "Sinner J." in lista_giocatori else (lista_giocatori[1] if len(lista_giocatori) > 1 else lista_giocatori[0])

    col_c1, col_c2, col_c3, col_c4 = st.columns([2, 2, 1.3, 1.2])
    with col_c1:
        g1 = st.selectbox("🎾 Giocatore 1", lista_giocatori, index=lista_giocatori.index(def_g1))
    with col_c2:
        g2 = st.selectbox("🎾 Giocatore 2", lista_giocatori, index=lista_giocatori.index(def_g2))
    with col_c3:
        superficie = st.selectbox("🏟️ Superficie", ["Hard", "Clay", "Grass"])
    with col_c4:
        formato = st.selectbox("🏆 Formato", ["Best of 3", "Best of 5"])

    col_q1, col_q2 = st.columns(2)
    with col_q1:
        q1_in = st.number_input(f"Quota Bookmaker {g1} (opzionale per Value Bet)", min_value=0.0, max_value=50.0, value=0.0, step=0.05)
    with col_q2:
        q2_in = st.number_input(f"Quota Bookmaker {g2} (opzionale per Value Bet)", min_value=0.0, max_value=50.0, value=0.0, step=0.05)

    if g1 == g2:
        st.warning("Seleziona due giocatori diversi per avviare il confronto.")
        st.stop()

    al_meglio = 5 if formato == "Best of 5" else 3
    res = analizza_sfida_atp(df_all, elo_gen, elo_sup, g1, g2, superficie=superficie, al_meglio_di=al_meglio, quota_g1=q1_in, quota_g2=q2_in, soglia_tip=float(soglia_tip_ver))

    st.divider()
    st.subheader(f"📊 Probabilità Vittoria ({superficie} — {formato}): {g1} vs {g2}")

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(f"Vittoria {g1}", f"{res['p1']:.1f}%", f"Quota equa: {res['quota_equa_1']:.2f}")
    m2.metric(f"Vittoria {g2}", f"{res['p2']:.1f}%", f"Quota equa: {res['quota_equa_2']:.2f}")
    m3.metric(f"Elo {superficie} {g1}", f"{res['r1_s']:.0f}", f"Gen: {res['r1_g']:.0f}")
    m4.metric(f"Elo {superficie} {g2}", f"{res['r2_s']:.0f}", f"Gen: {res['r2_g']:.0f}")
    m5.metric("Scontri Diretti (H2H)", f"{res['h2h_1']} - {res['h2h_2']}")

    fig_prob = go.Figure()
    fig_prob.add_trace(go.Bar(y=['Match'], x=[res['p1']], name=f"{g1} ({res['p1']:.1f}%)", orientation='h', marker_color='#2CEAA3', text=f"{g1}: {res['p1']:.1f}%", textposition='inside'))
    fig_prob.add_trace(go.Bar(y=['Match'], x=[res['p2']], name=f"{g2} ({res['p2']:.1f}%)", orientation='h', marker_color='#EF476F', text=f"{g2}: {res['p2']:.1f}%", textposition='inside'))
    fig_prob.update_layout(barmode='stack', height=110, margin=dict(l=0, r=0, t=10, b=10), xaxis=dict(showticklabels=False, range=[0, 100]), yaxis=dict(showticklabels=False), paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5))
    st.plotly_chart(fig_prob, use_container_width=True)

    st.subheader("🎯 Tip Suggeriti dal Modello")
    html_tips = "".join([f'<span class="tip-badge">✅ {t}</span>' for t in res['tips']])
    st.markdown(html_tips, unsafe_allow_html=True)

    st.divider()

    col_g1, col_g2 = st.columns([3, 2])
    with col_g1:
        st.subheader("📈 Confronto Rating & Forma Recente")
        categorie = ["Forma Ultimi 10 (%)", f"Forma {superficie} (%)", f"Elo {superficie} (/10)", "Elo Generale (/10)"]
        val_1 = [round(res['forma1_tot'], 1), round(res['forma1_sup'], 1), round(res['r1_s'] / 10.0, 1), round(res['r1_g'] / 10.0, 1)]
        val_2 = [round(res['forma2_tot'], 1), round(res['forma2_sup'], 1), round(res['r2_s'] / 10.0, 1), round(res['r2_g'] / 10.0, 1)]

        fig_comp = go.Figure()
        fig_comp.add_trace(go.Bar(y=categorie, x=[-v for v in val_1], name=g1, orientation='h', marker_color='#2CEAA3', text=val_1, textposition='outside'))
        fig_comp.add_trace(go.Bar(y=categorie, x=val_2, name=g2, orientation='h', marker_color='#EF476F', text=val_2, textposition='outside'))
        max_v = max(max(val_1), max(val_2)) * 1.25
        fig_comp.update_layout(barmode='relative', xaxis=dict(range=[-max_v, max_v], showticklabels=False, zeroline=True, zerolinecolor='#555'), height=320, margin=dict(l=10, r=10, t=30, b=10), paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5))
        st.plotly_chart(fig_comp, use_container_width=True)

    with col_g2:
        st.subheader("📋 Riepilogo Tecnico")
        df_riep = pd.DataFrame({
            "Indicatore": ["Elo Generale", f"Elo {superficie}", "Elo Combinato", "Forma Ultimi 10", f"Forma {superficie}", "Prob. Almeno 1 Set", "Game Attesi / Tie-Break", "Quota Equa"],
            g1: [f"{res['r1_g']:.0f}", f"{res['r1_s']:.0f}", f"{res['r1_blend']:.0f}", f"{res['forma1_tot']:.0f}%", f"{res['forma1_sup']:.0f}%", f"{res['p1_1set']:.0f}%", f"{res['game_attesi']:.1f} g | TB {res['prob_tb']:.0f}%", f"{res['quota_equa_1']:.2f}"],
            g2: [f"{res['r2_g']:.0f}", f"{res['r2_s']:.0f}", f"{res['r2_blend']:.0f}", f"{res['forma2_tot']:.0f}%", f"{res['forma2_sup']:.0f}%", f"{res['p2_1set']:.0f}%", f"{res['game_attesi']:.1f} g | TB {res['prob_tb']:.0f}%", f"{res['quota_equa_2']:.2f}"]
        })
        st.dataframe(df_riep, hide_index=True, use_container_width=True)

    st.divider()
    sub_t1, sub_t2, sub_t3 = st.tabs(["⚔️ Scontri Diretti (H2H)", f"🎾 Ultime 10 ({g1})", f"🎾 Ultime 10 ({g2})"])
    cols_v = ['Stagione', 'Data', 'Torneo', 'Superficie', 'Turno', 'Vincitore', 'Sconfitto', 'Set1_V', 'Set1_S', 'Set2_V', 'Set2_S', 'Set3_V', 'Set3_S', 'Set4_V', 'Set4_S', 'Set5_V', 'Set5_S', 'Media_V', 'Media_S']
    cols_v = [c for c in cols_v if c in df_all.columns]

    with sub_t1:
        if not res['h2h_df'].empty:
            st.dataframe(res['h2h_df'][cols_v].iloc[::-1], hide_index=True, use_container_width=True)
        else:
            st.info("Nessuno scontro diretto registrato tra questi due giocatori nel database.")

    with sub_t2:
        u1 = df_all[(df_all['Vincitore'] == g1) | (df_all['Sconfitto'] == g1)].tail(10).iloc[::-1]
        st.dataframe(u1[cols_v], hide_index=True, use_container_width=True)

    with sub_t3:
        u2 = df_all[(df_all['Vincitore'] == g2) | (df_all['Sconfitto'] == g2)].tail(10).iloc[::-1]
        st.dataframe(u2[cols_v], hide_index=True, use_container_width=True)

with tab_ranking:
    st.subheader("🏆 Classifica Rating Elo Attuale (Giocatori Attivi 2025–2026)")
    st.caption("Nota: il database termina al 22/11/2026 e non include gli aggiornamenti di classifica successivi (es. il ranking ATP attuale vede Zverev n.1, Sinner n.2 e Alcaraz n.3). 'Ultimo Rank DB' indica il ranking registrato all'ultimo match del giocatore nel file.")
    righe_rank = []
    for g in giocatori_attivi:
        r_g = elo_gen.get(g, 1500.0)
        r_h = elo_sup['Hard'].get(g, 1500.0)
        r_c = elo_sup['Clay'].get(g, 1500.0)
        r_gr = elo_sup['Grass'].get(g, 1500.0)
        info_g = stats_giocatore.get(g, {})
        rk_atp = info_g.get('rank', np.nan)
        pt_atp = info_g.get('punti', np.nan)
        dt_g = info_g.get('ultima_data', "-")
        righe_rank.append({
            "Giocatore": g,
            "Elo Generale": round(r_g, 1),
            "Elo Hard": round(r_h, 1),
            "Elo Clay": round(r_c, 1),
            "Elo Grass": round(r_gr, 1),
            "Ultimo Rank DB": int(rk_atp) if pd.notna(rk_atp) else None,
            "Ultimi Pti DB": int(pt_atp) if pd.notna(pt_atp) else None,
            "Data Ultimo Match": dt_g if pd.notna(dt_g) else "-"
        })
    df_rk = pd.DataFrame(righe_rank).sort_values("Elo Generale", ascending=False).reset_index(drop=True)
    df_rk.insert(0, "Pos. Elo", df_rk.index + 1)
    st.dataframe(df_rk.head(100), hide_index=True, use_container_width=True)

with tab_verifica:
    st.subheader("📈 Verifica Storica dei Tip Suggeriti (Backtest Point-in-Time)")
    st.caption("Per ogni match concluso il modello usa solo il Rating Elo maturato fino all'istante prima di scendere in campo.")

    stagioni_disp = sorted(df_pred_storico['Stagione'].unique().tolist(), reverse=True)
    col_v1, col_v2 = st.columns([2, 1])
    with col_v1:
        st_ver = st.selectbox("Seleziona stagione da verificare", stagioni_disp, index=0)
    with col_v2:
        sup_ver = st.selectbox("Filtra superficie", ["Tutte", "Hard", "Clay", "Grass"])

    df_sub_ver = df_pred_storico[df_pred_storico['Stagione'] == st_ver].copy()
    if sup_ver != "Tutte":
        df_sub_ver = df_sub_ver[df_sub_ver['Superficie'] == sup_ver]

    tot_tip = 0
    presi_tip = 0
    righe_ver = []

    for _, r in df_sub_ver.iterrows():
        pv = float(r['Prob_V'])
        ps = float(r['Prob_S'])
        stato_m = str(r.get('Stato_Match', 'Completed'))
        tot_g = r.get('Tot_Games_Real', np.nan)
        tb_r = r.get('TB_Real', np.nan)

        if pv >= soglia_tip_ver:
            tot_tip += 1
            presi_tip += 1
            esito_str = f"✅ {r['Vincitore']} ({pv:.0f}%)"
        elif ps >= soglia_tip_ver:
            tot_tip += 1
            esito_str = f"❌ {r['Sconfitto']} ({ps:.0f}%)"
        else:
            esito_str = "➖ Nessun Tip forte"

        if pd.notna(tot_g) and tot_g > 0:
            tb_txt = " | TB Sì" if (pd.notna(tb_r) and tb_r > 0) else ""
            esito_str += f" ({int(tot_g)} game{tb_txt})"
        elif stato_m != 'Completed':
            esito_str += f" [{stato_m}]"

        righe_ver.append({
            "Data": r['Data'],
            "Torneo": r['Torneo'],
            "Superficie": r['Superficie'],
            "Vincitore": r['Vincitore'],
            "Sconfitto": r['Sconfitto'],
            "Prob V / S": f"{pv:.0f}% / {ps:.0f}%",
            "Quota Media V / S": f"{r['Quota_V']:.2f} / {r['Quota_S']:.2f}" if pd.notna(r['Quota_V']) else "-",
            "Verifica Tip": esito_str
        })

    perc_ok = (presi_tip / tot_tip * 100.0) if tot_tip > 0 else 0.0
    vm1, vm2, vm3 = st.columns(3)
    vm1.metric("Tip Valutati", tot_tip)
    vm2.metric("Tip Andati a Segno", presi_tip)
    vm3.metric("Percentuale Successo", f"{perc_ok:.1f}%")

    if righe_ver:
        st.dataframe(pd.DataFrame(righe_ver[::-1]), hide_index=True, use_container_width=True)
    else:
        st.info("Nessun match trovato per i filtri selezionati.")
