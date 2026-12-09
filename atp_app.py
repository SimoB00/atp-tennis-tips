import io
import os
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import urllib.request
import json
import re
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
    .singola-box {
        background: linear-gradient(135deg, #162238 0%, #1E293B 100%);
        border: 1px solid #38BDF8;
        border-left: 5px solid #38BDF8;
        border-radius: 10px;
        padding: 14px 18px;
        margin-top: 8px;
        margin-bottom: 12px;
    }
    .singola-leg {
        background-color: #0F172A;
        color: #7DD3FC;
        padding: 6px 12px;
        border-radius: 6px;
        border: 1px solid #0284C7;
        display: inline-block;
        margin: 4px 6px 4px 0;
        font-weight: 600;
        font-size: 0.95rem;
    }
</style>
""", unsafe_allow_html=True)

DATA_FILE = "atp_storico.csv"

ALIAS_GIOCATORI = {
    "Al Mutawa J.": "Al-Mutawa J.",
    "Antonio Vergara Del Puerto M.": "Antonio Vergara del Puerto M.",
    "Aragone J.": "Aragone J.C.",
    "Aragone JC": "Aragone J.C.",
    "Bailly G.": "Bailly G.A.",
    "Barrios Vera M.T.": "Barrios Vera T.",
    "Carreno-Busta P.": "Carreno Busta P.",
    "De Bakker T.": "de Bakker T.",
    "De Jong J.": "de Jong J.",
    "De Minaur A.": "de Minaur A.",
    "Dutra Da Silva D.": "Dutra da Silva D.",
    "Elahi Galan D.": "Galan D.E.",
    "Galan D.": "Galan D.E.",
    "Gomez F.": "Gomez F.A.",
    '"Guto" Miguel L.': "Guto Miguel L.",
    "Herbert P.": "Herbert P.H.",
    "Herbert P.H": "Herbert P.H.",
    "Hernandez-Fernandez J": "Hernandez-Fernandez J.",
    "Huesler M.": "Huesler M.A.",
    "Josef Schwaerzler J.": "Schwaerzler J.",
    "Schwaerzler J.J.": "Schwaerzler J.",
    "Kwiatkowski T.": "Kwiatkowski T.S.",
    "Kwon S.": "Kwon S.W.",
    "Lee D.": "Lee D.H.",
    "Li Zh.": "Li Z.",
    "Lopez-Perez E.": "Lopez Perez E.",
    "Lu Y.": "Lu Y.H.",
    "Mathieu P.": "Mathieu P.H.",
    "Mccabe J.": "McCabe J.",
    "Mcdonald M.": "McDonald M.",
    "Mcgee J.": "McGee J.",
    "Moroni G.": "Moroni G.M.",
    "Munoz De La Nava D.": "Munoz de la Nava D.",
    "Munoz-De La Nava D.": "Munoz de la Nava D.",
    "Nam J.": "Nam J.S.",
    "O Connell C.": "O'Connell C.",
    "Pucinelli De Almeida M.": "Pucinelli de Almeida M.",
    "Silva F.": "Silva F.F.",
    "Smith J.": "Smith J.P.",
    "Stebe C.": "Stebe C.M.",
    "Struff J.": "Struff J.L.",
    "Trotter J.": "Trotter J.K.",
    "Tseng C. H.": "Tseng C.H.",
    "Tseng C.": "Tseng C.H.",
    "Tsonga J.": "Tsonga J.W.",
    "Van De Zandschulp B.": "van de Zandschulp B.",
    "Van Rijthoven T.": "van Rijthoven T.",
    "Wolf J.": "Wolf J.J.",
    "Wu T.": "Wu T.L.",
    "Zayid M.": "Zayid M.S.",
    "Zhang Ze": "Zhang Ze.",
}

def normalizza_nome_giocatore(nome, nomi_db=None):
    """Normalizza varianti di nome/iniziali tra database CSV e feed live (es. 'Josef Schwaerzler J.' -> 'Schwaerzler J.')."""
    if nome is None or (isinstance(nome, float) and np.isnan(nome)):
        return ""
    s = re.sub(r'\s+', ' ', str(nome).strip())
    if not s or s.lower() == 'nan':
        return ""

    if s in ALIAS_GIOCATORI:
        s = ALIAS_GIOCATORI[s]

    if nomi_db:
        if s in nomi_db:
            return s
        # Rimuove eventuali nomi propri extra davanti a "Cognome Iniziale." (es. "Josef Schwaerzler J." -> "Schwaerzler J.")
        m_multi = re.match(r'^([A-Z][a-z]+)\s+([A-Z][A-Za-z\'\-]+(?:\s+[A-Za-z\'\-]+)*)\s+([A-Z](?:\.[A-Z])*\.?)$', s)
        if m_multi:
            cand = f"{m_multi.group(2).strip()} {m_multi.group(3).strip()}"
            if cand in ALIAS_GIOCATORI:
                cand = ALIAS_GIOCATORI[cand]
            if cand in nomi_db:
                return cand
        # Prova prima iniziale del cognome/nome invertito (es. "J. Schwaerzler" -> "Schwaerzler J.")
        m_inv = re.match(r'^([A-Z]\.(?:[A-Z]\.)?)\s+(.+)$', s)
        if m_inv:
            cand_inv = f"{m_inv.group(2).strip()} {m_inv.group(1).strip()}"
            if cand_inv in ALIAS_GIOCATORI:
                cand_inv = ALIAS_GIOCATORI[cand_inv]
            if cand_inv in nomi_db:
                return cand_inv

    return s

@st.cache_data(ttl=3600)
def carica_dati():
    df = pd.read_csv(DATA_FILE, encoding="utf-8-sig")
    df['Data_dt'] = pd.to_datetime(df['Data'], dayfirst=True, errors='coerce')
    df = df.dropna(subset=['Data_dt', 'Vincitore', 'Sconfitto']).sort_values(['Data_dt', 'ID_Torneo']).reset_index(drop=True)
    df['Vincitore'] = df['Vincitore'].map(normalizza_nome_giocatore)
    df['Sconfitto'] = df['Sconfitto'].map(normalizza_nome_giocatore)
    df['Superficie'] = df['Superficie'].fillna('Hard').astype(str).str.strip()
    df['Stato_Match'] = df['Stato_Match'].fillna('Completed').astype(str).str.strip()
    for col in [
        'Ace_V', 'Ace_S', 'DF_V', 'DF_S',
        'BP_Salvati_V', 'BP_Salvati_S', 'BP_Concessi_V', 'BP_Concessi_S',
        'Game_Servizio_V', 'Game_Servizio_S', 'Punti_Servizio_V', 'Punti_Servizio_S', 'Prima_In_V', 'Prima_In_S'
    ]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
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
    conteggio_match = {}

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

        rw_blend = 0.5 * rw_g + 0.5 * rw_s
        rl_blend = 0.5 * rl_g + 0.5 * rl_s

        prob_w = 1.0 / (1.0 + 10.0 ** ((rl_blend - rw_blend) / 400.0))
        if best_of[i] == 5:
            p = prob_w
            prob_w = (p ** 3) * (1 + 3 * (1 - p) + 6 * ((1 - p) ** 2))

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

        ace_v_val = pd.to_numeric(df_s['Ace_V'].values[i], errors='coerce') if 'Ace_V' in df_s.columns else np.nan
        ace_s_val = pd.to_numeric(df_s['Ace_S'].values[i], errors='coerce') if 'Ace_S' in df_s.columns else np.nan
        ace_tot_real = (float(ace_v_val) + float(ace_s_val)) if (pd.notna(ace_v_val) and pd.notna(ace_s_val)) else np.nan

        df_v_val = pd.to_numeric(df_s['DF_V'].values[i], errors='coerce') if 'DF_V' in df_s.columns else np.nan
        df_s_val = pd.to_numeric(df_s['DF_S'].values[i], errors='coerce') if 'DF_S' in df_s.columns else np.nan
        df_tot_real = (float(df_v_val) + float(df_s_val)) if (pd.notna(df_v_val) and pd.notna(df_s_val)) else np.nan

        brk_tot_real = np.nan
        if {'BP_Concessi_V', 'BP_Salvati_V', 'BP_Concessi_S', 'BP_Salvati_S'}.issubset(set(df_s.columns)):
            bcv = pd.to_numeric(df_s['BP_Concessi_V'].values[i], errors='coerce')
            bsv = pd.to_numeric(df_s['BP_Salvati_V'].values[i], errors='coerce')
            bcs = pd.to_numeric(df_s['BP_Concessi_S'].values[i], errors='coerce')
            bss = pd.to_numeric(df_s['BP_Salvati_S'].values[i], errors='coerce')
            if pd.notna(bcv) and pd.notna(bsv) and pd.notna(bcs) and pd.notna(bss):
                brk_tot_real = max(0.0, float(bcv) - float(bsv)) + max(0.0, float(bcs) - float(bss))

        bo_int = int(best_of[i]) if pd.notna(best_of[i]) else 3
        diff_elo_i = abs(rw_blend - rl_blend)
        p3_i = max(31.0, min(40.5, 40.0 - (diff_elo_i / 28.0))) / 100.0
        sbil_i = abs(prob_w - (1.0 - prob_w))
        agg_eq_i = (0.35 - sbil_i) * 1.4
        games_att_i = (9.7 * 2.0) + (p3_i * 9.3) + agg_eq_i if bo_int == 3 else np.nan
        sup_tb_b = {'Grass': 0.065, 'Hard': 0.02, 'Clay': -0.045}.get(sup, 0.0)
        p_tb_set_i = max(0.07, min(0.36, 0.179 + sup_tb_b))
        prob_tb_i = max(12.0, min(60.0, (1.0 - ((1.0 - p_tb_set_i) ** (2.0 + p3_i))) * 100.0))

        storico_pred.append({
            'Stagione': int(stagioni[i]),
            'Data': date_str[i],
            'Torneo': tornei[i],
            'Superficie': sup,
            'Turno': turni[i],
            'Al_Meglio_Di': bo_int,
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
            'Games_Att_BO3': games_att_i,
            'TB_Real': tb_count_real if has_games_real else np.nan,
            'Prob_TB_Att': prob_tb_i,
            'Ace_Tot_Real': ace_tot_real,
            'DF_Tot_Real': df_tot_real,
            'Brk_Tot_Real': brk_tot_real
        })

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

        conteggio_match[w] = conteggio_match.get(w, 0) + 1
        conteggio_match[l] = conteggio_match.get(l, 0) + 1

        if l not in stats_giocatore:
            stats_giocatore[l] = {'rank': np.nan, 'punti': np.nan, 'ultima_data': pd.NaT}
        if pd.notna(rank_s[i]):
            stats_giocatore[l]['rank'] = int(rank_s[i])
            stats_giocatore[l]['ultima_data'] = date_str[i]
        if 'Punti_Sconfitto' in df_s.columns and pd.notna(df_s['Punti_Sconfitto'].values[i]):
            stats_giocatore[l]['punti'] = int(df_s['Punti_Sconfitto'].values[i])

    for p_name, cnt_m in conteggio_match.items():
        if p_name not in stats_giocatore:
            stats_giocatore[p_name] = {'rank': np.nan, 'punti': np.nan, 'ultima_data': pd.NaT}
        stats_giocatore[p_name]['n_match'] = int(cnt_m)

    return elo_gen, elo_sup, stats_giocatore, pd.DataFrame(storico_pred)

def _stima_aggiustamento_rank_campione(df_all, giocatore, n_match_db):
    if n_match_db >= 15:
        return 0.0
    sub_w = df_all[(df_all['Vincitore'] == giocatore) & df_all['Rank_Vincitore'].notna()]
    sub_l = df_all[(df_all['Sconfitto'] == giocatore) & df_all['Rank_Sconfitto'].notna()]
    ultimo_rk = np.nan
    if not sub_w.empty and not sub_l.empty:
        idx_w = sub_w.index[-1]
        idx_l = sub_l.index[-1]
        ultimo_rk = float(sub_w.loc[idx_w, 'Rank_Vincitore']) if idx_w > idx_l else float(sub_l.loc[idx_l, 'Rank_Sconfitto'])
    elif not sub_w.empty:
        ultimo_rk = float(sub_w['Rank_Vincitore'].iloc[-1])
    elif not sub_l.empty:
        ultimo_rk = float(sub_l['Rank_Sconfitto'].iloc[-1])

    if np.isnan(ultimo_rk) or ultimo_rk <= 0:
        return 0.0

    peso_mancanza = max(0.25, min(1.0, (15.0 - n_match_db) / 12.0))
    scostamento_rk = -95.0 * np.log10(max(25.0, ultimo_rk) / 110.0)
    scostamento_rk = max(-160.0, min(90.0, scostamento_rk))
    return float(scostamento_rk * peso_mancanza)

def analizza_sfida_atp(df_all, elo_gen, elo_sup, g1, g2, superficie='Hard', al_meglio_di=3, quota_g1=0.0, quota_g2=0.0, soglia_tip=65.0, torneo_nome='', peso_torneo=1.0, stats_giocatore=None, formato_4_game=None):
    n_m1 = int((stats_giocatore or {}).get(g1, {}).get('n_match', 0))
    n_m2 = int((stats_giocatore or {}).get(g2, {}).get('n_match', 0))

    adj1 = _stima_aggiustamento_rank_campione(df_all, g1, n_m1)
    adj2 = _stima_aggiustamento_rank_campione(df_all, g2, n_m2)

    r1_g = elo_gen.get(g1, 1500.0) + adj1
    r2_g = elo_gen.get(g2, 1500.0) + adj2
    r1_s = elo_sup.get(superficie, {}).get(g1, 1500.0) + adj1
    r2_s = elo_sup.get(superficie, {}).get(g2, 1500.0) + adj2

    r1_blend = 0.5 * r1_g + 0.5 * r1_s
    r2_blend = 0.5 * r2_g + 0.5 * r2_s

    gap_pesato = (r2_blend - r1_blend) * float(peso_torneo)
    p1 = 1.0 / (1.0 + 10.0 ** (gap_pesato / 400.0))
    if al_meglio_di == 5:
        p1 = (p1 ** 3) * (1 + 3 * (1 - p1) + 6 * ((1 - p1) ** 2))
    p2 = 1.0 - p1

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

    h2h = df_all[((df_all['Vincitore'] == g1) & (df_all['Sconfitto'] == g2)) |
                 ((df_all['Vincitore'] == g2) & (df_all['Sconfitto'] == g1))]
    h2h_1 = int((h2h['Vincitore'] == g1).sum())
    h2h_2 = int((h2h['Vincitore'] == g2).sum())

    diff_elo = abs(r1_blend - r2_blend)
    prob_3_set = max(31.0, min(40.5, 40.0 - (diff_elo / 28.0)))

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

    is_ng = _is_next_gen_torneo(torneo_nome) if formato_4_game is None else bool(formato_4_game)
    if is_ng:
        al_meglio_di = 5

    mg1 = media_game_set(g1, superficie)
    mg2 = media_game_set(g2, superficie)
    media_game_set_tot = ((mg1 + mg2) / 2.0) * 2.0
    if is_ng:
        # Set ai 4 game (tie-break sul 3-3, No-Ad): media set ~6.2 - 7.1 game invece di ~9.7
        media_game_set_tot = max(5.8, min(7.4, media_game_set_tot * 0.67))

    min_match_sfida = min(n_m1, n_m2)
    soglia_tip_eff = float(soglia_tip)
    if min_match_sfida < 6:
        soglia_tip_eff = min(85.0, float(soglia_tip) + 8.0)
    elif min_match_sfida < 10:
        soglia_tip_eff = min(85.0, float(soglia_tip) + 4.0)

    tips = []
    p1_pct = p1 * 100.0
    p2_pct = p2 * 100.0
    p3_frac = prob_3_set / 100.0

    # 1. Mercato principale Match / Set (evita duplicazioni ridondanti sullo stesso esito)
    has_match_tip = False
    if p1_pct >= soglia_tip_eff:
        has_match_tip = True
        tips.append(f"Vittoria {g1} ({p1_pct:.1f}%)")
        if al_meglio_di == 3:
            p1_2_0 = p1_pct * (1.0 - p3_frac * 0.85)
            p1_2_1 = max(0.0, p1_pct - p1_2_0)
            if p1_pct >= 75.0 and p1_2_0 >= 60.0:
                tips.append(f"2-0 Secco {g1} (~{p1_2_0:.0f}% vs 2-1 ~{p1_2_1:.0f}%)")
            elif p1_2_1 >= 24.0:
                tips.append(f"Vittoria {g1} — possibile 2-1 (~{p1_2_1:.0f}%)")
    elif p2_pct >= soglia_tip_eff:
        has_match_tip = True
        tips.append(f"Vittoria {g2} ({p2_pct:.1f}%)")
        if al_meglio_di == 3:
            p2_2_0 = p2_pct * (1.0 - p3_frac * 0.85)
            p2_2_1 = max(0.0, p2_pct - p2_2_0)
            if p2_pct >= 75.0 and p2_2_0 >= 60.0:
                tips.append(f"2-0 Secco {g2} (~{p2_2_0:.0f}% vs 2-1 ~{p2_2_1:.0f}%)")
            elif p2_2_1 >= 24.0:
                tips.append(f"Vittoria {g2} — possibile 2-1 (~{p2_2_1:.0f}%)")
    else:
        if al_meglio_di == 3 and prob_3_set >= 36.0:
            tips.append(f"Sfida aperta — Prob. 3° Set {prob_3_set:.0f}% (Quota equa ~{100.0/prob_3_set:.2f})")
        elif al_meglio_di == 5 and diff_elo <= 90.0:
            tips.append(f"Match equilibrato al meglio dei 5 set (Gap Elo {diff_elo:.0f} pt)")

    # 2. 1° Set o Almeno 1 Set (solo se non già coperto da vittoria netta o se aggiunge informazione distinta)
    forma_diff_1s = ((forma1_sup - forma2_sup) * 0.14) if (n1_sup >= 3 and n2_sup >= 3) else 0.0
    p1_1set_win = 50.0 + ((p1_pct - 50.0) * 0.86) + forma_diff_1s
    p1_1set_win = max(18.0, min(84.0, p1_1set_win))
    p2_1set_win = 100.0 - p1_1set_win
    soglia_1set_win = max(65.0, soglia_tip_eff)
    if (not has_match_tip) and p1_1set_win >= soglia_1set_win:
        tips.append(f"1° Set {g1} ({p1_1set_win:.0f}%)")
    elif (not has_match_tip) and p2_1set_win >= soglia_1set_win:
        tips.append(f"1° Set {g2} ({p2_1set_win:.0f}%)")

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

    soglia_1set = max(74.0, soglia_tip_eff + 8.0)
    if p1_pct < soglia_tip_eff and p1_1set >= soglia_1set:
        tips.append(f"{g1} +1.5 Set / Almeno 1 Set ({p1_1set:.0f}%)")
    if p2_pct < soglia_tip_eff and p2_1set >= soglia_1set:
        tips.append(f"{g2} +1.5 Set / Almeno 1 Set ({p2_1set:.0f}%)")

    # 3. Game Totali & Tie-Break (adattato anche a BO5 e Next Gen set ai 4 game + No-Ad)
    sbilanciamento = abs(p1_pct - p2_pct) / 100.0
    aggiust_equilibrio = (0.35 - sbilanciamento) * (0.9 if is_ng else 1.4)
    if al_meglio_di == 5:
        eq_5 = max(0.0, min(1.0, 1.0 - (sbilanciamento * 1.35)))
        set_attesi_5 = 3.0 + (eq_5 * 1.65)
        game_attesi_match = (media_game_set_tot * set_attesi_5) + aggiust_equilibrio
    else:
        media_set_3 = max(5.5 if is_ng else 8.5, media_game_set_tot * 0.96)
        game_attesi_match = (media_game_set_tot * 2.0) + (p3_frac * media_set_3) + aggiust_equilibrio

    if is_ng:
        soglia_ov_gm_tot = max(19.5, min(28.5, np.floor(game_attesi_match - 0.6) + 0.5))
        soglia_un_gm_tot = max(20.5, min(29.5, np.floor(game_attesi_match + 0.6) + 0.5))
    elif al_meglio_di == 5:
        soglia_ov_gm_tot = max(29.5, min(44.5, np.floor(game_attesi_match - 1.2) + 0.5))
        soglia_un_gm_tot = max(30.5, min(45.5, np.floor(game_attesi_match + 1.2) + 0.5))
    else:
        soglia_ov_gm_tot = max(18.5, min(26.5, np.floor(game_attesi_match - 0.7) + 0.5))
        soglia_un_gm_tot = max(19.5, min(27.5, np.floor(game_attesi_match + 0.7) + 0.5))

    p_ov_gm_tot = _prob_over_discreto(game_attesi_match, soglia_ov_gm_tot, dispersione=1.6)
    p_un_gm_tot = _prob_under_discreto(game_attesi_match, soglia_un_gm_tot, dispersione=1.6)

    soglia_tot_tip = max(60.0, float(soglia_tip_eff) - 4.0)
    torneo_lbl_tot = f" [{torneo_nome}]" if torneo_nome else ""
    if p_ov_gm_tot >= soglia_tot_tip:
        tips.append(f"Over {soglia_ov_gm_tot:.1f} Game Totali{torneo_lbl_tot} ({p_ov_gm_tot:.0f}%, attesi {game_attesi_match:.1f} su {superficie})")
    elif p_un_gm_tot >= soglia_tot_tip:
        tips.append(f"Under {soglia_un_gm_tot:.1f} Game Totali{torneo_lbl_tot} ({p_un_gm_tot:.0f}%, attesi {game_attesi_match:.1f} su {superficie})")

    sup_tb_bonus = {'Grass': 0.065, 'Hard': 0.02, 'Clay': -0.045}.get(superficie, 0.0)
    base_ref_set = 6.5 if is_ng else 9.6
    noad_tb_adj = -0.025 if is_ng else 0.0
    game_tb_adj = max(-0.045, min(0.085, (media_game_set_tot - base_ref_set) * 0.04))
    prob_tb_set = max(0.06, min(0.36, 0.179 + sup_tb_bonus + game_tb_adj + noad_tb_adj))
    n_set_tb = 3.6 if (al_meglio_di == 5 and is_ng) else (3.8 if al_meglio_di == 5 else (2.0 + p3_frac))
    prob_tb_match = max(12.0, min(68.0, (1.0 - ((1.0 - prob_tb_set) ** n_set_tb)) * 100.0))
    if prob_tb_match >= 41.0:
        tips.append(f"Sì Tie-Break Match ({prob_tb_match:.0f}%)")

    # 4. Statistiche Servizio & Break (soglia più selettiva per ridurre la varianza)
    st_serv = calcola_attese_ace_df_break(df_all, g1, g2, superficie, game_attesi_match, is_next_gen=is_ng)
    gm_g1 = _stima_game_giocatore(df_all, g1, superficie, p1_pct, p1_1set, game_attesi_match, al_meglio_di=al_meglio_di, is_next_gen=is_ng, torneo_nome=torneo_nome)
    gm_g2 = _stima_game_giocatore(df_all, g2, superficie, p2_pct, p2_1set, game_attesi_match, al_meglio_di=al_meglio_di, is_next_gen=is_ng, torneo_nome=torneo_nome)
    hcp_info = _calcola_handicap_games(g1, g2, gm_g1, gm_g2, p1_pct, p2_pct, game_attesi_match, al_meglio_di=al_meglio_di, is_next_gen=is_ng)
    extra_1s_combo = _stima_1set_games_e_combo(
        df_all, g1, g2, superficie, p1_pct, p2_pct, p1_1set_win, p2_1set_win,
        game_attesi_match, al_meglio_di=al_meglio_di, is_next_gen=is_ng
    )
    soglia_stat_tip = max(58.0, float(soglia_tip_eff) - 5.0)

    if st_serv['p_over_ace_tot'] >= soglia_stat_tip:
        tips.append(f"Over {st_serv['soglia_ace_tot']:.1f} Ace ({st_serv['p_over_ace_tot']:.0f}%, attesi {st_serv['ace_tot_att']:.1f})")
    elif st_serv['p_under_ace_tot'] >= soglia_stat_tip:
        tips.append(f"Under {st_serv['soglia_ace_under']:.1f} Ace ({st_serv['p_under_ace_tot']:.0f}%, attesi {st_serv['ace_tot_att']:.1f})")

    if st_serv['p_over_df_tot'] >= soglia_stat_tip:
        tips.append(f"Over {st_serv['soglia_df_tot']:.1f} Doppi Falli ({st_serv['p_over_df_tot']:.0f}%, attesi {st_serv['df_tot_att']:.1f})")
    elif st_serv['p_under_df_tot'] >= soglia_stat_tip:
        tips.append(f"Under {st_serv['soglia_df_under']:.1f} Doppi Falli ({st_serv['p_under_df_tot']:.0f}%, attesi {st_serv['df_tot_att']:.1f})")

    if st_serv['p_over_brk_tot'] >= soglia_stat_tip:
        tips.append(f"Over {st_serv['soglia_brk_tot']:.1f} Break ({st_serv['p_over_brk_tot']:.0f}%, attesi {st_serv['brk_tot_att']:.1f})")
    elif st_serv['p_under_brk_tot'] >= soglia_stat_tip:
        tips.append(f"Under {st_serv['soglia_brk_under']:.1f} Break ({st_serv['p_under_brk_tot']:.0f}%, attesi {st_serv['brk_tot_att']:.1f})")

    if st_serv['p_over_bp_tot'] >= (soglia_stat_tip + 2.0):
        tips.append(f"Over {st_serv['soglia_bp_tot']:.1f} Palle Break ({st_serv['p_over_bp_tot']:.0f}%, attese {st_serv['bp_tot_att']:.1f})")
    elif st_serv['p_under_bp_tot'] >= (soglia_stat_tip + 2.0):
        tips.append(f"Under {st_serv['soglia_bp_tot']:.1f} Palle Break ({st_serv['p_under_bp_tot']:.0f}%, attese {st_serv['bp_tot_att']:.1f})")

    if extra_1s_combo['p_over_s1_game'] >= (soglia_stat_tip + 2.0):
        tips.append(f"Over {extra_1s_combo['soglia_s1_game']:.1f} Game 1° Set ({extra_1s_combo['p_over_s1_game']:.0f}%, attesi {extra_1s_combo['s1_game_att']:.1f})")
    elif extra_1s_combo['p_under_s1_game'] >= (soglia_stat_tip + 2.0):
        tips.append(f"Under {extra_1s_combo['soglia_s1_game']:.1f} Game 1° Set ({extra_1s_combo['p_under_s1_game']:.0f}%, attesi {extra_1s_combo['s1_game_att']:.1f})")

    if st_serv['p_over_brk_g1'] >= (soglia_stat_tip + 3.0):
        tips.append(f"{g1} Over {st_serv['soglia_brk_g1']:.1f} Break ({st_serv['p_over_brk_g1']:.0f}%, attesi {st_serv['brk2_sub_att']:.1f})")
    if st_serv['p_over_brk_g2'] >= (soglia_stat_tip + 3.0):
        tips.append(f"{g2} Over {st_serv['soglia_brk_g2']:.1f} Break ({st_serv['p_over_brk_g2']:.0f}%, attesi {st_serv['brk1_sub_att']:.1f})")

    # 4b. Over/Under Game Singolo Giocatore (Game vinti e Game al servizio)
    soglia_gm_gioc = max(60.0, soglia_stat_tip + 2.0)
    torneo_tag = f" [{torneo_nome}]" if torneo_nome else ""
    if gm_g1['p_over_vinti'] >= soglia_gm_gioc:
        tips.append(f"{g1} Over {gm_g1['soglia_ov_vinti']:.1f} Game{torneo_tag} ({gm_g1['p_over_vinti']:.0f}%, attesi {gm_g1['game_vinti_att']:.1f})")
    elif gm_g1['p_under_vinti'] >= soglia_gm_gioc:
        tips.append(f"{g1} Under {gm_g1['soglia_un_vinti']:.1f} Game{torneo_tag} ({gm_g1['p_under_vinti']:.0f}%, attesi {gm_g1['game_vinti_att']:.1f})")

    if gm_g2['p_over_vinti'] >= soglia_gm_gioc:
        tips.append(f"{g2} Over {gm_g2['soglia_ov_vinti']:.1f} Game{torneo_tag} ({gm_g2['p_over_vinti']:.0f}%, attesi {gm_g2['game_vinti_att']:.1f})")
    elif gm_g2['p_under_vinti'] >= soglia_gm_gioc:
        tips.append(f"{g2} Under {gm_g2['soglia_un_vinti']:.1f} Game{torneo_tag} ({gm_g2['p_under_vinti']:.0f}%, attesi {gm_g2['game_vinti_att']:.1f})")

    if gm_g1['p_over_srv'] >= (soglia_gm_gioc + 2.0):
        tips.append(f"{g1} Over {gm_g1['soglia_srv']:.1f} Game Servizio ({gm_g1['p_over_srv']:.0f}%, attesi {gm_g1['game_srv_att']:.1f})")
    elif gm_g1['p_under_srv'] >= (soglia_gm_gioc + 2.0):
        tips.append(f"{g1} Under {gm_g1['soglia_srv']:.1f} Game Servizio ({gm_g1['p_under_srv']:.0f}%, attesi {gm_g1['game_srv_att']:.1f})")

    if gm_g2['p_over_srv'] >= (soglia_gm_gioc + 2.0):
        tips.append(f"{g2} Over {gm_g2['soglia_srv']:.1f} Game Servizio ({gm_g2['p_over_srv']:.0f}%, attesi {gm_g2['game_srv_att']:.1f})")
    elif gm_g2['p_under_srv'] >= (soglia_gm_gioc + 2.0):
        tips.append(f"{g2} Under {gm_g2['soglia_srv']:.1f} Game Servizio ({gm_g2['p_under_srv']:.0f}%, attesi {gm_g2['game_srv_att']:.1f})")

    # 5. Value Bet (solo con campione storico affidabile)
    if min_match_sfida >= 10:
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

    hold1, brk_ret1, _ = _calcola_hold_e_break_pct(df_all, g1, superficie)
    hold2, brk_ret2, _ = _calcola_hold_e_break_pct(df_all, g2, superficie)

    candidati_singola = [
        ("Vittoria Match", f"Vittoria {g1}", float(p1_pct)),
        ("Vittoria Match", f"Vittoria {g2}", float(p2_pct)),
        ("1° Set", f"1° Set {g1}", float(p1_1set_win)),
        ("1° Set", f"1° Set {g2}", float(p2_1set_win)),
        ("Handicap Set", f"{g1} Almeno 1 Set (+1.5 Set)", float(p1_1set)),
        ("Handicap Set", f"{g2} Almeno 1 Set (+1.5 Set)", float(p2_1set)),
        ("Ace Totali", f"Over {st_serv['soglia_ace_tot']:.1f} Ace (attesi {st_serv['ace_tot_att']:.1f})", float(st_serv['p_over_ace_tot'])),
        ("Ace Totali", f"Under {st_serv['soglia_ace_under']:.1f} Ace (attesi {st_serv['ace_tot_att']:.1f})", float(st_serv['p_under_ace_tot'])),
        ("Doppi Falli", f"Over {st_serv['soglia_df_tot']:.1f} Doppi Falli (attesi {st_serv['df_tot_att']:.1f})", float(st_serv['p_over_df_tot'])),
        ("Doppi Falli", f"Under {st_serv['soglia_df_under']:.1f} Doppi Falli (attesi {st_serv['df_tot_att']:.1f})", float(st_serv['p_under_df_tot'])),
        ("Break Totali", f"Over {st_serv['soglia_brk_tot']:.1f} Break (attesi {st_serv['brk_tot_att']:.1f})", float(st_serv['p_over_brk_tot'])),
        ("Break Totali", f"Under {st_serv['soglia_brk_under']:.1f} Break (attesi {st_serv['brk_tot_att']:.1f})", float(st_serv['p_under_brk_tot'])),
        ("Break Giocatore", f"{g1} Over {st_serv['soglia_brk_g1']:.1f} Break (attesi {st_serv['brk2_sub_att']:.1f})", float(st_serv['p_over_brk_g1'])),
        ("Break Giocatore", f"{g2} Over {st_serv['soglia_brk_g2']:.1f} Break (attesi {st_serv['brk1_sub_att']:.1f})", float(st_serv['p_over_brk_g2'])),
    ]
    candidati_singola.append(("Game Totali", f"Over {soglia_ov_gm_tot:.1f} Game Totali{torneo_tag} (attesi {game_attesi_match:.1f})", float(p_ov_gm_tot)))
    candidati_singola.append(("Game Totali", f"Under {soglia_un_gm_tot:.1f} Game Totali{torneo_tag} (attesi {game_attesi_match:.1f})", float(p_un_gm_tot)))
    candidati_singola.append(("Game Giocatore", f"{g1} Over {gm_g1['soglia_ov_vinti']:.1f} Game{torneo_tag} (attesi {gm_g1['game_vinti_att']:.1f})", gm_g1['p_over_vinti']))
    candidati_singola.append(("Game Giocatore", f"{g1} Under {gm_g1['soglia_un_vinti']:.1f} Game{torneo_tag} (attesi {gm_g1['game_vinti_att']:.1f})", gm_g1['p_under_vinti']))
    candidati_singola.append(("Game Giocatore", f"{g2} Over {gm_g2['soglia_ov_vinti']:.1f} Game{torneo_tag} (attesi {gm_g2['game_vinti_att']:.1f})", gm_g2['p_over_vinti']))
    candidati_singola.append(("Game Giocatore", f"{g2} Under {gm_g2['soglia_un_vinti']:.1f} Game{torneo_tag} (attesi {gm_g2['game_vinti_att']:.1f})", gm_g2['p_under_vinti']))

    fattore_campione = 1.0
    if min_match_sfida < 6:
        fattore_campione = 0.72
    elif min_match_sfida < 10:
        fattore_campione = 0.84

    # Include anche giocate ad alta probabilità su set / game / break / tie-break / risultato secco
    p3_alta_prob = max(0.0, min(95.0, 100.0 - float(prob_3_set)))
    if al_meglio_di == 3:
        candidati_singola.append(("Set Totali", f"Match in 2 Set (No 3° Set)", p3_alta_prob))
        p1_20_val = float(p1_pct) * (1.0 - float(p3_frac) * 0.85)
        p2_20_val = float(p2_pct) * (1.0 - float(p3_frac) * 0.85)
        if p1_20_val >= 65.0:
            candidati_singola.append(("Risultato Esatto", f"2-0 {g1}", p1_20_val))
        if p2_20_val >= 65.0:
            candidati_singola.append(("Risultato Esatto", f"2-0 {g2}", p2_20_val))

    p_no_tb = max(40.0, min(92.0, 100.0 - float(prob_tb_match)))
    if p_no_tb >= 68.0:
        candidati_singola.append(("Tie-Break", f"No Tie-Break Match", p_no_tb))

    candidati_singola.append(("Game Servizio", f"{g1} Over {gm_g1['soglia_srv']:.1f} Game Servizio (attesi {gm_g1['game_srv_att']:.1f})", gm_g1['p_over_srv']))
    candidati_singola.append(("Game Servizio", f"{g1} Under {gm_g1['soglia_srv']:.1f} Game Servizio (attesi {gm_g1['game_srv_att']:.1f})", gm_g1['p_under_srv']))
    candidati_singola.append(("Game Servizio", f"{g2} Over {gm_g2['soglia_srv']:.1f} Game Servizio (attesi {gm_g2['game_srv_att']:.1f})", gm_g2['p_over_srv']))
    candidati_singola.append(("Game Servizio", f"{g2} Under {gm_g2['soglia_srv']:.1f} Game Servizio (attesi {gm_g2['game_srv_att']:.1f})", gm_g2['p_under_srv']))
    candidati_singola.extend(hcp_info['candidati'])
    candidati_singola.append(("Palle Break", f"Over {st_serv['soglia_bp_tot']:.1f} Palle Break (attese {st_serv['bp_tot_att']:.1f})", float(st_serv['p_over_bp_tot'])))
    candidati_singola.append(("Palle Break", f"Under {st_serv['soglia_bp_tot']:.1f} Palle Break (attese {st_serv['bp_tot_att']:.1f})", float(st_serv['p_under_bp_tot'])))
    candidati_singola.extend(extra_1s_combo['candidati'])

    # Aggiunge ai Tip Suggeriti anche Combo Esito + Game e Handicap Game quando superano una soglia selettiva
    soglia_extra_tip = max(63.0, float(soglia_tip_eff) - 2.0)
    combo_best = max(
        [
            (f"{g1} + Under {extra_1s_combo['soglia_combo_game']:.1f} Game", extra_1s_combo['p_g1_un_combo']),
            (f"{g1} + Over {extra_1s_combo['soglia_combo_game']:.1f} Game", extra_1s_combo['p_g1_ov_combo']),
            (f"{g2} + Under {extra_1s_combo['soglia_combo_game']:.1f} Game", extra_1s_combo['p_g2_un_combo']),
            (f"{g2} + Over {extra_1s_combo['soglia_combo_game']:.1f} Game", extra_1s_combo['p_g2_ov_combo']),
        ],
        key=lambda x: x[1]
    )
    if combo_best[1] >= soglia_extra_tip:
        tips.append(f"Combo {combo_best[0]} ({combo_best[1]:.0f}%, @{100.0/max(1.0, combo_best[1]):.2f})")

    hcp_best = max(
        [item for item in hcp_info.get('candidati', []) if item[0] == "Handicap Game"],
        key=lambda x: x[2],
        default=None
    )
    if hcp_best and hcp_best[2] >= (soglia_extra_tip + 2.0):
        tips.append(f"{hcp_best[1]} ({hcp_best[2]:.0f}%, @{100.0/max(1.0, hcp_best[2]):.2f})")

    candidati_pesati = []
    for merc, lbl, pr in candidati_singola:
        pr_cauta = float(pr) * fattore_campione
        peso_merc = 1.0
        if merc == "Handicap Set":
            peso_merc = 0.90
        elif merc == "1° Set":
            peso_merc = 0.95
        elif merc in ("Ace Totali", "Doppi Falli"):
            peso_merc = 0.92
        elif pr_cauta < 52.0:
            peso_merc = 0.85
        candidati_pesati.append((merc, lbl, pr_cauta, pr_cauta * peso_merc))

    candidati_pesati.sort(key=lambda x: x[2], reverse=True)
    # Seleziona le giocate con probabilità realmente alta (>= 68%), o in alternativa le migliori >= 60% su mercati distinti
    giocate_alta_prob = []
    mercati_usati = set()
    for merc, lbl, pr_cauta, _ in candidati_pesati:
        if pr_cauta >= 68.0 and merc not in mercati_usati:
            giocate_alta_prob.append((merc, lbl, pr_cauta))
            mercati_usati.add(merc)
        if len(giocate_alta_prob) >= 6:
            break

    if not giocate_alta_prob:
        for merc, lbl, pr_cauta, _ in sorted(candidati_pesati, key=lambda x: x[3], reverse=True):
            if pr_cauta >= 60.0 and merc not in mercati_usati:
                giocate_alta_prob.append((merc, lbl, pr_cauta))
                mercati_usati.add(merc)
            if len(giocate_alta_prob) >= 4:
                break

    miglior_singola = giocate_alta_prob[0] if giocate_alta_prob else None
    alternativa_singola = giocate_alta_prob[1] if len(giocate_alta_prob) > 1 else None

    return {
        **st_serv,
        'miglior_singola': miglior_singola,
        'giocate_alta_prob': giocate_alta_prob,
        'alternativa_singola': alternativa_singola,
        'hold1': hold1 * 100.0, 'hold2': hold2 * 100.0,
        'brk_ret1': brk_ret1 * 100.0, 'brk_ret2': brk_ret2 * 100.0,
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
        'n_match_1': n_m1,
        'n_match_2': n_m2,
        'basso_campione': (n_m1 < 10 or n_m2 < 10),
        'risultati_fissi': _calcola_risultati_esatti_probabili(g1, g2, p1_pct, p2_pct, prob_3_set, al_meglio_di=al_meglio_di),
        'handicap_games': hcp_info,
        'extra_1s_combo': extra_1s_combo,
        'soglia_ov_gm_tot': float(soglia_ov_gm_tot),
        'soglia_un_gm_tot': float(soglia_un_gm_tot),
        'p_ov_gm_tot': float(p_ov_gm_tot),
        'p_un_gm_tot': float(p_un_gm_tot),
        'gm_g1': gm_g1,
        'gm_g2': gm_g2,
        'soglia_tip_eff': soglia_tip_eff,
        'tips': tips
    }

def _poisson_cdf_std(k, mu):
    if mu is None or np.isnan(mu) or mu <= 0.0:
        return 1.0
    if k < 0:
        return 0.0
    tot = 0.0
    term = np.exp(-float(mu))
    for i in range(int(k) + 1):
        tot += term
        term = term * float(mu) / float(i + 1)
    return float(min(1.0, tot))

def _nbinom_cdf_std(k, r, p):
    if k < 0:
        return 0.0
    r_f = float(r)
    p_f = float(p)
    q_f = max(0.0, 1.0 - p_f)
    prob_0 = float(p_f ** r_f)
    tot = prob_0
    term = prob_0
    for i in range(1, int(k) + 1):
        term = term * ((float(i) + r_f - 1.0) / float(i)) * q_f
        tot += term
    return float(min(1.0, tot))

def _prob_over_discreto(lam, soglia, dispersione=1.0):
    if lam is None or np.isnan(lam) or lam <= 0:
        return 0.0
    k_int = int(np.floor(soglia))
    if dispersione <= 1.05:
        return float((1.0 - _poisson_cdf_std(k_int, lam)) * 100.0)
    r_param = max(0.5, lam / max(0.1, dispersione - 1.0))
    p_param = r_param / (r_param + lam)
    return float((1.0 - _nbinom_cdf_std(k_int, r_param, p_param)) * 100.0)

def _prob_under_discreto(lam, soglia, dispersione=1.0):
    if lam is None or np.isnan(lam) or lam <= 0:
        return 0.0
    if abs(soglia - round(soglia)) < 1e-9:
        k_int = int(round(soglia))
    else:
        k_int = int(np.floor(soglia))
    if dispersione <= 1.05:
        return float(_poisson_cdf_std(k_int, lam) * 100.0)
    r_param = max(0.5, lam / max(0.1, dispersione - 1.0))
    p_param = r_param / (r_param + lam)
    return float(_nbinom_cdf_std(k_int, r_param, p_param) * 100.0)

def _calcola_hold_e_break_pct(df_all, giocatore, superficie, peso_sup=0.7):
    needed = {'Game_Servizio_V', 'Game_Servizio_S', 'BP_Concessi_V', 'BP_Salvati_V', 'BP_Concessi_S', 'BP_Salvati_S'}
    if not needed.issubset(set(df_all.columns)):
        return 0.80, 0.20, 0

    sub_w = df_all[(df_all['Vincitore'] == giocatore) & df_all['Game_Servizio_V'].notna() & (df_all['Game_Servizio_V'] > 0) & df_all['BP_Concessi_V'].notna() & df_all['BP_Salvati_V'].notna()].tail(35).copy()
    sub_l = df_all[(df_all['Sconfitto'] == giocatore) & df_all['Game_Servizio_S'].notna() & (df_all['Game_Servizio_S'] > 0) & df_all['BP_Concessi_S'].notna() & df_all['BP_Salvati_S'].notna()].tail(35).copy()

    hold_n, hold_d, hold_w = [], [], []
    brk_n, brk_d, brk_w = [], [], []

    for idx_pos, (_, r) in enumerate(sub_w.iterrows()):
        wf = (0.5 + 0.5 * ((idx_pos + 1) / max(1, len(sub_w)))) * (1.0 if r.get('Superficie') == superficie else peso_sup)
        gm_v = float(r['Game_Servizio_V'])
        brk_sub_v = max(0.0, float(r['BP_Concessi_V']) - float(r['BP_Salvati_V']))
        hold_n.append(max(0.0, gm_v - brk_sub_v))
        hold_d.append(gm_v)
        hold_w.append(wf)
        if pd.notna(r.get('Game_Servizio_S')) and float(r['Game_Servizio_S']) > 0 and pd.notna(r.get('BP_Concessi_S')) and pd.notna(r.get('BP_Salvati_S')):
            brk_n.append(max(0.0, float(r['BP_Concessi_S']) - float(r['BP_Salvati_S'])))
            brk_d.append(float(r['Game_Servizio_S']))
            brk_w.append(wf)

    for idx_pos, (_, r) in enumerate(sub_l.iterrows()):
        wf = (0.5 + 0.5 * ((idx_pos + 1) / max(1, len(sub_l)))) * (1.0 if r.get('Superficie') == superficie else peso_sup)
        gm_s = float(r['Game_Servizio_S'])
        brk_sub_s = max(0.0, float(r['BP_Concessi_S']) - float(r['BP_Salvati_S']))
        hold_n.append(max(0.0, gm_s - brk_sub_s))
        hold_d.append(gm_s)
        hold_w.append(wf)
        if pd.notna(r.get('Game_Servizio_V')) and float(r['Game_Servizio_V']) > 0 and pd.notna(r.get('BP_Concessi_V')) and pd.notna(r.get('BP_Salvati_V')):
            brk_n.append(max(0.0, float(r['BP_Concessi_V']) - float(r['BP_Salvati_V'])))
            brk_d.append(float(r['Game_Servizio_V']))
            brk_w.append(wf)

    n_obs = len(hold_d)
    if n_obs < 4 or sum(hold_d) <= 0:
        return 0.80, 0.20, n_obs

    hold_est = float(np.sum(np.array(hold_w) * np.array(hold_n)) / np.sum(np.array(hold_w) * np.array(hold_d)))
    brk_est = float(np.sum(np.array(brk_w) * np.array(brk_n)) / np.sum(np.array(brk_w) * np.array(brk_d))) if sum(brk_d) > 0 else 0.20
    sh = min(1.0, n_obs / 15.0)
    hold_fin = max(0.45, min(0.97, sh * hold_est + (1.0 - sh) * 0.80))
    brk_fin = max(0.03, min(0.55, sh * brk_est + (1.0 - sh) * 0.20))
    return hold_fin, brk_fin, n_obs

def _stima_stat_servizio_giocatore(df_all, giocatore, superficie, col_v, col_s, fallback_rate_per_game, peso_sup=0.7):
    has_cols = (col_v in df_all.columns) and (col_s in df_all.columns) and ('Game_Servizio_V' in df_all.columns) and ('Game_Servizio_S' in df_all.columns)
    if not has_cols:
        return fallback_rate_per_game, 0

    mask_v = (df_all['Vincitore'] == giocatore) & df_all[col_v].notna() & df_all['Game_Servizio_V'].notna() & (df_all['Game_Servizio_V'] > 0)
    mask_s = (df_all['Sconfitto'] == giocatore) & df_all[col_s].notna() & df_all['Game_Servizio_S'].notna() & (df_all['Game_Servizio_S'] > 0)
    sub = df_all[mask_v | mask_s].tail(40).copy()

    val_list, gm_list, w_list = [], [], []
    n_sub = len(sub)
    for idx_pos, (_, r) in enumerate(sub.iterrows()):
        is_w = (r['Vincitore'] == giocatore) and pd.notna(r[col_v]) and pd.notna(r['Game_Servizio_V']) and float(r['Game_Servizio_V']) > 0
        is_l = (r['Sconfitto'] == giocatore) and pd.notna(r[col_s]) and pd.notna(r['Game_Servizio_S']) and float(r['Game_Servizio_S']) > 0
        if is_w:
            val_i = float(r[col_v])
            gm_i = float(r['Game_Servizio_V'])
        elif is_l:
            val_i = float(r[col_s])
            gm_i = float(r['Game_Servizio_S'])
        else:
            continue
        rec_w = 0.5 + 0.5 * ((idx_pos + 1) / max(1, n_sub))
        sup_w = 1.0 if r.get('Superficie') == superficie else peso_sup
        val_list.append(val_i)
        gm_list.append(gm_i)
        w_list.append(rec_w * sup_w)

    n_obs = len(val_list)
    if n_obs < 4 or sum(gm_list) <= 0:
        return fallback_rate_per_game, n_obs

    vals = np.array(val_list, dtype=float)
    gms = np.array(gm_list, dtype=float)
    pesi = np.array(w_list, dtype=float)
    rate_stimato = float(np.sum(pesi * vals) / np.sum(pesi * gms))
    shrink = min(1.0, n_obs / 15.0)
    rate_finale = shrink * rate_stimato + (1.0 - shrink) * fallback_rate_per_game
    return max(0.01, rate_finale), n_obs


def _stima_palle_break_giocatore(df_all, giocatore, superficie, fallback_bp_per_gm=0.34, peso_sup=0.7):
    needed = {'BP_Concessi_V', 'BP_Concessi_S', 'Game_Servizio_V', 'Game_Servizio_S'}
    if not needed.issubset(set(df_all.columns)):
        return fallback_bp_per_gm, fallback_bp_per_gm

    sub_w = df_all[(df_all['Vincitore'] == giocatore) & df_all['BP_Concessi_V'].notna() & df_all['Game_Servizio_V'].notna() & (df_all['Game_Servizio_V'] > 0)].tail(35).copy()
    sub_l = df_all[(df_all['Sconfitto'] == giocatore) & df_all['BP_Concessi_S'].notna() & df_all['Game_Servizio_S'].notna() & (df_all['Game_Servizio_S'] > 0)].tail(35).copy()

    aff_num, aff_den, aff_wgt = [], [], []
    for idx_pos, (_, r) in enumerate(sub_w.iterrows()):
        wf = (0.5 + 0.5 * ((idx_pos + 1) / max(1, len(sub_w)))) * (1.0 if r.get('Superficie') == superficie else peso_sup)
        aff_num.append(max(0.0, float(r['BP_Concessi_V'])))
        aff_den.append(float(r['Game_Servizio_V']))
        aff_wgt.append(wf)
    for idx_pos, (_, r) in enumerate(sub_l.iterrows()):
        wf = (0.5 + 0.5 * ((idx_pos + 1) / max(1, len(sub_l)))) * (1.0 if r.get('Superficie') == superficie else peso_sup)
        aff_num.append(max(0.0, float(r['BP_Concessi_S'])))
        aff_den.append(float(r['Game_Servizio_S']))
        aff_wgt.append(wf)

    rate_aff = fallback_bp_per_gm
    if len(aff_num) >= 4 and sum(aff_den) > 0:
        r_a = float(np.sum(np.array(aff_wgt) * np.array(aff_num)) / np.sum(np.array(aff_wgt) * np.array(aff_den)))
        sh = min(1.0, len(aff_num) / 15.0)
        rate_aff = max(0.05, min(0.85, sh * r_a + (1.0 - sh) * fallback_bp_per_gm))

    sub_rw = df_all[(df_all['Vincitore'] == giocatore) & df_all['BP_Concessi_S'].notna() & df_all['Game_Servizio_S'].notna() & (df_all['Game_Servizio_S'] > 0)].tail(35).copy()
    sub_rl = df_all[(df_all['Sconfitto'] == giocatore) & df_all['BP_Concessi_V'].notna() & df_all['Game_Servizio_V'].notna() & (df_all['Game_Servizio_V'] > 0)].tail(35).copy()

    proc_num, proc_den, proc_wgt = [], [], []
    for idx_pos, (_, r) in enumerate(sub_rw.iterrows()):
        wf = (0.5 + 0.5 * ((idx_pos + 1) / max(1, len(sub_rw)))) * (1.0 if r.get('Superficie') == superficie else peso_sup)
        proc_num.append(max(0.0, float(r['BP_Concessi_S'])))
        proc_den.append(float(r['Game_Servizio_S']))
        proc_wgt.append(wf)
    for idx_pos, (_, r) in enumerate(sub_rl.iterrows()):
        wf = (0.5 + 0.5 * ((idx_pos + 1) / max(1, len(sub_rl)))) * (1.0 if r.get('Superficie') == superficie else peso_sup)
        proc_num.append(max(0.0, float(r['BP_Concessi_V'])))
        proc_den.append(float(r['Game_Servizio_V']))
        proc_wgt.append(wf)

    rate_proc = fallback_bp_per_gm
    if len(proc_num) >= 4 and sum(proc_den) > 0:
        r_p = float(np.sum(np.array(proc_wgt) * np.array(proc_num)) / np.sum(np.array(proc_wgt) * np.array(proc_den)))
        sh = min(1.0, len(proc_num) / 15.0)
        rate_proc = max(0.05, min(0.85, sh * r_p + (1.0 - sh) * fallback_bp_per_gm))

    return rate_aff, rate_proc

def _stima_1set_games_e_combo(df_all, g1, g2, superficie, p1_pct, p2_pct, p1_1set_win, p2_1set_win, game_attesi_match, al_meglio_di=3, is_next_gen=False, peso_sup=0.7):
    sub_w = df_all[(df_all['Vincitore'] == g1) & (df_all['Superficie'] == superficie) & df_all['Set1_V'].notna() & df_all['Set1_S'].notna()].tail(25)
    sub_l = df_all[(df_all['Sconfitto'] == g1) & (df_all['Superficie'] == superficie) & df_all['Set1_V'].notna() & df_all['Set1_S'].notna()].tail(25)
    s1_games = []
    for _, r in sub_w.iterrows():
        s1_games.append(float(r['Set1_V']) + float(r['Set1_S']))
    for _, r in sub_l.iterrows():
        s1_games.append(float(r['Set1_V']) + float(r['Set1_S']))

    base_s1 = 6.8 if is_next_gen else {'Grass': 9.8, 'Hard': 9.5, 'Clay': 9.2}.get(superficie, 9.5)
    if len(s1_games) >= 6:
        s1_att = 0.65 * float(np.mean(s1_games)) + 0.35 * base_s1
    else:
        s1_att = base_s1

    eq_1s = 1.0 - abs((p1_1set_win - p2_1set_win) / 100.0) * 0.7
    s1_att = max(5.2 if is_next_gen else 7.8, s1_att * (0.95 + 0.10 * eq_1s))
    soglia_s1 = max(5.5 if is_next_gen else 8.5, np.floor(s1_att) + 0.5)
    p_over_s1 = _prob_over_discreto(s1_att, soglia_s1, dispersione=1.25)
    p_under_s1 = 100.0 - p_over_s1

    soglia_gm_tot = max(14.5 if is_next_gen else 19.5, np.floor(game_attesi_match) + 0.5)
    p_ov_gm = _prob_over_discreto(game_attesi_match, soglia_gm_tot, dispersione=1.6) / 100.0
    p_un_gm = 1.0 - p_ov_gm

    pw1 = max(0.05, min(0.95, float(p1_pct) / 100.0))
    pw2 = max(0.05, min(0.95, float(p2_pct) / 100.0))

    fav_gap = abs(pw1 - pw2)
    corr_un_g1 = min(0.12, fav_gap * 0.16)
    corr_un_g2 = min(0.12, fav_gap * 0.16)

    p_g1_un = max(5.0, min(90.0, pw1 * min(0.95, p_un_gm + corr_un_g1) * 100.0))
    p_g1_ov = max(5.0, min(90.0, pw1 * max(0.05, p_ov_gm - corr_un_g1 * 0.7) * 100.0))
    p_g2_un = max(5.0, min(90.0, pw2 * min(0.95, p_un_gm + corr_un_g2) * 100.0))
    p_g2_ov = max(5.0, min(90.0, pw2 * max(0.05, p_ov_gm - corr_un_g2 * 0.7) * 100.0))

    combo_cand = [
        ("Combo Esito + Game", f"{g1} + Under {soglia_gm_tot:.1f} Game", p_g1_un),
        ("Combo Esito + Game", f"{g1} + Over {soglia_gm_tot:.1f} Game", p_g1_ov),
        ("Combo Esito + Game", f"{g2} + Under {soglia_gm_tot:.1f} Game", p_g2_un),
        ("Combo Esito + Game", f"{g2} + Over {soglia_gm_tot:.1f} Game", p_g2_ov),
        ("1° Set Game", f"Over {soglia_s1:.1f} Game 1° Set (attesi {s1_att:.1f})", p_over_s1),
        ("1° Set Game", f"Under {soglia_s1:.1f} Game 1° Set (attesi {s1_att:.1f})", p_under_s1),
    ]

    return {
        's1_game_att': float(s1_att),
        'soglia_s1_game': float(soglia_s1),
        'p_over_s1_game': float(p_over_s1),
        'p_under_s1_game': float(p_under_s1),
        'soglia_combo_game': float(soglia_gm_tot),
        'p_g1_un_combo': float(p_g1_un),
        'p_g1_ov_combo': float(p_g1_ov),
        'p_g2_un_combo': float(p_g2_un),
        'p_g2_ov_combo': float(p_g2_ov),
        'candidati': combo_cand
    }

def _stima_break_giocatore(df_all, giocatore, superficie, fallback_subiti_per_game, fallback_fatti_per_game, peso_sup=0.7):
    needed = {'BP_Concessi_V', 'BP_Salvati_V', 'BP_Concessi_S', 'BP_Salvati_S', 'Game_Servizio_V', 'Game_Servizio_S'}
    if not needed.issubset(set(df_all.columns)):
        return fallback_subiti_per_game, fallback_fatti_per_game

    sub_w = df_all[(df_all['Vincitore'] == giocatore) & df_all['BP_Concessi_V'].notna() & df_all['BP_Salvati_V'].notna() & df_all['Game_Servizio_V'].notna() & (df_all['Game_Servizio_V'] > 0)].tail(35).copy()
    sub_l = df_all[(df_all['Sconfitto'] == giocatore) & df_all['BP_Concessi_S'].notna() & df_all['BP_Salvati_S'].notna() & df_all['Game_Servizio_S'].notna() & (df_all['Game_Servizio_S'] > 0)].tail(35).copy()

    sub_num, sub_den, sub_wgt = [], [], []
    fat_num, fat_den, fat_wgt = [], [], []

    for idx_pos, (_, r) in enumerate(sub_w.iterrows()):
        w_factor = (0.5 + 0.5 * ((idx_pos + 1) / max(1, len(sub_w)))) * (1.0 if r.get('Superficie') == superficie else peso_sup)
        sub_num.append(max(0.0, float(r['BP_Concessi_V']) - float(r['BP_Salvati_V'])))
        sub_den.append(float(r['Game_Servizio_V']))
        sub_wgt.append(w_factor)
        if pd.notna(r.get('BP_Concessi_S')) and pd.notna(r.get('BP_Salvati_S')) and pd.notna(r.get('Game_Servizio_S')) and float(r['Game_Servizio_S']) > 0:
            fat_num.append(max(0.0, float(r['BP_Concessi_S']) - float(r['BP_Salvati_S'])))
            fat_den.append(float(r['Game_Servizio_S']))
            fat_wgt.append(w_factor)

    for idx_pos, (_, r) in enumerate(sub_l.iterrows()):
        w_factor = (0.5 + 0.5 * ((idx_pos + 1) / max(1, len(sub_l)))) * (1.0 if r.get('Superficie') == superficie else peso_sup)
        sub_num.append(max(0.0, float(r['BP_Concessi_S']) - float(r['BP_Salvati_S'])))
        sub_den.append(float(r['Game_Servizio_S']))
        sub_wgt.append(w_factor)
        if pd.notna(r.get('BP_Concessi_V')) and pd.notna(r.get('BP_Salvati_V')) and pd.notna(r.get('Game_Servizio_V')) and float(r['Game_Servizio_V']) > 0:
            fat_num.append(max(0.0, float(r['BP_Concessi_V']) - float(r['BP_Salvati_V'])))
            fat_den.append(float(r['Game_Servizio_V']))
            fat_wgt.append(w_factor)

    rate_sub = fallback_subiti_per_game
    if len(sub_num) >= 4 and sum(sub_den) > 0:
        r_s = float(np.sum(np.array(sub_wgt) * np.array(sub_num)) / np.sum(np.array(sub_wgt) * np.array(sub_den)))
        sh = min(1.0, len(sub_num) / 15.0)
        rate_sub = max(0.02, sh * r_s + (1.0 - sh) * fallback_subiti_per_game)

    rate_fat = fallback_fatti_per_game
    if len(fat_num) >= 4 and sum(fat_den) > 0:
        r_f = float(np.sum(np.array(fat_wgt) * np.array(fat_num)) / np.sum(np.array(fat_wgt) * np.array(fat_den)))
        sh = min(1.0, len(fat_num) / 15.0)
        rate_fat = max(0.02, sh * r_f + (1.0 - sh) * fallback_fatti_per_game)

    return rate_sub, rate_fat

def _norm_cdf_std(z):
    return float(0.5 * (1.0 + np.math.erf(float(z) / np.sqrt(2.0)))) if hasattr(np, 'math') else float(0.5 * (1.0 + __import__('math').erf(float(z) / __import__('math').sqrt(2.0))))

def _calcola_handicap_games(g1, g2, gm_g1, gm_g2, p1_pct, p2_pct, game_attesi_match, al_meglio_di=3, is_next_gen=False):
    """Calcola probabilità e quote eque per le principali linee di Handicap Game (es. -2.5 / +2.5)."""
    gv1 = float(gm_g1['game_vinti_att'])
    gv2 = float(gm_g2['game_vinti_att'])
    # Coerenza con i game totali attesi del match
    scale_tot = (float(game_attesi_match) / max(1.0, gv1 + gv2)) if game_attesi_match and game_attesi_match > 0 else 1.0
    gv1_s = gv1 * scale_tot
    gv2_s = gv2 * scale_tot

    # Differenza attesa di game: (game vinti g1) - (game vinti g2)
    # Se g1 ha handicap -H (es. -2.5), copre se (gv1 - gv2) > H
    mu_diff = gv1_s - gv2_s

    if is_next_gen:
        sd_diff = 2.75
        linee_base = [1.5, 2.5, 3.5, 4.5]
    elif al_meglio_di == 5:
        sd_diff = 5.10
        linee_base = [2.5, 3.5, 4.5, 5.5, 6.5, 7.5]
    else:
        sd_diff = 3.85
        linee_base = [1.5, 2.5, 3.5, 4.5, 5.5]

    # Sceglie le 3 linee più centrali rispetto |mu_diff|
    linee_ord = sorted(linee_base, key=lambda x: abs(x - abs(mu_diff)))[:3]
    linee_ord = sorted(linee_ord)

    righe = []
    tips_hcp = []
    cand_hcp = []

    for h in linee_ord:
        # g1 con handicap -h: vince handicap se (g1 - g2) > h  => P(diff > h) = 1 - Phi((h - mu_diff)/sd_diff)
        z_g1_meno = (h - mu_diff) / sd_diff
        p_g1_meno = max(3.0, min(97.0, (1.0 - _norm_cdf_std(z_g1_meno)) * 100.0))

        # g2 con handicap -h: vince handicap se (g2 - g1) > h  => P(diff < -h) = Phi((-h - mu_diff)/sd_diff)
        z_g2_meno = (-h - mu_diff) / sd_diff
        p_g2_meno = max(3.0, min(97.0, _norm_cdf_std(z_g2_meno) * 100.0))

        # Complementari (+h)
        p_g1_piu = 100.0 - p_g2_meno
        p_g2_piu = 100.0 - p_g1_meno

        righe.append({
            "Linea": f"±{h:.1f} Game",
            f"{g1} (-{h:.1f})": f"{p_g1_meno:.1f}% (@{100.0/max(1.0, p_g1_meno):.2f})",
            f"{g1} (+{h:.1f})": f"{p_g1_piu:.1f}% (@{100.0/max(1.0, p_g1_piu):.2f})",
            f"{g2} (-{h:.1f})": f"{p_g2_meno:.1f}% (@{100.0/max(1.0, p_g2_meno):.2f})",
            f"{g2} (+{h:.1f})": f"{p_g2_piu:.1f}% (@{100.0/max(1.0, p_g2_piu):.2f})",
        })

        cand_hcp.append(("Handicap Game", f"{g1} -{h:.1f} Game", p_g1_meno))
        cand_hcp.append(("Handicap Game", f"{g1} +{h:.1f} Game", p_g1_piu))
        cand_hcp.append(("Handicap Game", f"{g2} -{h:.1f} Game", p_g2_meno))
        cand_hcp.append(("Handicap Game", f"{g2} +{h:.1f} Game", p_g2_piu))

    return {
        "diff_game_att": float(mu_diff),
        "righe": righe,
        "candidati": cand_hcp,
        "tips": tips_hcp
    }

def _calcola_risultati_esatti_probabili(g1, g2, p1_pct, p2_pct, prob_3_set_pct, al_meglio_di=3):
    """Calcola una distribuzione normalizzata dei risultati esatti per set (BO3 o BO5)."""
    p1 = max(0.02, min(0.98, float(p1_pct) / 100.0))
    p2 = 1.0 - p1
    p3 = max(0.08, min(0.65, float(prob_3_set_pct) / 100.0))

    if al_meglio_di == 3:
        # In BO3, quota di match decisi al 3° set legata a p3 e all'equilibrio del match
        eq_f = max(0.4, 1.0 - abs(p1 - p2) * 1.1)
        share_3s = max(0.10, min(0.55, p3 * 0.85 * eq_f + 0.06))
        share_2s = 1.0 - share_3s

        # Peso relativo tra 2-0 e 2-1 per ciascun giocatore
        # Più è alto p1, più pesa il 2-0 rispetto al 2-1
        w_20_1 = p1 * (1.0 - share_3s * 0.65)
        w_21_1 = p1 * (share_3s * 0.75 + 0.12)
        w_20_2 = p2 * (1.0 - share_3s * 0.65)
        w_21_2 = p2 * (share_3s * 0.75 + 0.12)

        raw = {
            f"2-0 {g1}": w_20_1,
            f"2-1 {g1}": w_21_1,
            f"2-1 {g2}": w_21_2,
            f"2-0 {g2}": w_20_2,
        }
    else:
        # In BO5, combinazioni 3-0, 3-1, 3-2 per ciascun giocatore
        dec_share = max(0.08, min(0.36, p3 * 0.55))
        mid_share = max(0.18, min(0.44, 0.30 - abs(p1 - p2) * 0.12))

        raw = {
            f"3-0 {g1}": (p1 ** 1.35) * max(0.25, 1.0 - mid_share - dec_share),
            f"3-1 {g1}": p1 * mid_share,
            f"3-2 {g1}": p1 * dec_share,
            f"3-2 {g2}": p2 * dec_share,
            f"3-1 {g2}": p2 * mid_share,
            f"3-0 {g2}": (p2 ** 1.35) * max(0.25, 1.0 - mid_share - dec_share),
        }

    tot = sum(raw.values())
    righe = []
    for esito, val in sorted(raw.items(), key=lambda x: x[1], reverse=True):
        prob_pct = (val / tot) * 100.0 if tot > 0 else 0.0
        quota_eq = (100.0 / prob_pct) if prob_pct >= 1.0 else 99.0
        righe.append({
            "Risultato Esatto": esito,
            "Probabilità": f"{prob_pct:.1f}%",
            "Quota Equa": f"@{quota_eq:.2f}"
        })
    return righe

def _stima_game_giocatore(df_all, giocatore, superficie, p_win_pct, p_1plus_set_pct, game_attesi_match, al_meglio_di=3, peso_sup=0.7, is_next_gen=False, torneo_nome=''):
    """Stima i game totali vinti e i game al servizio attesi per il singolo giocatore nel match."""
    sub_w = df_all[(df_all['Vincitore'] == giocatore) & (df_all['Stato_Match'] == 'Completed')].tail(35).copy()
    sub_l = df_all[(df_all['Sconfitto'] == giocatore) & (df_all['Stato_Match'] == 'Completed')].tail(35).copy()

    won_per_set_w, won_per_set_l = [], []
    srv_per_set_w, srv_per_set_l = [], []

    for _, r in sub_w.iterrows():
        sup_f = 1.0 if r.get('Superficie') == superficie else peso_sup
        g_won, n_s = 0.0, 0
        for s_i in range(1, 6):
            vw = pd.to_numeric(r.get(f'Set{s_i}_V'), errors='coerce')
            vl = pd.to_numeric(r.get(f'Set{s_i}_S'), errors='coerce')
            if pd.notna(vw) and pd.notna(vl):
                g_won += float(vw)
                n_s += 1
        if n_s > 0:
            won_per_set_w.append((g_won / n_s, sup_f))
        gsv = pd.to_numeric(r.get('Game_Servizio_V'), errors='coerce')
        if pd.notna(gsv) and gsv > 0 and n_s > 0:
            srv_per_set_w.append((float(gsv) / n_s, sup_f))

    for _, r in sub_l.iterrows():
        sup_f = 1.0 if r.get('Superficie') == superficie else peso_sup
        g_won, n_s = 0.0, 0
        for s_i in range(1, 6):
            vw = pd.to_numeric(r.get(f'Set{s_i}_V'), errors='coerce')
            vl = pd.to_numeric(r.get(f'Set{s_i}_S'), errors='coerce')
            if pd.notna(vw) and pd.notna(vl):
                g_won += float(vl)
                n_s += 1
        if n_s > 0:
            won_per_set_l.append((g_won / n_s, sup_f))
        gss = pd.to_numeric(r.get('Game_Servizio_S'), errors='coerce')
        if pd.notna(gss) and gss > 0 and n_s > 0:
            srv_per_set_l.append((float(gss) / n_s, sup_f))

    def _wavg(pairs, default_val):
        if not pairs:
            return default_val
        vals = np.array([x[0] for x in pairs], dtype=float)
        wgts = np.array([x[1] for x in pairs], dtype=float)
        return float(np.sum(vals * wgts) / np.sum(wgts))

    # Media game vinti per set in caso di vittoria vs sconfitta
    w_rate_win = _wavg(won_per_set_w, 6.1)
    w_rate_loss = _wavg(won_per_set_l, 4.1)

    pw = max(0.05, min(0.95, float(p_win_pct) / 100.0))
    p1s = max(0.15, min(0.96, float(p_1plus_set_pct) / 100.0))

    if al_meglio_di == 3:
        set_att = 2.0 + max(0.15, min(0.95, (1.0 - abs(pw - 0.5) * 1.4) * 0.85))
    else:
        set_att = 3.0 + max(0.25, min(1.85, (1.0 - abs(pw - 0.5) * 1.3) * 1.45))
    if is_next_gen:
        w_rate_win = min(4.0, w_rate_win * (4.0 / 6.0))
        w_rate_loss = min(3.4, w_rate_loss * (3.4 / 4.2))

    # Stima game vinti dal giocatore: pesata su probabilità vittoria e tenuta di almeno 1 set
    rate_won_eff = pw * w_rate_win + (1.0 - pw) * w_rate_loss
    # Bilancia leggermente con i game totali attesi del match (il giocatore vince circa il 46%-54% dei game in base a pw)
    share_games = max(0.38, min(0.62, 0.44 + 0.16 * pw))
    game_vinti_from_match = game_attesi_match * share_games
    game_vinti_from_sets = rate_won_eff * set_att
    game_vinti_att = max(5.0, 0.55 * game_vinti_from_match + 0.45 * game_vinti_from_sets)

    # Stima game al servizio propri (circa metà dei game del match, leggermente più alti per chi vince più set/game)
    s_rate_w = _wavg(srv_per_set_w, 5.1)
    s_rate_l = _wavg(srv_per_set_l, 4.7)
    srv_rate_eff = pw * s_rate_w + (1.0 - pw) * s_rate_l
    game_srv_att = max(5.0, min(game_attesi_match * 0.56, 0.5 * game_attesi_match + 0.25 * (srv_rate_eff * set_att - game_attesi_match * 0.5)))

    soglia_ov_vinti = max(5.5, np.floor(game_vinti_att) + 0.5)
    soglia_un_vinti = max(5.5, np.floor(game_vinti_att) + 0.5)
    p_ov_vinti = _prob_over_discreto(game_vinti_att, soglia_ov_vinti, dispersione=1.45)
    p_un_vinti = 100.0 - p_ov_vinti

    soglia_ov_srv = max(5.5, np.floor(game_srv_att) + 0.5)
    soglia_un_srv = max(5.5, np.floor(game_srv_att) + 0.5)
    p_ov_srv = _prob_over_discreto(game_srv_att, soglia_ov_srv, dispersione=1.35)
    p_un_srv = 100.0 - p_ov_srv

    # Linee realistiche in base al torneo (Next Gen BO5 ai 4 game vs Slam/ATP BO5 ai 6 game vs BO3 ai 6 game)
    t_low = str(torneo_nome or '').lower()
    if is_next_gen:
        # Set ai 4 game, al meglio di 5 set: i game vinti tipici di un vincitore sono ~12-16 (linea centrale ~12.5 / 13.5)
        soglia_ov_vinti = max(11.5, min(16.5, np.floor(game_vinti_att - 0.35) + 0.5))
        soglia_un_vinti = max(12.5, min(17.5, np.floor(game_vinti_att + 0.35) + 0.5))
    elif al_meglio_di == 5:
        # Slam / Davis / BO5 tradizionale: game vinti spesso tra 16.5 e 23.5
        soglia_ov_vinti = max(14.5, min(23.5, np.floor(game_vinti_att - 0.45) + 0.5))
        soglia_un_vinti = max(15.5, min(24.5, np.floor(game_vinti_att + 0.45) + 0.5))
    else:
        # Circuito standard BO3 (Masters 1000 / 500 / 250 / Finals)
        soglia_ov_vinti = max(10.5, min(15.5, np.floor(game_vinti_att - 0.35) + 0.5))
        soglia_un_vinti = max(11.5, min(16.5, np.floor(game_vinti_att + 0.35) + 0.5))

    p_ov_vinti = _prob_over_discreto(game_vinti_att, soglia_ov_vinti, dispersione=1.45)
    p_un_vinti = _prob_under_discreto(game_vinti_att, soglia_un_vinti, dispersione=1.45)

    return {
        'game_vinti_att': float(game_vinti_att),
        'soglia_vinti': float(soglia_ov_vinti),
        'soglia_ov_vinti': float(soglia_ov_vinti),
        'soglia_un_vinti': float(soglia_un_vinti),
        'p_over_vinti': float(p_ov_vinti),
        'p_under_vinti': float(p_un_vinti),
        'game_srv_att': float(game_srv_att),
        'soglia_srv': float(soglia_un_srv),
        'p_over_srv': float(p_ov_srv),
        'p_under_srv': float(p_un_srv),
    }

def calcola_attese_ace_df_break(df_all, g1, g2, superficie, game_attesi_match, is_next_gen=False):
    base_ace_g = {'Hard': 0.56, 'Clay': 0.34, 'Grass': 0.64}.get(superficie, 0.50)
    base_df_g = {'Hard': 0.20, 'Clay': 0.19, 'Grass': 0.22}.get(superficie, 0.20)
    base_brk_g = {'Hard': 0.19, 'Clay': 0.24, 'Grass': 0.16}.get(superficie, 0.20)

    hold1, _, _ = _calcola_hold_e_break_pct(df_all, g1, superficie)
    hold2, _, _ = _calcola_hold_e_break_pct(df_all, g2, superficie)

    tot_hold = max(0.5, hold1 + hold2)
    quota_gm1 = 0.42 + 0.12 * (hold1 / tot_hold)
    quota_gm2 = 0.42 + 0.12 * (hold2 / tot_hold)
    gm1_att = max(6.0, game_attesi_match * quota_gm1)
    gm2_att = max(6.0, game_attesi_match * quota_gm2)

    ace_r1, _ = _stima_stat_servizio_giocatore(df_all, g1, superficie, 'Ace_V', 'Ace_S', base_ace_g)
    ace_r2, _ = _stima_stat_servizio_giocatore(df_all, g2, superficie, 'Ace_V', 'Ace_S', base_ace_g)

    df_r1, _ = _stima_stat_servizio_giocatore(df_all, g1, superficie, 'DF_V', 'DF_S', base_df_g)
    df_r2, _ = _stima_stat_servizio_giocatore(df_all, g2, superficie, 'DF_V', 'DF_S', base_df_g)

    sub1_r, fat1_r = _stima_break_giocatore(df_all, g1, superficie, base_brk_g, base_brk_g)
    sub2_r, fat2_r = _stima_break_giocatore(df_all, g2, superficie, base_brk_g, base_brk_g)

    ace1_att = max(0.5, ace_r1 * gm1_att)
    ace2_att = max(0.5, ace_r2 * gm2_att)
    ace_tot_att = ace1_att + ace2_att

    df1_att = max(0.2, df_r1 * gm1_att)
    df2_att = max(0.2, df_r2 * gm2_att)
    df_tot_att = df1_att + df2_att

    noad_brk_mult = 1.06 if is_next_gen else 1.0
    brk1_sub_att = max(0.2, np.sqrt(sub1_r * fat2_r) * gm1_att * noad_brk_mult)
    brk2_sub_att = max(0.2, np.sqrt(sub2_r * fat1_r) * gm2_att * noad_brk_mult)
    brk_tot_att = brk1_sub_att + brk2_sub_att

    def _soglia_centrale(val_att):
        return max(1.5, np.floor(val_att) + 0.5)

    soglia_ace_tot = _soglia_centrale(ace_tot_att)
    p_over_ace_tot = _prob_over_discreto(ace_tot_att, soglia_ace_tot, dispersione=2.2)
    p_under_ace_tot = 100.0 - p_over_ace_tot
    soglia_ace_under = soglia_ace_tot

    soglia_df_tot = _soglia_centrale(df_tot_att)
    p_over_df_tot = _prob_over_discreto(df_tot_att, soglia_df_tot, dispersione=1.5)
    p_under_df_tot = 100.0 - p_over_df_tot
    soglia_df_under = soglia_df_tot

    soglia_brk_tot = _soglia_centrale(brk_tot_att)
    p_over_brk_tot = _prob_over_discreto(brk_tot_att, soglia_brk_tot, dispersione=1.15)
    p_under_brk_tot = 100.0 - p_over_brk_tot
    soglia_brk_under = soglia_brk_tot

    soglia_brk_g1 = _soglia_centrale(brk2_sub_att)
    p_over_brk_g1 = _prob_over_discreto(brk2_sub_att, soglia_brk_g1, dispersione=1.15)

    soglia_brk_g2 = _soglia_centrale(brk1_sub_att)
    p_over_brk_g2 = _prob_over_discreto(brk1_sub_att, soglia_brk_g2, dispersione=1.15)

    base_bp_g = {'Hard': 0.34, 'Clay': 0.42, 'Grass': 0.28}.get(superficie, 0.34)
    bp_aff1, bp_proc1 = _stima_palle_break_giocatore(df_all, g1, superficie, base_bp_g)
    bp_aff2, bp_proc2 = _stima_palle_break_giocatore(df_all, g2, superficie, base_bp_g)

    bp1_aff_att = max(0.5, np.sqrt(bp_aff1 * bp_proc2) * gm1_att * noad_brk_mult)
    bp2_aff_att = max(0.5, np.sqrt(bp_aff2 * bp_proc1) * gm2_att * noad_brk_mult)
    bp_tot_att = bp1_aff_att + bp2_aff_att

    soglia_bp_tot = _soglia_centrale(bp_tot_att)
    p_over_bp_tot = _prob_over_discreto(bp_tot_att, soglia_bp_tot, dispersione=1.45)
    p_under_bp_tot = 100.0 - p_over_bp_tot

    return {
        'bp1_aff_att': bp1_aff_att, 'bp2_aff_att': bp2_aff_att, 'bp_tot_att': bp_tot_att,
        'soglia_bp_tot': soglia_bp_tot, 'p_over_bp_tot': p_over_bp_tot, 'p_under_bp_tot': p_under_bp_tot,
        'ace1_att': ace1_att, 'ace2_att': ace2_att, 'ace_tot_att': ace_tot_att,
        'soglia_ace_tot': soglia_ace_tot, 'p_over_ace_tot': p_over_ace_tot,
        'soglia_ace_under': soglia_ace_under, 'p_under_ace_tot': p_under_ace_tot,
        'df1_att': df1_att, 'df2_att': df2_att, 'df_tot_att': df_tot_att,
        'soglia_df_tot': soglia_df_tot, 'p_over_df_tot': p_over_df_tot,
        'soglia_df_under': soglia_df_under, 'p_under_df_tot': p_under_df_tot,
        'brk1_sub_att': brk1_sub_att, 'brk2_sub_att': brk2_sub_att, 'brk_tot_att': brk_tot_att,
        'soglia_brk_tot': soglia_brk_tot, 'p_over_brk_tot': p_over_brk_tot,
        'soglia_brk_under': soglia_brk_under, 'p_under_brk_tot': p_under_brk_tot,
        'soglia_brk_g1': soglia_brk_g1, 'p_over_brk_g1': p_over_brk_g1,
        'soglia_brk_g2': soglia_brk_g2, 'p_over_brk_g2': p_over_brk_g2,
    }

def _is_next_gen_torneo(torneo_nome=''):
    t = str(torneo_nome or '').lower()
    return ('next gen' in t)

def _deduci_contesto_torneo(nome_torneo, superficie_default='Hard'):
    t = str(nome_torneo or '').lower()

    sup = superficie_default
    if any(k in t for k in ['roland garros', 'french open', 'monte carlo', 'monte-carlo', 'madrid', 'rome', 'internazionali', 'hamburg', 'geneva', 'lyon', 'munich', 'kitzbuhel', 'umag', 'bastad', 'gstaad', 'buenos aires', 'rio', 'santiago', 'cordoba', 'estoril', 'marrakech', 'barcelona', 'bucharest']):
        sup = 'Clay'
    elif any(k in t for k in ['wimbledon', 'halle', 'queen', 'queens', 'mallorca', 'eastbourne', 'stuttgart', "'s-hertogenbosch", 'hertogenbosch', 'newport']):
        sup = 'Grass'
    elif any(k in t for k in ['australian open', 'us open', 'indian wells', 'miami', 'cincinnati', 'toronto', 'montreal', 'shanghai', 'paris masters', 'rolex paris', 'beijing', 'tokyo', 'vienna', 'basel', 'dubai', 'doha', 'brisbane', 'adelaide', 'auckland', 'hong kong', 'united cup', 'atp finals', 'nitto atp finals', 'acapulco', 'los cabos', 'dallas', 'delray', 'winston-salem', 'metz', 'montpellier', 'marseille', 'rotterdam', 'antwerp', 'stockholm', 'almaty', 'chengdu', 'hangzhou', 'zhuhai']):
        sup = 'Hard'

    is_ng_t = ('next gen' in t)
    is_slam_t = any(k in t for k in ['australian open', 'roland garros', 'french open', 'wimbledon', 'us open'])
    bo = 5 if (is_slam_t or is_ng_t) else 3

    if is_ng_t:
        cat = 'Next Gen ATP Finals'
        peso_cat = 1.00
        k_mult = 0.95
    elif is_slam_t or bo == 5:
        cat = 'Grand Slam'
        peso_cat = 1.12
        k_mult = 1.15
    elif any(k in t for k in ['atp finals', 'nitto atp finals']):
        cat = 'ATP Finals'
        peso_cat = 1.10
        k_mult = 1.12
    elif any(k in t for k in ['masters 1000', 'indian wells', 'miami', 'monte carlo', 'monte-carlo', 'madrid', 'rome', 'internazionali', 'toronto', 'montreal', 'cincinnati', 'shanghai', 'paris']):
        cat = 'Masters 1000'
        peso_cat = 1.06
        k_mult = 1.08
    elif 'united cup' in t:
        cat = 'United Cup'
        peso_cat = 1.00
        k_mult = 0.95
    elif any(k in t for k in ['500', 'beijing', 'tokyo', 'vienna', 'basel', 'dubai', 'acapulco', 'halle', 'queen', 'queens', 'barcelona', 'hamburg', 'rio', 'dallas', 'munich']):
        cat = 'ATP 500'
        peso_cat = 1.03
        k_mult = 1.04
    else:
        cat = 'ATP 250 / Tour'
        peso_cat = 1.00
        k_mult = 1.00

    return sup, bo, cat, peso_cat, k_mult

def _normalizza_nome_espn_atp(nome_completo, nomi_db=None):
    """Converte 'Carlos Alcaraz' o 'Josef Schwaerzler' in formato compatibile con il database."""
    s = re.sub(r'\s+', ' ', str(nome_completo).strip())
    if not s:
        return s
    parts = s.split()
    if len(parts) >= 2:
        iniziale = parts[0][0].upper() + "."
        cognome = " ".join(parts[1:])
        cand_1 = normalizza_nome_giocatore(f"{cognome} {iniziale}", nomi_db)
        if nomi_db and cand_1 in nomi_db:
            return cand_1
        if len(parts) >= 3:
            iniziali_2 = "".join([p[0].upper() + "." for p in parts[:2]])
            cognome_2 = " ".join(parts[2:])
            cand_2 = normalizza_nome_giocatore(f"{cognome_2} {iniziali_2}", nomi_db)
            if nomi_db and cand_2 in nomi_db:
                return cand_2
        return cand_1
    return normalizza_nome_giocatore(s, nomi_db)

def _estrai_punteggio_espn(comp, bo_default=3):
    """Estrae punteggio set per set, vincitore/sconfitto e stato effettivo da una competizione ESPN."""
    competitors = comp.get('competitors', [])
    if len(competitors) < 2:
        return None
    c1, c2 = competitors[0], competitors[1]
    ls1 = c1.get('linescores', []) or []
    ls2 = c2.get('linescores', []) or []
    n_sets = max(len(ls1), len(ls2))

    sets_v, sets_s = [], []
    set_pairs = []
    w1_sets, w2_sets = 0, 0
    for idx in range(n_sets):
        v1 = ls1[idx].get('value') if idx < len(ls1) else None
        v2 = ls2[idx].get('value') if idx < len(ls2) else None
        if v1 is not None and v2 is not None:
            try:
                g1_i = int(float(v1))
                g2_i = int(float(v2))
                set_pairs.append((g1_i, g2_i))
                if g1_i > g2_i:
                    w1_sets += 1
                elif g2_i > g1_i:
                    w2_sets += 1
            except Exception:
                pass

    status_obj = comp.get('status', {}) or {}
    status_type = status_obj.get('type', {}) or {}
    status_state = str(status_type.get('state', '')).lower()
    status_detail = str(status_type.get('shortDetail') or status_type.get('detail') or '').strip()
    completed_flag = bool(status_type.get('completed', False))

    # Rileva conclusione anche se ESPN ritarda il passaggio da 'in' a 'post'
    sets_to_win = 3 if int(bo_default) == 5 else 2
    if completed_flag or status_state == 'post' or w1_sets >= sets_to_win or w2_sets >= sets_to_win:
        stato_eff = 'post'
    elif status_state == 'in' or len(set_pairs) > 0:
        stato_eff = 'in'
    else:
        stato_eff = 'pre'

    w1_flag = bool(c1.get('winner', False))
    w2_flag = bool(c2.get('winner', False))
    if stato_eff == 'post':
        if not w1_flag and not w2_flag:
            if w1_sets > w2_sets:
                w1_flag = True
            elif w2_sets > w1_sets:
                w2_flag = True

    score_str = " ".join([f"{a}-{b}" for a, b in set_pairs]) if set_pairs else "-"
    return {
        'stato_eff': stato_eff,
        'status_detail': status_detail,
        'score_str': score_str,
        'set_pairs': set_pairs,
        'w1_flag': w1_flag,
        'w2_flag': w2_flag,
    }

@st.cache_data(ttl=120)
def scarica_prossimi_match_atp(nomi_db_tuple=None):
    """Scarica match ATP in programma, live e conclusi di oggi/ieri dal tabellone ESPN."""
    nomi_db = set(nomi_db_tuple) if nomi_db_tuple else None
    partite = []
    seen_keys = set()
    now_utc = datetime.now(timezone.utc)
    # Interroga oggi e ieri per catturare anche match appena conclusi a cavallo di mezzanotte/fuso
    date_queries = [
        "",
        f"?dates={(now_utc - timedelta(days=1)).strftime('%Y%m%d')}",
        f"?dates={now_utc.strftime('%Y%m%d')}",
    ]
    for q_str in date_queries:
        try:
            req = urllib.request.Request(
                f"https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard{q_str}",
                headers={'User-Agent': 'Mozilla/5.0'}
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            for ev in data.get('events', []):
                torneo = ev.get('name', 'ATP Tour')
                sup_m, bo_m, cat_m, _, _ = _deduci_contesto_torneo(torneo, 'Hard')
                for grp in ev.get('groupings', []):
                    for comp in grp.get('competitions', []):
                        competitors = comp.get('competitors', [])
                        if len(competitors) < 2:
                            continue
                        p1_raw = competitors[0].get('athlete', {}).get('displayName', '')
                        p2_raw = competitors[1].get('athlete', {}).get('displayName', '')
                        if not p1_raw or not p2_raw:
                            continue
                        dt_str = comp.get('date', '')
                        try:
                            dt_utc = datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
                            dt_it = dt_utc + timedelta(hours=1)
                            data_fmt = dt_it.strftime('%d/%m/%Y')
                            ora_fmt = dt_it.strftime('%H:%M')
                        except Exception:
                            dt_it = None
                            data_fmt, ora_fmt = "", ""

                        g1_norm = _normalizza_nome_espn_atp(p1_raw, nomi_db)
                        g2_norm = _normalizza_nome_espn_atp(p2_raw, nomi_db)
                        dedup_k = (data_fmt, torneo, tuple(sorted([g1_norm, g2_norm])))
                        if dedup_k in seen_keys:
                            continue
                        seen_keys.add(dedup_k)

                        parsed_s = _estrai_punteggio_espn(comp, bo_default=bo_m)
                        if not parsed_s:
                            continue
                        st_eff = parsed_s['stato_eff']
                        if st_eff == 'in':
                            stato_lbl = f"🔴 Live ({parsed_s['score_str']})" if parsed_s['score_str'] != '-' else "🔴 Live"
                        elif st_eff == 'post':
                            stato_lbl = f"✅ Concluso ({parsed_s['score_str']})" if parsed_s['score_str'] != '-' else "✅ Concluso"
                        else:
                            stato_lbl = "⏳ In programma"

                        partite.append({
                            'Data': data_fmt,
                            'Ora': ora_fmt,
                            'Data_dt': dt_it,
                            'Torneo': torneo,
                            'Categoria': cat_m,
                            'Superficie': sup_m,
                            'Best_Of': bo_m,
                            'G1_raw': p1_raw,
                            'G2_raw': p2_raw,
                            'G1': g1_norm,
                            'G2': g2_norm,
                            'Stato_Code': st_eff,
                            'Stato': stato_lbl,
                            'Punteggio': parsed_s['score_str'],
                            'Set_Pairs': parsed_s['set_pairs'],
                            'W1_Flag': parsed_s['w1_flag'],
                            'W2_Flag': parsed_s['w2_flag'],
                        })
        except Exception:
            pass

    ordine_stato = {'in': 0, 'pre': 1, 'post': 2}
    partite.sort(key=lambda x: (ordine_stato.get(x.get('Stato_Code', 'pre'), 1), x.get('Data', ''), x.get('Ora', '')))
    return partite

def integra_match_live_conclusi(df_base, matches_espn):
    """Integra in memoria i match conclusi dal feed live non ancora presenti in atp_storico.csv."""
    if not matches_espn:
        return df_base, 0
    chiavi_esistenti = set(
        zip(
            df_base['Data'].astype(str).str.strip(),
            df_base['Vincitore'].astype(str).str.strip(),
            df_base['Sconfitto'].astype(str).str.strip()
        )
    )
    nuove_righe = []
    max_id = pd.to_numeric(df_base['ID_Torneo'], errors='coerce').max() if 'ID_Torneo' in df_base.columns else 9999
    if pd.isna(max_id):
        max_id = 9999

    for m in matches_espn:
        if m.get('Stato_Code') != 'post':
            continue
        if not (m.get('W1_Flag') or m.get('W2_Flag')):
            continue
        g1, g2 = m['G1'], m['G2']
        data_s = m.get('Data', '') or datetime.now().strftime('%d/%m/%Y')
        if (data_s, g1, g2) in chiavi_esistenti or (data_s, g2, g1) in chiavi_esistenti:
            continue

        w_is_1 = bool(m.get('W1_Flag'))
        vinc = g1 if w_is_1 else g2
        sconf = g2 if w_is_1 else g1
        set_pairs = m.get('Set_Pairs', [])

        try:
            dt_val = pd.to_datetime(data_s, dayfirst=True, errors='coerce')
            if pd.isna(dt_val):
                dt_val = pd.Timestamp.now().normalize()
        except Exception:
            dt_val = pd.Timestamp.now().normalize()

        riga = {col: np.nan for col in df_base.columns}
        riga['Stagione'] = int(dt_val.year)
        riga['ID_Torneo'] = int(max_id) + 1
        riga['Data'] = data_s
        riga['Data_dt'] = dt_val
        riga['Torneo'] = m.get('Torneo', 'ATP Tour')
        riga['Superficie'] = m.get('Superficie', 'Hard')
        riga['Turno'] = 'Live Feed'
        riga['Al_Meglio_Di'] = int(m.get('Best_Of', 3))
        riga['Vincitore'] = vinc
        riga['Sconfitto'] = sconf
        riga['Stato_Match'] = 'Completed'

        for s_idx, (ga, gb) in enumerate(set_pairs[:5], start=1):
            gv = ga if w_is_1 else gb
            gs = gb if w_is_1 else ga
            if f'Set{s_idx}_V' in riga:
                riga[f'Set{s_idx}_V'] = gv
            if f'Set{s_idx}_S' in riga:
                riga[f'Set{s_idx}_S'] = gs

        nuove_righe.append(riga)
        chiavi_esistenti.add((data_s, vinc, sconf))

    if not nuove_righe:
        return df_base, 0

    df_extra = pd.DataFrame(nuove_righe)
    df_comb = pd.concat([df_base, df_extra], ignore_index=True)
    df_comb = df_comb.sort_values(['Data_dt', 'ID_Torneo']).reset_index(drop=True)
    return df_comb, len(nuove_righe)

# Caricamento dati
if not os.path.exists(DATA_FILE):
    st.error(f"File `{DATA_FILE}` non trovato nel repository. Carica `atp_storico.csv` su GitHub accanto ad `app.py`.")
    st.stop()

df_all_base = carica_dati()
tutti_giocatori_base = sorted(set(df_all_base['Vincitore']).union(set(df_all_base['Sconfitto'])))
prossimi_atp_tutti = scarica_prossimi_match_atp(tuple(tutti_giocatori_base))
df_all, n_live_aggiunti = integra_match_live_conclusi(df_all_base, prossimi_atp_tutti)

data_max = df_all['Data_dt'].max()
anni_min = int(df_all['Stagione'].min()) if 'Stagione' in df_all.columns and df_all['Stagione'].notna().any() else int(data_max.year)
anni_max = int(df_all['Stagione'].max()) if 'Stagione' in df_all.columns and df_all['Stagione'].notna().any() else int(data_max.year)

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
            'Set1_V', 'Set1_S', 'Set2_V', 'Set2_S', 'Set3_V', 'Set3_S', 'Set4_V', 'Set4_S', 'Set5_V', 'Set5_S',
            'Ace_V', 'Ace_S', 'DF_V', 'DF_S', 'BP_Salvati_V', 'BP_Salvati_S', 'BP_Concessi_V', 'BP_Concessi_S',
            'Game_Servizio_V', 'Game_Servizio_S']
cols_elo = [c for c in cols_elo if c in df_all.columns]
elo_gen, elo_sup, stats_giocatore, df_pred_storico = calcola_rating_elo(
    df_all[cols_elo].to_json(),
    k_base=float(k_elo),
    includi_ritiri=includi_ritiri
)

# Intestazione principale
st.title("🎾 Analizzatore Match & Tip ATP Tennis")
live_sync_txt = f" (+{n_live_aggiunti} match live conclusi integrati nel motore)" if n_live_aggiunti > 0 else ""
st.caption(f"Database storico: {len(df_all)} partite ({anni_min}–{anni_max}) | Ultimo match registrato: {data_max.strftime('%d/%m/%Y')}{live_sync_txt}")

tab_prossime, tab_confronto, tab_ranking, tab_verifica, tab_schedina = st.tabs([
    "📅 Prossime Partite ATP (Automatico)",
    "🔍 Confronto Dettagliato 2 Giocatori",
    "🏆 Classifica Elo & Superfici",
    "📈 Verifica Tip Passati",
    "🎟️ Schedina Giornaliera"
])

df_rec = df_all[df_all['Stagione'].isin([2025, 2026])]
giocatori_attivi = sorted(set(df_rec['Vincitore']).union(set(df_rec['Sconfitto'])))
tutti_giocatori = sorted(set(df_all['Vincitore']).union(set(df_all['Sconfitto'])))
lista_giocatori = giocatori_attivi + [g for g in tutti_giocatori if g not in giocatori_attivi]
nomi_db_tuple = tuple(tutti_giocatori)

# Per i selettori rapidi delle partite da giocare/live tiene solo i match non ancora conclusi
prossimi_atp = [m for m in prossimi_atp_tutti if m.get('Stato_Code') in ('pre', 'in')]
conclusi_oggi_atp = [m for m in prossimi_atp_tutti if m.get('Stato_Code') == 'post']

with tab_prossime:
    col_hdr_p, col_btn_p = st.columns([4, 1])
    with col_hdr_p:
        st.subheader("🗓️ Match ATP in Programma / Live")
    with col_btn_p:
        if st.button("🔄 Aggiorna Live", key="btn_refresh_tab_prossime", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    if prossimi_atp:
        righe_p = []
        for m in prossimi_atp:
            sup_item = m.get('Superficie', 'Hard')
            bo_item = int(m.get('Best_Of', 3))
            cat_item = m.get('Categoria', 'ATP Tour')
            _, _, _, peso_item, _ = _deduci_contesto_torneo(m.get('Torneo', ''), sup_item)
            is_ng_item = _is_next_gen_torneo(m.get('Torneo', ''))
            res_p = analizza_sfida_atp(
                df_all, elo_gen, elo_sup, m['G1'], m['G2'],
                superficie=sup_item, al_meglio_di=(5 if is_ng_item else bo_item),
                soglia_tip=float(soglia_tip_ver),
                torneo_nome=m.get('Torneo', ''), peso_torneo=peso_item,
                stats_giocatore=stats_giocatore, formato_4_game=is_ng_item
            )
            righe_p.append({
                "Stato": m['Stato'],
                "Data": m['Data'],
                "Ora": m['Ora'],
                "Torneo": f"{m['Torneo']} [{cat_item} · BO{bo_item}]",
                "Sup.": sup_item,
                "Giocatore 1": f"{m['G1']} ({m['G1_raw']})",
                "Giocatore 2": f"{m['G2']} ({m['G2_raw']})",
                "Prob 1": f"{res_p['p1']:.1f}%",
                "Prob 2": f"{res_p['p2']:.1f}%",
                "Quota Equa": f"{res_p['quota_equa_1']:.2f} - {res_p['quota_equa_2']:.2f}",
                "Singola Top": f"{res_p['miglior_singola'][1]} ({res_p['miglior_singola'][2]:.0f}% | @{100.0/max(1.0, res_p['miglior_singola'][2]):.2f})" if res_p.get('miglior_singola') else "-",
                "Tip": " | ".join(res_p['tips'])
            })
        st.dataframe(pd.DataFrame(righe_p), hide_index=True, use_container_width=True)
    else:
        st.info("Nessun match ATP attualmente in corso o ancora da iniziare sul tabellone live. Usa la seconda scheda per simulare qualsiasi sfida ATP su Hard, Clay o Grass!")

    if conclusi_oggi_atp:
        st.divider()
        st.subheader("✅ Match Conclusi di Oggi / Ultime 24h (Già integrati in Elo e Forma)")
        righe_c = []
        for m in conclusi_oggi_atp:
            vinc_lbl = m['G1'] if m.get('W1_Flag') else (m['G2'] if m.get('W2_Flag') else "-")
            righe_c.append({
                "Stato": m['Stato'],
                "Data": m['Data'],
                "Ora": m['Ora'],
                "Torneo": m['Torneo'],
                "Giocatore 1": f"{m['G1']} ({m['G1_raw']})",
                "Giocatore 2": f"{m['G2']} ({m['G2_raw']})",
                "Vincitore": vinc_lbl,
                "Punteggio": m.get('Punteggio', '-')
            })
        st.dataframe(pd.DataFrame(righe_c), hide_index=True, use_container_width=True)

with tab_confronto:
    giocatori_live = [normalizza_nome_giocatore(m['G1'], set(tutti_giocatori)) for m in prossimi_atp] + [normalizza_nome_giocatore(m['G2'], set(tutti_giocatori)) for m in prossimi_atp]
    lista_giocatori_completa = list(dict.fromkeys(lista_giocatori + [g for g in giocatori_live if g]))

    lista_sup = ["Hard", "Clay", "Grass"]
    lista_fmt = ["Best of 3", "Best of 5"]
    lista_cat = ["ATP 250 / Tour", "Next Gen ATP Finals", "United Cup", "ATP 500", "Masters 1000", "ATP Finals", "Grand Slam"]

    def_man_g1 = "Alcaraz C." if "Alcaraz C." in lista_giocatori_completa else lista_giocatori_completa[0]
    def_man_g2 = "Sinner J." if "Sinner J." in lista_giocatori_completa else (lista_giocatori_completa[1] if len(lista_giocatori_completa) > 1 else lista_giocatori_completa[0])

    def _applica_match_selezionato(opzioni_list, match_list):
        scelta = st.session_state.get("_atp_scelta_rapida", "— Selezione manuale —")
        if scelta != "— Selezione manuale —" and scelta in opzioni_list:
            m_obj = match_list[opzioni_list.index(scelta) - 1]
            sup_c, bo_c, cat_c, _, _ = _deduci_contesto_torneo(m_obj.get('Torneo', ''), m_obj.get('Superficie', 'Hard'))
            g1_norm = normalizza_nome_giocatore(m_obj['G1'], set(lista_giocatori_completa))
            g2_norm = normalizza_nome_giocatore(m_obj['G2'], set(lista_giocatori_completa))
            st.session_state["_atp_g1"] = g1_norm if g1_norm in lista_giocatori_completa else def_man_g1
            st.session_state["_atp_g2"] = g2_norm if g2_norm in lista_giocatori_completa else def_man_g2
            st.session_state["_atp_sup"] = sup_c if sup_c in lista_sup else "Hard"
            st.session_state["_atp_fmt"] = "Best of 5" if bo_c == 5 else "Best of 3"
            st.session_state["_atp_cat"] = cat_c if cat_c in lista_cat else "ATP 250 / Tour"
        else:
            st.session_state["_atp_g1"] = def_man_g1
            st.session_state["_atp_g2"] = def_man_g2
            st.session_state["_atp_sup"] = "Hard"
            st.session_state["_atp_fmt"] = "Best of 3"
            st.session_state["_atp_cat"] = "ATP 250 / Tour"

    match_sel = None
    scelta_rapida = "— Selezione manuale —"
    if prossimi_atp:
        opzioni_match = ["— Selezione manuale —"] + [
            f"{m['Stato']} | {m['Data']} {m['Ora']} · {m['G1']} vs {m['G2']} ({m['Torneo']})"
            for m in prossimi_atp
        ]
        if "_atp_scelta_rapida" not in st.session_state or st.session_state["_atp_scelta_rapida"] not in opzioni_match:
            st.session_state["_atp_scelta_rapida"] = opzioni_match[0]

        scelta_rapida = st.selectbox(
            "⚡ Carica rapidamente una partita in programma / live",
            opzioni_match,
            key="_atp_scelta_rapida",
            on_change=_applica_match_selezionato,
            args=(opzioni_match, prossimi_atp)
        )
        if scelta_rapida != "— Selezione manuale —":
            match_sel = prossimi_atp[opzioni_match.index(scelta_rapida) - 1]

    if "_atp_g1" not in st.session_state or st.session_state["_atp_g1"] not in lista_giocatori_completa:
        g1_init = normalizza_nome_giocatore(match_sel['G1'], set(lista_giocatori_completa)) if match_sel else def_man_g1
        st.session_state["_atp_g1"] = g1_init if g1_init in lista_giocatori_completa else def_man_g1
    if "_atp_g2" not in st.session_state or st.session_state["_atp_g2"] not in lista_giocatori_completa:
        g2_init = normalizza_nome_giocatore(match_sel['G2'], set(lista_giocatori_completa)) if match_sel else def_man_g2
        st.session_state["_atp_g2"] = g2_init if g2_init in lista_giocatori_completa else def_man_g2
    if "_atp_sup" not in st.session_state or st.session_state["_atp_sup"] not in lista_sup:
        st.session_state["_atp_sup"] = "Hard"
    if "_atp_fmt" not in st.session_state or st.session_state["_atp_fmt"] not in lista_fmt:
        st.session_state["_atp_fmt"] = "Best of 3"
    if "_atp_cat" not in st.session_state or st.session_state["_atp_cat"] not in lista_cat:
        st.session_state["_atp_cat"] = "ATP 250 / Tour"

    if match_sel and st.session_state.get("_atp_sync_v2") != scelta_rapida:
        st.session_state["_atp_sync_v2"] = scelta_rapida
        _, _, cat_sync, _, _ = _deduci_contesto_torneo(match_sel.get('Torneo', ''), match_sel.get('Superficie', 'Hard'))
        if cat_sync in lista_cat:
            st.session_state["_atp_cat"] = cat_sync

    col_c1, col_c2, col_c3, col_c4, col_c5 = st.columns([1.9, 1.9, 1.1, 1.1, 1.4])
    with col_c1:
        g1_raw_sel = st.selectbox("🎾 Giocatore 1", lista_giocatori_completa, key="_atp_g1")
    with col_c2:
        g2_raw_sel = st.selectbox("🎾 Giocatore 2", lista_giocatori_completa, key="_atp_g2")
    with col_c3:
        superficie = st.selectbox("🏟️ Superficie", lista_sup, key="_atp_sup")
    with col_c4:
        formato = st.selectbox("🏆 Formato", lista_fmt, key="_atp_fmt")
    with col_c5:
        cat_torneo_sel = st.selectbox("🎖️ Categoria Torneo", lista_cat, key="_atp_cat")

    g1 = normalizza_nome_giocatore(g1_raw_sel, set(lista_giocatori_completa))
    g2 = normalizza_nome_giocatore(g2_raw_sel, set(lista_giocatori_completa))

    col_q1, col_q2 = st.columns(2)
    with col_q1:
        q1_in = st.number_input(f"Quota Bookmaker {g1} (opzionale per Value Bet)", min_value=0.0, max_value=50.0, value=0.0, step=0.05)
    with col_q2:
        q2_in = st.number_input(f"Quota Bookmaker {g2} (opzionale per Value Bet)", min_value=0.0, max_value=50.0, value=0.0, step=0.05)

    if g1 == g2:
        st.warning("Seleziona due giocatori diversi per avviare il confronto.")
        st.stop()

    is_ng_sel = (cat_torneo_sel == "Next Gen ATP Finals")
    al_meglio = 5 if (formato == "Best of 5" or is_ng_sel) else 3
    peso_cat_map = {
        "Grand Slam": 1.12,
        "ATP Finals": 1.10,
        "Masters 1000": 1.06,
        "ATP 500": 1.03,
        "United Cup": 1.00,
        "Next Gen ATP Finals": 1.00,
        "ATP 250 / Tour": 1.00
    }
    peso_cat_sel = peso_cat_map.get(cat_torneo_sel, 1.00)
    res = analizza_sfida_atp(
        df_all, elo_gen, elo_sup, g1, g2,
        superficie=superficie, al_meglio_di=al_meglio,
        quota_g1=q1_in, quota_g2=q2_in, soglia_tip=float(soglia_tip_ver),
        torneo_nome=cat_torneo_sel, peso_torneo=peso_cat_sel,
        stats_giocatore=stats_giocatore, formato_4_game=is_ng_sel
    )

    st.divider()
    if res.get('basso_campione'):
        st.warning(
            f"⚠️ Campione storico limitato nel database: **{g1}** ha **{res['n_match_1']}** match registrati e **{g2}** ha **{res['n_match_2']}** match registrati. "
            f"In sfide con pochi match nello storico (es. tornei giovanili/Next Gen o giocatori emergenti), il modello alza automaticamente la soglia dei Tip a **{res['soglia_tip_eff']:.0f}%** e riduce la cautela sulla Singola Top: prendi comunque le percentuali con cautela e confrontale con le quote reali."
        )
    formato_eff_lbl = "Best of 5 · Set ai 4 game (TB sul 3-3) · No-Ad" if is_ng_sel else formato
    st.subheader(f"📊 Probabilità Vittoria ({cat_torneo_sel} · {superficie} — {formato_eff_lbl}): {g1} vs {g2}")
    if is_ng_sel:
        st.caption("⚡ Regole Next Gen ATP Finals attive: match al meglio dei 5 set, primo ai 4 game (vantaggio di 2 o tie-break a 7 punti sul 3-3), No-Ad scoring sul 40-40 e stime game/break adattate.")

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

    st.subheader("💎 Giocate ad Alta Probabilità")
    lista_alte = res.get('giocate_alta_prob') or []
    if lista_alte:
        stato_camp_txt = (
            f"Campione ridotto ({g1}: {res['n_match_1']} match, {g2}: {res['n_match_2']} match — prob. ridimensionata per cautela)"
            if res.get('basso_campione')
            else f"Campione storico solido ({g1}: {res['n_match_1']} match, {g2}: {res['n_match_2']} match)"
        )
        badges_html = "".join([
            f'<span class="singola-leg">🎯 [{merc_i}] {label_i} — <b>{prob_i:.1f}%</b> <span style="color:#94A3B8;">(@{100.0/max(1.0, prob_i):.2f})</span></span>'
            for merc_i, label_i, prob_i in lista_alte
        ])
        st.markdown(
            f'<div class="singola-box">'
            f'<div style="color:#E2E8F0;font-size:0.95rem;margin-bottom:8px;">Selezione dei mercati con probabilità più elevata per il match · <i>{stato_camp_txt}</i></div>'
            f'{badges_html}'
            f'</div>',
            unsafe_allow_html=True
        )
    else:
        st.info(
            f"Nessuna giocata sopra soglia di alta probabilità per questo match (campione storico: {g1} {res['n_match_1']} match, {g2} {res['n_match_2']} match). "
            "Con pochi dati storici il modello evita di proporre giocate ad alta probabilità."
        )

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

    st.subheader(f"📊 Over / Under Game Totali Match ({cat_torneo_sel} · {superficie})")
    gm_att_disp = float(res.get('game_attesi', 22.5))
    sog_ov_disp = float(res.get('soglia_ov_gm_tot', 21.5))
    sog_un_disp = float(res.get('soglia_un_gm_tot', 22.5))
    p_ov_disp = float(res.get('p_ov_gm_tot', 50.0))
    p_un_disp = float(res.get('p_un_gm_tot', 50.0))
    fmt_tag_disp = (
        "BO5 ai 4 game (Next Gen)" if is_ng_sel
        else ("BO5 tradizionale" if al_meglio == 5 else "BO3 tradizionale")
    )
    df_gm_tot_box = pd.DataFrame({
        "Mercato Totali": [
            f"Game Totali Attesi ({cat_torneo_sel})",
            f"Over {sog_ov_disp:.1f} Game Totali",
            f"Under {sog_un_disp:.1f} Game Totali"
        ],
        "Valore / Probabilità": [
            f"{gm_att_disp:.1f} game",
            f"{p_ov_disp:.1f}% (@{100.0/max(1.0, p_ov_disp):.2f})",
            f"{p_un_disp:.1f}% (@{100.0/max(1.0, p_un_disp):.2f})"
        ],
        "Contesto Torneo": [
            f"{superficie} · {fmt_tag_disp}",
            "Linea calibrata su format e superficie",
            "Linea calibrata su format e superficie"
        ]
    })
    st.dataframe(df_gm_tot_box, hide_index=True, use_container_width=True)

    with col_g2:
        st.subheader("📋 Riepilogo Tecnico")
        p_entrambi_1set = max(1.0, min(95.0, (float(res['p1_1set']) / 100.0) * (float(res['p2_1set']) / 100.0) * (1.12 if al_meglio == 5 else 1.18) * 100.0))
        entrambi_txt = f"{p_entrambi_1set:.0f}% (@{100.0/p_entrambi_1set:.2f})"
        df_riep = pd.DataFrame({
            "Indicatore": ["Elo Generale", f"Elo {superficie}", "Elo Combinato", "Forma Ultimi 10", f"Forma {superficie}", "Tenuta Servizio (Hold)", "Break in Risposta", "Prob. Almeno 1 Set", "Entrambi Vincono 1 Set", "Game Attesi / Tie-Break", "Quota Equa"],
            g1: [f"{res['r1_g']:.0f}", f"{res['r1_s']:.0f}", f"{res['r1_blend']:.0f}", f"{res['forma1_tot']:.0f}%", f"{res['forma1_sup']:.0f}%", f"{res['hold1']:.1f}%", f"{res['brk_ret1']:.1f}%", f"{res['p1_1set']:.0f}%", entrambi_txt, f"{res['game_attesi']:.1f} g | TB {res['prob_tb']:.0f}%", f"{res['quota_equa_1']:.2f}"],
            g2: [f"{res['r2_g']:.0f}", f"{res['r2_s']:.0f}", f"{res['r2_blend']:.0f}", f"{res['forma2_tot']:.0f}%", f"{res['forma2_sup']:.0f}%", f"{res['hold2']:.1f}%", f"{res['brk_ret2']:.1f}%", f"{res['p2_1set']:.0f}%", entrambi_txt, f"{res['game_attesi']:.1f} g | TB {res['prob_tb']:.0f}%", f"{res['quota_equa_2']:.2f}"]
        })
        st.dataframe(df_riep, hide_index=True, use_container_width=True)

    st.subheader("⚖️ Handicap Game")
    hcp_data = res.get('handicap_games') or {}
    if hcp_data.get('righe'):
        diff_g_val = hcp_data.get('diff_game_att', 0.0)
        leader_g = g1 if diff_g_val >= 0 else g2
        st.caption(f"Differenza game vinti attesa: **{leader_g} {abs(diff_g_val):+.1f} game** · Probabilità e quote eque per le linee principali.")
        st.dataframe(pd.DataFrame(hcp_data['righe']), hide_index=True, use_container_width=True)

    st.subheader("🎯 Risultati Fissi Probabili")
    st.dataframe(pd.DataFrame(res['risultati_fissi']), hide_index=True, use_container_width=True)

    st.subheader("🎾 Statistiche Attese Servizio & Break (Ace, DF, Break, Palle Break)")
    df_serv_box = pd.DataFrame({
        "Mercato / Metrica": ["Ace Attesi", "Doppi Falli Attesi", "Break Subiti Attesi", "Break Effettuati Attesi", "Palle Break Affrontate Attese"],
        g1: [f"{res['ace1_att']:.1f}", f"{res['df1_att']:.1f}", f"{res['brk1_sub_att']:.1f}", f"{res['brk2_sub_att']:.1f}", f"{res['bp1_aff_att']:.1f}"],
        g2: [f"{res['ace2_att']:.1f}", f"{res['df2_att']:.1f}", f"{res['brk2_sub_att']:.1f}", f"{res['brk1_sub_att']:.1f}", f"{res['bp2_aff_att']:.1f}"],
        "Totale Match Atteso": [f"{res['ace_tot_att']:.1f}", f"{res['df_tot_att']:.1f}", f"{res['brk_tot_att']:.1f}", f"{res['brk_tot_att']:.1f}", f"{res['bp_tot_att']:.1f} (Linea {res['soglia_bp_tot']:.1f}: Ov {res['p_over_bp_tot']:.0f}% / Un {res['p_under_bp_tot']:.0f}%)"]
    })
    st.dataframe(df_serv_box, hide_index=True, use_container_width=True)

    ext_c = res.get('extra_1s_combo') or {}
    if ext_c:
        st.subheader("🧩 1° Set Game & Combo Esito + Game")
        df_ext = pd.DataFrame({
            "Mercato Extra": [
                f"1° Set Game (Linea {ext_c['soglia_s1_game']:.1f} · Attesi {ext_c['s1_game_att']:.1f})",
                f"Combo Esito + Under {ext_c['soglia_combo_game']:.1f} Game",
                f"Combo Esito + Over {ext_c['soglia_combo_game']:.1f} Game"
            ],
            g1: [
                f"Over {ext_c['p_over_s1_game']:.0f}% / Under {ext_c['p_under_s1_game']:.0f}%",
                f"{g1} + Under: {ext_c['p_g1_un_combo']:.1f}% (@{100.0/max(1.0, ext_c['p_g1_un_combo']):.2f})",
                f"{g1} + Over: {ext_c['p_g1_ov_combo']:.1f}% (@{100.0/max(1.0, ext_c['p_g1_ov_combo']):.2f})"
            ],
            g2: [
                f"Over {ext_c['p_over_s1_game']:.0f}% / Under {ext_c['p_under_s1_game']:.0f}%",
                f"{g2} + Under: {ext_c['p_g2_un_combo']:.1f}% (@{100.0/max(1.0, ext_c['p_g2_un_combo']):.2f})",
                f"{g2} + Over: {ext_c['p_g2_ov_combo']:.1f}% (@{100.0/max(1.0, ext_c['p_g2_ov_combo']):.2f})"
            ]
        })
        st.dataframe(df_ext, hide_index=True, use_container_width=True)

    st.subheader(f"🎯 Over / Under Game Singoli Giocatori ({cat_torneo_sel})")
    df_gm_sing = pd.DataFrame({
        "Mercato Giocatore": [
            f"Game Vinti Attesi ({cat_torneo_sel})",
            f"Prob. Over Game Vinti (Linee {res['gm_g1']['soglia_ov_vinti']:.1f} / {res['gm_g2']['soglia_ov_vinti']:.1f})",
            f"Prob. Under Game Vinti (Linee {res['gm_g1']['soglia_un_vinti']:.1f} / {res['gm_g2']['soglia_un_vinti']:.1f})",
            f"Game al Servizio Attesi (Linea {res['gm_g1']['soglia_srv']:.1f} / {res['gm_g2']['soglia_srv']:.1f})",
            "Prob. Over Game Servizio",
            "Prob. Under Game Servizio"
        ],
        g1: [
            f"{res['gm_g1']['game_vinti_att']:.1f}",
            f"{res['gm_g1']['p_over_vinti']:.1f}%",
            f"{res['gm_g1']['p_under_vinti']:.1f}%",
            f"{res['gm_g1']['game_srv_att']:.1f}",
            f"{res['gm_g1']['p_over_srv']:.1f}%",
            f"{res['gm_g1']['p_under_srv']:.1f}%"
        ],
        g2: [
            f"{res['gm_g2']['game_vinti_att']:.1f}",
            f"{res['gm_g2']['p_over_vinti']:.1f}%",
            f"{res['gm_g2']['p_under_vinti']:.1f}%",
            f"{res['gm_g2']['game_srv_att']:.1f}",
            f"{res['gm_g2']['p_over_srv']:.1f}%",
            f"{res['gm_g2']['p_under_srv']:.1f}%"
        ]
    })
    st.dataframe(df_gm_sing, hide_index=True, use_container_width=True)

    # Riepilogo Over / Under Totale Partita calcolato dai game attesi del match e dei due giocatori
    gm_att_tot = float(res.get('game_attesi', 0.0))
    if gm_att_tot <= 0.0:
        gm_att_tot = float(res['gm_g1']['game_vinti_att']) + float(res['gm_g2']['game_vinti_att'])
    soglia_tot_partita = max(14.5 if is_ng_sel else 18.5, np.floor(gm_att_tot) + 0.5)
    p_ov_tot_partita = _prob_over_discreto(gm_att_tot, soglia_tot_partita, dispersione=1.6)
    p_un_tot_partita = 100.0 - p_ov_tot_partita

    st.caption(
        f"📌 **Totale Partita ({cat_torneo_sel} · {superficie}):** Game Totali Attesi **{gm_att_tot:.1f}** "
        f"(somma game singoli: {res['gm_g1']['game_vinti_att']:.1f} + {res['gm_g2']['game_vinti_att']:.1f}) · "
        f"Linea **{soglia_tot_partita:.1f}**: **Over {p_ov_tot_partita:.1f}%** (@{100.0/max(1.0, p_ov_tot_partita):.2f}) / "
        f"**Under {p_un_tot_partita:.1f}%** (@{100.0/max(1.0, p_un_tot_partita):.2f})"
    )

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
    st.caption(f"Nota: il database termina al {data_max.strftime('%d/%m/%Y')} e non include eventuali aggiornamenti di classifica successivi. 'Ultimo Rank DB' indica il ranking registrato all'ultimo match del giocatore nel file.")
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
    st.caption("Per ogni match concluso il modello usa solo i dati disponibili prima dell'inizio del match. Puoi verificare sia la Vittoria Match sia i mercati Game Totali (BO3) e Tie-Break.")

    stagioni_disp = sorted(df_pred_storico['Stagione'].unique().tolist(), reverse=True)
    col_v1, col_v2, col_v3 = st.columns([2, 1, 1.4])
    with col_v1:
        st_ver = st.selectbox("Seleziona stagione da verificare", stagioni_disp, index=0)
    with col_v2:
        sup_ver = st.selectbox("Filtra superficie", ["Tutte", "Hard", "Clay", "Grass"])
    with col_v3:
        merc_ver = st.selectbox("Mercato da verificare", ["Vittoria Match", "Game Totali (BO3)", "Tie-Break Match"])

    df_sub_ver = df_pred_storico[df_pred_storico['Stagione'] == st_ver].copy()
    if sup_ver != "Tutte":
        df_sub_ver = df_sub_ver[df_sub_ver['Superficie'] == sup_ver]

    tot_tip = 0
    presi_tip = 0
    righe_ver = []

    if merc_ver == "Vittoria Match":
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
        brier_val = float(np.mean(((df_sub_ver['Prob_V'] / 100.0) - 1.0) ** 2)) if len(df_sub_ver) > 0 else np.nan
        brier_label = "Brier Score (più basso = meglio)"

    elif merc_ver == "Game Totali (BO3)":
        df_bo3 = df_sub_ver[(df_sub_ver['Al_Meglio_Di'] == 3) & df_sub_ver['Tot_Games_Real'].notna() & df_sub_ver['Games_Att_BO3'].notna()].copy()
        errs_g = []
        for _, r in df_bo3.iterrows():
            g_att = float(r['Games_Att_BO3'])
            g_real = float(r['Tot_Games_Real'])
            errs_g.append(abs(g_real - g_att))
            if g_att >= 23.6:
                soglia_g = np.floor(g_att - 0.8) + 0.5
                preso = g_real > soglia_g
                tot_tip += 1
                if preso:
                    presi_tip += 1
                esito_str = f"{'✅' if preso else '❌'} Over {soglia_g:.1f} (attesi {g_att:.1f} | reali {int(g_real)})"
            elif g_att <= 21.4:
                soglia_g = np.floor(g_att + 0.8) + 0.5
                preso = g_real < soglia_g
                tot_tip += 1
                if preso:
                    presi_tip += 1
                esito_str = f"{'✅' if preso else '❌'} Under {soglia_g:.1f} (attesi {g_att:.1f} | reali {int(g_real)})"
            else:
                esito_str = f"➖ Zona neutra (attesi {g_att:.1f} | reali {int(g_real)})"

            righe_ver.append({
                "Data": r['Data'],
                "Torneo": r['Torneo'],
                "Superficie": r['Superficie'],
                "Vincitore": r['Vincitore'],
                "Sconfitto": r['Sconfitto'],
                "Game Attesi / Reali": f"{g_att:.1f} / {int(g_real)}",
                "Quota Media V / S": f"{r['Quota_V']:.2f} / {r['Quota_S']:.2f}" if pd.notna(r['Quota_V']) else "-",
                "Verifica Tip": esito_str
            })
        brier_val = float(np.mean(errs_g)) if errs_g else np.nan
        brier_label = "Errore Medio Game (MAE)"

    else:
        df_tb = df_sub_ver[df_sub_ver['TB_Real'].notna() & df_sub_ver['Prob_TB_Att'].notna()].copy()
        for _, r in df_tb.iterrows():
            p_tb = float(r['Prob_TB_Att'])
            tb_si = float(r['TB_Real']) > 0
            if p_tb >= 38.0:
                tot_tip += 1
                if tb_si:
                    presi_tip += 1
                esito_str = f"{'✅' if tb_si else '❌'} Sì Tie-Break ({p_tb:.0f}% | Reale: {'Sì' if tb_si else 'No'})"
            else:
                esito_str = f"➖ Sotto soglia ({p_tb:.0f}% | Reale: {'Sì' if tb_si else 'No'})"

            righe_ver.append({
                "Data": r['Data'],
                "Torneo": r['Torneo'],
                "Superficie": r['Superficie'],
                "Vincitore": r['Vincitore'],
                "Sconfitto": r['Sconfitto'],
                "Prob TB / Reale": f"{p_tb:.0f}% / {'Sì' if tb_si else 'No'}",
                "Quota Media V / S": f"{r['Quota_V']:.2f} / {r['Quota_S']:.2f}" if pd.notna(r['Quota_V']) else "-",
                "Verifica Tip": esito_str
            })
        brier_val = float(np.mean(((df_tb['Prob_TB_Att'] / 100.0) - (df_tb['TB_Real'] > 0).astype(float)) ** 2)) if len(df_tb) > 0 else np.nan
        brier_label = "Brier Score Tie-Break"

    perc_ok = (presi_tip / tot_tip * 100.0) if tot_tip > 0 else 0.0
    vm1, vm2, vm3, vm4 = st.columns(4)
    vm1.metric("Tip Valutati", tot_tip)
    vm2.metric("Tip Andati a Segno", presi_tip)
    vm3.metric("Percentuale Successo", f"{perc_ok:.1f}%")
    vm4.metric(brier_label, f"{brier_val:.3f}" if pd.notna(brier_val) else "-")

    if righe_ver:
        st.dataframe(pd.DataFrame(righe_ver[::-1]), hide_index=True, use_container_width=True)
    else:
        st.info("Nessun match trovato per i filtri selezionati.")


with tab_schedina:
    st.subheader("🎟️ Generatore Schedina Giornaliera")
    st.caption(
        "Seleziona automaticamente fino a un numero illimitato di partite dal programma giornaliero con quota equa stimata nel range scelto, "
        "con 1 sola giocata assegnata per partita e possibilità di selezionare/aggiungere manualmente le partite in programma o personalizzate."
    )

    if "partite_manuali_schedina" not in st.session_state:
        st.session_state["partite_manuali_schedina"] = []

    # Costruisce elenco completo delle partite giornaliere disponibili per selezione rapida
    opzioni_match_programma = []
    mappa_match_programma = {}
    for idx_m, m in enumerate(prossimi_atp_tutti):
        lbl_m = f"{m.get('Stato', '')} | {m.get('Data', '')} {m.get('Ora', '')} · {m.get('G1', '')} vs {m.get('G2', '')} ({m.get('Torneo', '')}) [#{idx_m}]"
        opzioni_match_programma.append(lbl_m)
        mappa_match_programma[lbl_m] = m

    with st.expander("➕ Seleziona partite in programma o aggiungi partita manualmente", expanded=True):
        if opzioni_match_programma:
            match_prog_selezionati = st.multiselect(
                "📌 Seleziona uno o più match dal programma / tabellone giornaliero da includere o forzare nella schedina",
                options=opzioni_match_programma,
                default=[],
                key="ms_match_programma_sch",
                help="Puoi scegliere tutte le partite in programma che vuoi: verranno incluse nella schedina anche se la loro quota equa è fuori dal range automatico (verrà comunque mostrata la loro quota stimata)."
            )
        else:
            match_prog_selezionati = []
            st.caption("Nessun match caricato dal feed automatico al momento; puoi aggiungere qualsiasi partita qui sotto.")

        with st.form("form_aggiungi_partita_schedina", clear_on_submit=True):
            st.markdown("**Oppure aggiungi una partita personalizzata:**")
            c_m1, c_m2 = st.columns(2)
            with c_m1:
                g1_man = st.selectbox(
                    "Giocatore 1",
                    options=lista_giocatori_completa if "lista_giocatori_completa" in locals() else lista_giocatori,
                    key="man_g1_sch"
                )
            with c_m2:
                g2_man = st.selectbox(
                    "Giocatore 2",
                    options=lista_giocatori_completa if "lista_giocatori_completa" in locals() else lista_giocatori,
                    index=1 if len(lista_giocatori) > 1 else 0,
                    key="man_g2_sch"
                )

            c_m3, c_m4, c_m5, c_m6 = st.columns([1.4, 1.0, 1.0, 1.2])
            with c_m3:
                torneo_man = st.text_input("Torneo", value="ATP Tour", key="man_torneo_sch")
            with c_m4:
                sup_man = st.selectbox("Superficie", options=["Hard", "Clay", "Grass", "Carpet"], index=0, key="man_sup_sch")
            with c_m5:
                bo_man = st.selectbox("Formato", options=[3, 5], format_func=lambda x: f"Best of {x}", index=0, key="man_bo_sch")
            with c_m6:
                ora_man = st.text_input("Orario", value="Manuale", key="man_ora_sch")

            submitted_man = st.form_submit_button("Aggiungi partita alla lista", use_container_width=True)
            if submitted_man:
                if not g1_man or not g2_man or g1_man == g2_man:
                    st.warning("Seleziona due giocatori ATP differenti.")
                else:
                    _, _, cat_man, _, _ = _deduci_contesto_torneo(torneo_man, sup_man)
                    st.session_state["partite_manuali_schedina"].append({
                        "Stato": "Manuale",
                        "Stato_Code": "pre",
                        "Data": datetime.now(timezone(timedelta(hours=1))).strftime("%d/%m/%Y"),
                        "Ora": ora_man.strip() if ora_man.strip() else "Manuale",
                        "Torneo": torneo_man.strip() if torneo_man.strip() else "ATP Tour",
                        "Categoria": cat_man,
                        "Superficie": sup_man,
                        "Best_Of": int(bo_man),
                        "G1": g1_man,
                        "G2": g2_man,
                        "G1_raw": g1_man,
                        "G2_raw": g2_man,
                        "Manuale": True
                    })
                    st.success(f"Aggiunta partita: {g1_man} vs {g2_man}")
                    st.rerun()

    if st.session_state["partite_manuali_schedina"]:
        c_info_m, c_btn_m = st.columns([4, 1.2])
        with c_info_m:
            st.caption(f"Partite aggiunte manualmente: {len(st.session_state['partite_manuali_schedina'])}")
        with c_btn_m:
            if st.button("🗑️ Svuota manuali", key="btn_clear_man_sch", use_container_width=True):
                st.session_state["partite_manuali_schedina"] = []
                st.rerun()

    col_s1, col_s2, col_s3, col_s4 = st.columns([1.1, 1.1, 1.0, 1.4])
    with col_s1:
        quota_min_sch = st.number_input("Quota minima singola", min_value=1.01, max_value=5.00, value=1.15, step=0.05, key="sch_q_min")
    with col_s2:
        quota_max_sch = st.number_input("Quota massima singola", min_value=1.10, max_value=10.00, value=2.50, step=0.05, key="sch_q_max")
    with col_s3:
        illimitato_sch = st.checkbox("Numero illimitato", value=True, key="sch_illimitato")
    with col_s4:
        max_eventi_sch = st.number_input(
            "Max partite in schedina",
            min_value=1,
            max_value=200,
            value=10,
            step=1,
            disabled=bool(illimitato_sch),
            key="sch_max_ev"
        )

    # Identifica i match scelti esplicitamente dal programma tramite multiselect
    match_scelti_prog = []
    chiavi_scelte_prog = set()
    for lbl_sel in match_prog_selezionati:
        m_obj = mappa_match_programma.get(lbl_sel)
        if m_obj is not None:
            k_obj = (
                str(m_obj.get("Data", "")).strip(),
                str(m_obj.get("Ora", "")).strip(),
                str(m_obj.get("Torneo", "")).strip().lower(),
                str(m_obj.get("G1", "")).strip().lower(),
                str(m_obj.get("G2", "")).strip().lower(),
            )
            if k_obj not in chiavi_scelte_prog:
                chiavi_scelte_prog.add(k_obj)
                m_copy = dict(m_obj)
                m_copy["Selezionato_Manualmente"] = True
                match_scelti_prog.append(m_copy)

    # Combina TUTTE le partite giornaliere (programmate, live, concluse oggi) + eventuali partite manuali
    tutte_partite_giorno = []
    chiavi_viste = set()
    for m in (match_scelti_prog + prossimi_atp_tutti + st.session_state["partite_manuali_schedina"]):
        k_m = (
            str(m.get("Data", "")).strip(),
            str(m.get("Ora", "")).strip(),
            str(m.get("Torneo", "")).strip().lower(),
            str(m.get("G1", "")).strip().lower(),
            str(m.get("G2", "")).strip().lower(),
        )
        is_sel_or_man = bool(m.get("Manuale", False)) or (k_m in chiavi_scelte_prog)
        chiave_m = (
            str(m.get("Data", "")).strip(),
            str(m.get("Torneo", "")).strip().lower(),
            str(m.get("G1", "")).strip().lower(),
            str(m.get("G2", "")).strip().lower(),
            is_sel_or_man
        )
        if chiave_m not in chiavi_viste:
            chiavi_viste.add(chiave_m)
            m_item = dict(m)
            m_item["Forzata_In_Schedina"] = bool(m.get("Manuale", False)) or (k_m in chiavi_scelte_prog)
            tutte_partite_giorno.append(m_item)

    if quota_min_sch >= quota_max_sch:
        st.warning("La quota minima deve essere inferiore alla quota massima.")
    elif not tutte_partite_giorno:
        st.info(
            "Nessuna partita ATP sul tabellone di oggi e nessuna partita aggiunta manualmente. "
            "Puoi selezionare o aggiungere una partita qui sopra oppure attendere il programma giornaliero."
        )
    else:
        candidati_in_range = []
        candidati_forzati_fuori_range = []
        righe_tutte_partite = []

        for m in tutte_partite_giorno:
            sup_item = m.get('Superficie', 'Hard')
            bo_item = int(m.get('Best_Of', 3))
            cat_item = m.get('Categoria', 'ATP Tour')
            is_forzata = bool(m.get('Forzata_In_Schedina', False))
            _, _, _, peso_item, _ = _deduci_contesto_torneo(m.get('Torneo', ''), sup_item)
            is_ng_item = _is_next_gen_torneo(m.get('Torneo', ''))
            res_s = analizza_sfida_atp(
                df_all, elo_gen, elo_sup, m['G1'], m['G2'],
                superficie=sup_item, al_meglio_di=(5 if is_ng_item else bo_item),
                soglia_tip=float(soglia_tip_ver),
                torneo_nome=m.get('Torneo', ''), peso_torneo=peso_item,
                stats_giocatore=stats_giocatore, formato_4_game=is_ng_item
            )

            # Raccoglie tutti i possibili esiti/mercati valutati per la partita (1 sola giocata verrà assegnata alla partita)
            opzioni_match_sch = [
                ("Vittoria Match", f"Vittoria {m['G1']}", float(res_s['p1'])),
                ("Vittoria Match", f"Vittoria {m['G2']}", float(res_s['p2'])),
                ("Handicap Set", f"{m['G1']} Almeno 1 Set (+1.5 Set)", float(res_s['p1_1set'])),
                ("Handicap Set", f"{m['G2']} Almeno 1 Set (+1.5 Set)", float(res_s['p2_1set'])),
                ("Game Totali", f"Over {res_s['soglia_ov_gm_tot']:.1f} Game Totali", float(res_s['p_ov_gm_tot'])),
                ("Game Totali", f"Under {res_s['soglia_un_gm_tot']:.1f} Game Totali", float(res_s['p_un_gm_tot'])),
                ("Ace Totali", f"Over {res_s['soglia_ace_tot']:.1f} Ace", float(res_s['p_over_ace_tot'])),
                ("Ace Totali", f"Under {res_s['soglia_ace_under']:.1f} Ace", float(res_s['p_under_ace_tot'])),
                ("Break Totali", f"Over {res_s['soglia_brk_tot']:.1f} Break", float(res_s['p_over_brk_tot'])),
                ("Break Totali", f"Under {res_s['soglia_brk_under']:.1f} Break", float(res_s['p_under_brk_tot'])),
            ]
            for merc_g, lbl_g, prob_g in (res_s.get('giocate_alta_prob') or []):
                opzioni_match_sch.append((merc_g, lbl_g, float(prob_g)))

            migliore_in_range = None
            miglior_score_range = -1.0
            migliore_assoluto = None
            miglior_score_assoluto = -1.0

            n_min_camp = min(int(res_s.get('n_match_1', 0)), int(res_s.get('n_match_2', 0)))
            bonus_campione = min(12.0, n_min_camp * 0.6)

            for merc_c, lbl_c, prob_c in opzioni_match_sch:
                if prob_c <= 1.0 or prob_c >= 99.0:
                    continue
                q_eq = round(100.0 / prob_c, 2)
                peso_m = 1.08 if merc_c == "Vittoria Match" else (1.03 if merc_c in ("Handicap Set", "Game Totali") else 0.97)
                score_c = (prob_c * peso_m) + bonus_campione

                if score_c > miglior_score_assoluto:
                    miglior_score_assoluto = score_c
                    migliore_assoluto = {
                        "Stato": m['Stato'],
                        "Data": m['Data'],
                        "Ora": m['Ora'],
                        "Torneo": f"{m['Torneo']} [{cat_item}]",
                        "Partita": f"{m['G1']} vs {m['G2']}",
                        "Mercato": merc_c,
                        "Pronostico": lbl_c,
                        "Probabilità": prob_c,
                        "Quota Stimata": q_eq,
                        "Campione": f"{res_s['n_match_1']} / {res_s['n_match_2']} match",
                        "Score": score_c,
                        "In_Range": (quota_min_sch <= q_eq <= quota_max_sch),
                        "Forzata": is_forzata
                    }

                if quota_min_sch <= q_eq <= quota_max_sch and score_c > miglior_score_range:
                    miglior_score_range = score_c
                    migliore_in_range = {
                        "Stato": m['Stato'],
                        "Data": m['Data'],
                        "Ora": m['Ora'],
                        "Torneo": f"{m['Torneo']} [{cat_item}]",
                        "Partita": f"{m['G1']} vs {m['G2']}",
                        "Mercato": merc_c,
                        "Pronostico": lbl_c,
                        "Probabilità": prob_c,
                        "Quota Stimata": q_eq,
                        "Campione": f"{res_s['n_match_1']} / {res_s['n_match_2']} match",
                        "Score": score_c,
                        "In_Range": True,
                        "Forzata": is_forzata
                    }

            if migliore_in_range is not None:
                candidati_in_range.append(migliore_in_range)
            elif is_forzata and migliore_assoluto is not None:
                candidati_forzati_fuori_range.append(migliore_assoluto)

            # Assegna sempre 1 sola giocata per ciascuna partita nella tabella completa del giorno
            scelta_singola_match = migliore_in_range if migliore_in_range is not None else migliore_assoluto
            if scelta_singola_match is not None:
                righe_tutte_partite.append({
                    "Stato": scelta_singola_match["Stato"],
                    "Ora": scelta_singola_match["Ora"],
                    "Torneo": scelta_singola_match["Torneo"],
                    "Partita": scelta_singola_match["Partita"],
                    "1 Giocata Assegnata": f"[{scelta_singola_match['Mercato']}] {scelta_singola_match['Pronostico']}",
                    "Prob. Modello": f"{scelta_singola_match['Probabilità']:.1f}%",
                    "Quota Stimata": f"@{scelta_singola_match['Quota Stimata']:.2f}",
                    "Nel Range": "✅ Sì" if scelta_singola_match["In_Range"] else ("📌 Selezionata" if is_forzata else "⚠️ Fuori range")
                })

        candidati_in_range.sort(key=lambda x: x['Score'], reverse=True)
        candidati_ordinati = candidati_in_range + candidati_forzati_fuori_range
        selezionate_sch = candidati_ordinati if illimitato_sch else candidati_ordinati[:int(max_eventi_sch)]

        if selezionate_sch:
            quota_totale_sch = 1.0
            prob_combinata_sch = 1.0
            for ev_s in selezionate_sch:
                quota_totale_sch *= ev_s['Quota Stimata']
                prob_combinata_sch *= (ev_s['Probabilità'] / 100.0)
            prob_combinata_pct = prob_combinata_sch * 100.0
            limite_lbl = "Illimitato" if illimitato_sch else str(int(max_eventi_sch))

            sm1, sm2, sm3 = st.columns(3)
            sm1.metric("Eventi Selezionati", f"{len(selezionate_sch)} / {limite_lbl}")
            sm2.metric("Quota Totale Schedina", f"@{quota_totale_sch:.2f}")
            sm3.metric("Probabilità Combinata", f"{prob_combinata_pct:.1f}%")

            badges_sch = "".join([
                f'<span class="singola-leg">🎟️ <b>{ev["Partita"]}</b> · [{ev["Mercato"]}] {ev["Pronostico"]} — '
                f'<b>@{ev["Quota Stimata"]:.2f}</b> <span style="color:#94A3B8;">({ev["Probabilità"]:.1f}%)</span></span>'
                for ev in selezionate_sch
            ])
            st.markdown(
                f'<div class="singola-box">'
                f'<div style="color:#E2E8F0;font-size:0.98rem;margin-bottom:8px;"><b>Schedina Consigliata del Giorno</b> · Quota complessiva stimata: <b>@{quota_totale_sch:.2f}</b></div>'
                f'{badges_sch}'
                f'</div>',
                unsafe_allow_html=True
            )

            df_sch_disp = pd.DataFrame([
                {
                    "Stato": ev["Stato"],
                    "Data / Ora": f"{ev['Data']} {ev['Ora']}".strip(),
                    "Torneo": ev["Torneo"],
                    "Partita": ev["Partita"],
                    "Mercato": ev["Mercato"],
                    "Pronostico": ev["Pronostico"],
                    "Prob. Modello": f"{ev['Probabilità']:.1f}%",
                    "Quota Stimata": f"@{ev['Quota Stimata']:.2f}",
                    "Range": "✅" if ev.get("In_Range") else "📌 Extra",
                    "Storico Giocatori": ev["Campione"]
                }
                for ev in selezionate_sch
            ])
            st.dataframe(df_sch_disp, hide_index=True, use_container_width=True)
        else:
            st.info(
                f"Nessuna partita giornaliera presenta oggi un esito con quota stimata compresa tra @{quota_min_sch:.2f} e @{quota_max_sch:.2f}. "
                "Prova ad ampliare leggermente il range quote qui sopra oppure seleziona/aggiungi partite manualmente."
            )

        if righe_tutte_partite:
            st.divider()
            st.subheader("📋 Tutte le Partite del Giorno (1 Giocata Assegnata per Match)")
            st.dataframe(pd.DataFrame(righe_tutte_partite), hide_index=True, use_container_width=True)
