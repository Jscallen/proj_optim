import json
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st
from bs4 import BeautifulSoup

UPLOAD_DIR = Path(__file__).parent / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

st.set_page_config(
    page_title="Veille Appels d'Offres",
    page_icon="",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=DM+Sans:ital,opsz,wght@0,9..40,300;0,9..40,400;0,9..40,500;1,9..40,300&display=swap');

html, body, [class*="css"] {
    font-family: 'DM Sans', sans-serif;
}

/* Header */
.main-header {
    background: linear-gradient(135deg, #0f172a 0%, #1e3a5f 100%);
    padding: 2rem 2.5rem;
    border-radius: 16px;
    margin-bottom: 2rem;
    border: 1px solid rgba(99,179,237,0.15);
}
.main-header h1 {
    font-family: 'Syne', sans-serif;
    font-weight: 800;
    font-size: 2rem;
    color: #e2e8f0;
    margin: 0 0 0.25rem 0;
    letter-spacing: -0.5px;
}
.main-header p {
    color: #94a3b8;
    margin: 0;
    font-size: 0.95rem;
    font-weight: 300;
}

/* Stats bar */
.stats-bar {
    display: flex;
    gap: 1rem;
    margin-bottom: 1.5rem;
    flex-wrap: wrap;
}
.stat-pill {
    background: #1e293b;
    border: 1px solid #334155;
    border-radius: 999px;
    padding: 0.35rem 1rem;
    font-size: 0.82rem;
    color: #94a3b8;
    font-weight: 500;
}
.stat-pill span {
    color: #63b3ed;
    font-weight: 700;
}

/* Carte AO */
.ao-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-left: 4px solid #3b82f6;
    border-radius: 12px;
    padding: 1.2rem 1.5rem;
    margin-bottom: 0.75rem;
    transition: box-shadow 0.2s;
}
.ao-card:hover {
    box-shadow: 0 4px 20px rgba(59,130,246,0.1);
}
.ao-card-header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 1rem;
    flex-wrap: wrap;
}
.ao-titre {
    font-family: 'Syne', sans-serif;
    font-weight: 600;
    font-size: 1rem;
    color: #ffffff;
    flex: 1;
    line-height: 1.4;
}
.ao-badges {
    display: flex;
    gap: 0.5rem;
    flex-wrap: wrap;
    align-items: center;
}
.badge {
    border-radius: 6px;
    padding: 0.2rem 0.65rem;
    font-size: 0.75rem;
    font-weight: 600;
    white-space: nowrap;
}
.badge-source {
    background: #eff6ff;
    color: #1d4ed8;
    border: 1px solid #bfdbfe;
}
.badge-sujet {
    background: #f0fdf4;
    color: #15803d;
    border: 1px solid #bbf7d0;
}
.badge-urgent {
    background: #fef2f2;
    color: #dc2626;
    border: 1px solid #fecaca;
}
.badge-normal {
    background: #f8fafc;
    color: #475569;
    border: 1px solid #e2e8f0;
}
.ao-meta {
    margin-top: 0.6rem;
    display: flex;
    gap: 1.5rem;
    font-size: 0.82rem;
    color: ;
    flex-wrap: wrap;
}
.ao-meta-item {
    display: flex;
    align-items: center;
    gap: 0.3rem;
}

/* Pièces jointes */
.pj-section {
    margin-top: 0.8rem;
    padding-top: 0.8rem;
    border-top: 1px dashed #e2e8f0;
}
.pj-title {
    font-size: 0.78rem;
    font-weight: 600;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-bottom: 0.5rem;
}
.pj-links {
    display: flex;
    gap: 0.5rem;
    flex-wrap: wrap;
}
.pj-link {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 0.25rem 0.75rem;
    font-size: 0.8rem;
    color: #3b82f6;
    text-decoration: none;
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
}
.pj-link:hover { background: #eff6ff; }

/* Description */
.ao-description {
    margin-top: 0.75rem;
    padding: 0.75rem 1rem;
    background: #f8fafc;
    border-radius: 8px;
    font-size: 0.87rem;
    color: #475569;
    line-height: 1.6;
    border-left: 3px solid #e2e8f0;
}

/* Sidebar */
[data-testid="stSidebar"] {
    background: #0f172a !important;
}
[data-testid="stSidebar"] * {
    color: #cbd5e1 !important;
}
[data-testid="stSidebar"] h2 {
    font-family: 'Syne', sans-serif !important;
    font-weight: 700 !important;
    color: #e2e8f0 !important;
    font-size: 1.1rem !important;
}

/* Bouton lancer scraper */
.stButton button {
    background: #3b82f6 !important;
    color: white !important;
    border: none !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
    width: 100% !important;
}
.stButton button:hover {
    background: #2563eb !important;
}

/* Expander */
[data-testid="stExpander"] {
    border: none !important;
    background: transparent !important;
}


}
.source-sep::after {
    content: '';
    flex: 1;
    height: 1px;
    background: #e2e8f0;
}

/* Empty state */
.empty-state {
    text-align: center;
    padding: 4rem 2rem;
    color: #94a3b8;
}
.empty-state h3 {
    font-family: 'Syne', sans-serif;
    color: #475569;
    margin-bottom: 0.5rem;
}
</style>
""", unsafe_allow_html=True)


DB_PATH = Path(__file__).parent / "appels_offres.duckdb"

SOURCE_LABELS = {
    "opco_atlas"      : "OPCO Atlas",
    "emarchespublics" : "e-Marchés Publics",
    "boamp"           : "BOAMP",
}

SOURCE_COLORS = {
    "opco_atlas"      : "#3b82f6",
    "emarchespublics" : "#8b5cf6",
    "boamp"           : "#f59e0b",
}


@st.cache_data(ttl=60)
def load_data() -> pd.DataFrame:
    """Charge tous les AOs de toutes les tables DuckDB."""
    if not DB_PATH.exists():
        return pd.DataFrame()

    con = duckdb.connect(str(DB_PATH), read_only=True)
    tables = [
        r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='main'"
        ).fetchall()
    ]

    dfs = []
    for table in tables:
        try:
            df = con.execute(
                f"SELECT * FROM {table} WHERE date_limite >= CURRENT_DATE OR date_limite IS NULL"
            ).df()
            dfs.append(df)
        except Exception:
            pass

    con.close()

    if not dfs:
        return pd.DataFrame()

    df = pd.concat(dfs, ignore_index=True)

    if "liens" in df.columns:
        import json
        df["liens"] = df["liens"].apply(
            lambda x: json.loads(x) if isinstance(x, str) and x.strip().startswith("[")
                      else (x if isinstance(x, list) else [])
        )


    if "description" in df.columns:
        df["description"] = df["description"].apply(
            lambda x: BeautifulSoup(x, "lxml").get_text(" ", strip=True)
                  if isinstance(x, str) and "<" in x else (x or "")
    )

    for col in ["date_publication", "date_limite"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce").dt.date

    df = df.sort_values("date_limite", ascending=True, na_position="last")

    return df


def parse_liens(liens_raw) -> list[dict]:
    if not liens_raw:
        return []
    try:
        if isinstance(liens_raw, str):
            return json.loads(liens_raw)
        return liens_raw if isinstance(liens_raw, list) else []
    except Exception:
        return []


def jours_restants(date_limite) -> int | None:
    if not date_limite or pd.isna(date_limite):
        return None
    try:
        delta = date_limite - date.today()
        return delta.days
    except Exception:
        return None


def badge_source(source: str) -> str:
    label = SOURCE_LABELS.get(source, source)
    return f'<span class="badge badge-source">{label}</span>'


def badge_sujet(sujet: str) -> str:
    if not sujet:
        return ""
    sujet_court = sujet[:35] + "…" if len(sujet) > 35 else sujet
    return f'<span class="badge badge-sujet">{sujet_court}</span>'


def badge_date(jours: int | None) -> str:
    if jours is None:
        return '<span class="badge badge-normal">Date inconnue</span>'
    if jours <= 7:
        return f'<span class="badge badge-urgent">⚠ {jours}j restants</span>'
    return f'<span class="badge badge-normal"> {jours}j restants</span>'


def render_ao_card(row: pd.Series, idx: int) -> None:
    """Affiche une carte AO avec expander intégré."""

    liens        = parse_liens(row.get("liens"))
    jours        = jours_restants(row.get("date_limite"))
    source       = str(row.get("source", ""))
    sujet        = str(row.get("sujet_ao", "") or "")
    titre        = str(row.get("titre", "") or "Sans titre")
    description  = str(row.get("description", "") or "")
    lien_fiche   = str(row.get("lien", "") or "")
    date_pub     = row.get("date_publication")
    date_lim     = row.get("date_limite")

    date_pub_str = date_pub.strftime("%d/%m/%Y") if date_pub and not pd.isna(date_pub) else "—"
    date_lim_str = date_lim.strftime("%d/%m/%Y") if date_lim and not pd.isna(date_lim) else "—"

    with st.container(border=True):

        st.markdown(f"""
        <div class="ao-card-header">
            <div class="ao-titre">{titre}</div>
            <div class="ao-badges">
                {badge_source(source)}
                {badge_sujet(sujet)}
                {badge_date(jours)}
            </div>
        </div>
        <div class="ao-meta">
            <span class="ao-meta-item"> Publié le {date_pub_str}</span>
            <span class="ao-meta-item">⏱ Limite : {date_lim_str}</span>
        </div>
        """, unsafe_allow_html=True)

        with st.expander("Voir le détail", expanded=False):
            col1, col2 = st.columns([2, 1])

            with col1:
                if description:
                    st.markdown("**Description**")
                    st.markdown(
                        f'<div class="ao-description">{description}</div>',
                        unsafe_allow_html=True
                    )
                if lien_fiche:
                    st.markdown(f" **[Accéder à la fiche complète]({lien_fiche})**")

            with col2:
                st.markdown("**Informations**")
                st.markdown(f"- **Source :** {SOURCE_LABELS.get(source, source)}")
                st.markdown(f"- **Catégorie :** {sujet or '—'}")
                st.markdown(f"- **Publication :** {date_pub_str}")
                st.markdown(f"- **Date limite :** {date_lim_str}")
                if jours is not None and jours >= 0:
                    st.progress(min(1.0, max(0.0, 1 - jours / 90)), text=f"{jours} jour(s) restant(s)")

            if liens:
                pj_html = '<div class="pj-section"><div class="pj-title">📎 Pièces jointes</div><div class="pj-links">'
                for pj in liens:
                    pj_url   = pj.get("url", "#")
                    pj_titre = pj.get("titre") or "Document"
                    pj_type  = pj.get("type_taille", "")
                    label    = pj_titre + (f" [{pj_type}]" if pj_type else "")
                    pj_html += f'<a class="pj-link" href="{pj_url}" target="_blank">📄 {label}</a>'
                pj_html += "</div></div>"
                st.markdown(pj_html, unsafe_allow_html=True)

def page_recuperation_docs():
    st.markdown("##  Récupération des documents")
    st.markdown(
        "Dépose ici les documents (DCE, annexes, réponses, analyses, etc.). "
        "Ils seront stockés localement."
    )

    st.markdown("###  Déposer des fichiers")

    fichiers = st.file_uploader(
        "Sélectionner des fichiers",
        type=["pdf", "docx", "xlsx", "csv", "zip"],
        accept_multiple_files=True
    )

    if fichiers:
        saved = 0
        for f in fichiers:
            file_path = UPLOAD_DIR / f.name
            with open(file_path, "wb") as buffer:
                buffer.write(f.getbuffer())
            saved += 1

        st.success(f" {saved} fichier(s) enregistré(s)")

    st.markdown("---")
    st.markdown("###  Documents déposés")

    docs = sorted(UPLOAD_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)

    if not docs:
        st.info("Aucun document déposé pour le moment.")
        return

    for doc in docs:
        col1, col2, col3 = st.columns([6, 2, 1])

        with col1:
            st.markdown(f" **{doc.name}**")

        with col2:
            with open(doc, "rb") as f:
                st.download_button(
                    label="⬇ Télécharger",
                    data=f,
                    file_name=doc.name,
                    mime="application/octet-stream",
                    key=f"dl_{doc.name}"
                )

        with col3:
            if st.button("🗑", key=f"del_{doc.name}"):
                doc.unlink()
                st.rerun()


def main():
    df = load_data()

    with st.sidebar:
        st.markdown("##  Veille AOs")

        page = st.radio(
            "Menu",
            [" Appels d'offres", " Récupération des docs"],
            label_visibility="collapsed"
        )

        st.markdown("---")


    if page == " Récupération des docs":
        page_recuperation_docs()
        return

    if df.empty:
            st.warning("Base vide. Lance les scrapers d'abord.")
    else:
            # Stats
            st.markdown(f"**{len(df)}** appels d'offres")
            st.markdown(f"**{df['source'].nunique()}** source(s)")
            st.markdown("")

            st.markdown("###  Filtrer par sujet")

            sujets_raw = df["sujet_ao"].dropna().unique().tolist()
            sujets     = sorted([s for s in sujets_raw if s.strip()])

            if sujets:
                sujets_selec = st.multiselect(
                    "Sujet(s)",
                    options=sujets,
                    default=[],
                    placeholder="Tous les sujets",
                    label_visibility="collapsed",
                )
            else:
                sujets_selec = []

            st.markdown("")

            st.markdown("###  Sources")
            sources_dispo = sorted(df["source"].dropna().unique().tolist())
            sources_selec = []
            for src in sources_dispo:
                label = SOURCE_LABELS.get(src, src)
                count = len(df[df["source"] == src])
                if st.checkbox(f"{label} ({count})", value=True, key=f"src_{src}"):
                    sources_selec.append(src)

            st.markdown("")

            st.markdown("###  Recherche")
            recherche = st.text_input(
                "Mot-clé dans le titre",
                placeholder="Ex: formation, conseil…",
                label_visibility="collapsed",
            )


    if df.empty:
        st.markdown("""
        <div class="empty-state">
            <h3>Aucune donnée disponible</h3>
            <p>Lance <code>python run_scrapers.py</code> pour alimenter la base.</p>
        </div>
        """, unsafe_allow_html=True)
        return

    df_filtered = df.copy()

    if sources_selec:
        df_filtered = df_filtered[df_filtered["source"].isin(sources_selec)]

    if sujets_selec:
        df_filtered = df_filtered[df_filtered["sujet_ao"].isin(sujets_selec)]

    if recherche.strip():
        mask = df_filtered["titre"].str.contains(recherche, case=False, na=False)
        df_filtered = df_filtered[mask]

    n_total   = len(df_filtered)
    n_urgents = len(df_filtered[df_filtered["date_limite"].apply(
        lambda d: jours_restants(d) is not None and 0 <= jours_restants(d) <= 7
    )])
    n_sources = df_filtered["source"].nunique()

    st.markdown(f"""
    <div class="stats-bar">
        <div class="stat-pill"><span>{n_total}</span> AO affiché(s)</div>
        <div class="stat-pill"><span>{n_sources}</span> source(s)</div>
        <div class="stat-pill">⚠ <span>{n_urgents}</span> urgent(s) (&lt; 7j)</div>
    </div>
    """, unsafe_allow_html=True)

    if n_total == 0:
        st.markdown("""
        <div class="empty-state">
            <h3>Aucun résultat</h3>
            <p>Modifie les filtres pour afficher des AOs.</p>
        </div>
        """, unsafe_allow_html=True)
        return

    for source in sorted(df_filtered["source"].unique()):
        label = SOURCE_LABELS.get(source, source)
        count = len(df_filtered[df_filtered["source"] == source])

        st.markdown(
            f'<div class="source-sep">{label} · {count} AO(s)</div>',
            unsafe_allow_html=True
        )

        df_source = df_filtered[df_filtered["source"] == source]
        for idx, row in df_source.iterrows():
            render_ao_card(row, idx)

    if st.button(" Actualiser les données"):
        st.cache_data.clear()
        st.rerun()


if __name__ == "__main__":
    main()