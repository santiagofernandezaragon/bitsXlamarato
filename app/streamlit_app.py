"""Demo: estadiatge ELA a partir de l'ALSFRS-R.

Executar:  streamlit run app/streamlit_app.py

TODO (durant la hackathon):
  - Pestanya "Risc": carregar el model de PEG/VNI de models/ i mostrar probabilitat + SHAP.
  - Pestanya "Veu": pujar una gravació -> parla estimada -> omple l'ítem 1.
  - Gràfic de trajectòria prevista de l'ALSFRS-R amb interval d'incertesa.
"""
import pandas as pd
import streamlit as st

from ela.alsfrs import ITEMS, SUBSCORES, add_scores
from ela.staging import add_stages

LABELS = {
    "q1_speech": "1. Parla", "q2_salivation": "2. Salivació", "q3_swallowing": "3. Deglució",
    "q4_handwriting": "4. Escriptura", "q5_cutting": "5. Tallar menjar", "q6_dressing": "6. Vestir-se i higiene",
    "q7_turning": "7. Girar-se al llit", "q8_walking": "8. Caminar", "q9_stairs": "9. Pujar escales",
    "q10_dyspnea": "10. Dispnea", "q11_orthopnea": "11. Ortopnea", "q12_resp_insufficiency": "12. Insuficiència respiratòria",
}

st.set_page_config(page_title="ELA · estadiatge", layout="wide")
st.title("Estadiatge de l'ELA a partir de l'ALSFRS-R")
st.caption("Prototip de la bitsXlaMarató 2026. No és una eina clínica validada.")

with st.sidebar:
    st.header("ALSFRS-R")
    values = {}
    for group, cols in SUBSCORES.items():
        st.subheader(group.replace("_", " ").capitalize())
        for c in cols:
            values[c] = st.slider(LABELS[c], 0, 4, 4)
    gastro = st.checkbox("Té gastrostomia (ítem 5b)")
    months = st.number_input("Mesos des de l'inici de símptomes", min_value=0.0, value=12.0, step=1.0)

row = pd.DataFrame([{**values, "gastrostomy": gastro}])
row = add_stages(add_scores(row))
r = row.iloc[0]

c1, c2, c3, c4 = st.columns(4)
c1.metric("ALSFRS-R total", f"{int(r['alsfrs_r_total'])} / 48")
c2.metric("Estadi King's", str(r["kings_stage"]))
c3.metric("Estadi MiToS", str(r["mitos_stage"]))
if months > 0:
    c4.metric("ΔFS (punts/mes)", f"{(48 - r['alsfrs_r_total']) / months:.2f}")

left, right = st.columns(2)
with left:
    st.subheader("King's: regions afectades")
    st.table(pd.DataFrame({
        "Regió": ["Bulbar", "Extremitat superior", "Extremitat inferior"],
        "Afectada": [bool(r["kings_bulbar"]), bool(r["kings_upper_limb"]), bool(r["kings_lower_limb"])],
    }))
with right:
    st.subheader("MiToS: dominis perduts")
    st.table(pd.DataFrame({
        "Domini": ["Moviment", "Deglució", "Comunicació", "Respiració"],
        "Perdut": [bool(r["mitos_movement"]), bool(r["mitos_swallowing"]),
                   bool(r["mitos_communication"]), bool(r["mitos_breathing"])],
    }))

st.subheader("Subescales")
st.bar_chart(pd.Series({k: r[f"{k}_subscore"] for k in SUBSCORES}, name="punts (0-12)"))
