# Pla de treball en 3 persones

Repartiment pensat perquè tres persones treballin alhora amb poca dependència mútua.
Parteix de l'estat actual del repositori (pipelines, predicció dinàmica i riscos competitius
ja fets amb dades sintètiques) i de les prioritats d'`instruccions.txt`.

## Principi de funcionament

1. **Cada persona és propietària d'uns fitxers.** Només ella els edita; si cal un canvi en un
   fitxer d'una altra persona, es demana. Així evitem conflictes de merge.
2. **Dos contractes fixen la relació entre parts** (vegeu més avall). Mentre el contracte no
   canviï, cadascú pot avançar sol.
3. **Tothom pot començar ja amb `--synthetic`**: el generador produeix el mateix format que les
   dades reals, de manera que P2 i P3 no han d'esperar P1.
4. **Una branca per persona** (`p1-dades`, `p2-models`, `p3-app`), merge a `main` als punts de
   sincronització. `pytest` ha de passar abans de cada merge.

## Persona 1 · Dades, etiquetes i biaixos

**Objectiu:** que la taula de visites real sigui correcta, completa i documentada.

Fitxers propis: `src/ela/proact.py`, `src/ela/features.py` (part de càrrega i etiquetes),
`src/ela/synthetic.py`, `src/ela/voc_als.py`, `src/ela/voice.py`, `scripts/extract_voice_features.py`,
`notebooks/01_*`, `tests/test_staging.py`, `tests/test_voc_als.py`.

Tasques, per ordre:
1. **Verificar els noms de columnes** de `proact.py` contra els diccionaris reals de PRO-ACT
   (només tocar els `COLMAP_*`).
2. **Prioritat 3 de l'equip: carregar FVC, pes i IMC.** Afegir carregadors de FVC (% predit =
   Subject Liters / Subject Normal × 100), SVC i Vital Signs (pes, alçada), unir-los a cada visita
   amb la mesura més propera **anterior** (mai posterior) i omplir `fvc_pct`, `weight_change_pct`
   i `bmi`. Els models ja les fan servir automàticament.
3. **Diagrama de flux de la cohort:** quants pacients hi ha, quants tenen ALSFRS-R (no l'antiga),
   quants arriben a PEG, a VNI i a mort durant el seguiment, quants entren ja amb sonda o VNI.
4. **Anàlisis de sensibilitat de les etiquetes:** PEG amb ítem 3 ≤ 1 o 5b vs només 5b; quants
   casos de PEG i VNI a la mateixa visita.
5. **EDA de biaixos** (per al pitch): trajectòries per inici bulbar/espinal, distribució del temps
   des de l'inici de símptomes fins a l'entrada (truncament per l'esquerra), abandonaments.
6. **Opcional, si queda temps:** línia de veu amb VOC-ALS (característiques acústiques → ítem 1).

Lliura: **Contracte A** amb dades reals + notebook d'EDA + xifres per a la diapositiva de dades.

## Persona 2 · Models i validació

**Objectiu:** predicció dinàmica fiable de PEG, VNI i "què arriba primer", ben validada.

Fitxers propis: `src/ela/dynamic.py`, `src/ela/competing.py`, `src/ela/risk.py`,
`src/ela/survival.py`, `src/ela/evaluation.py`, `scripts/run_*.py`, `src/ela/api.py` (nou),
`notebooks/02_*`, `tests/test_dynamic_competing.py`, `tests/test_pipelines.py`.

Tasques, per ordre:
1. **Línia base de Lizio 2026:** PEG a 6 mesos amb edat, subescala bulbar sense l'ítem 3 i
   capacitat vital (quan P1 aporti `fvc_pct`). És la referència contra la qual comparar.
2. **Entrada retardada:** el temps es compta des de l'inici de símptomes, però els pacients
   només estan en risc des de l'entrada a l'assaig. Afegir-ho als models de supervivència
   (`entry_col` a lifelines) i comprovar quant canvien els resultats.
3. **Avaluació completa per horitzó (3, 6, 12 mesos):** AUC dependent del temps, **calibratge**,
   Brier i corbes de decisió. Validació interna-externa deixant fora l'inici bulbar o l'espinal.
4. **Comprovar fuites:** si algun AUC o índex C passa de ~0,95, buscar-ne la causa.
5. **Escriure `src/ela/api.py`** (Contracte B): funció única que l'app pot cridar.
6. **Opcional:** model multiestat o models mixtos per a la trajectòria de l'FVC i la bulbar.

Lliura: **Contracte B** + taula de resultats (amb IC) i figures de calibratge per al pitch.

## Persona 3 · App, visualització i pitch

**Objectiu:** que el neuròleg, el pacient i la família entenguin la predicció.

Fitxers propis: `app/`, `reports/figures/` (les del pitch), la presentació, `README.md`.

Tasques, per ordre:
1. **Muntar l'app contra un stub del Contracte B** (dades sintètiques) mentre P2 acaba els models.
2. **Vista neuròleg:** evolució de les 4 subescales, FVC i pes amb els llindars marcats; risc de
   PEG, VNI i mort a cada visita; **semàfor de la finestra de gastrostomia** segons
   P(VNI abans que PEG) i FVC actual; com canvia la predicció visita a visita.
3. **Vista pacient i família:** llenguatge planer, pictogrames ("de 100 persones com tu…"),
   recordatori que no voler gastrostomia és una opció legítima.
4. **Formulari de nova visita** que recalcula la predicció.
5. **Pitch:** problema → demo → resultats → limitacions → propers passos, responent les
   **sis preguntes** de la xerrada (temps zero, qui falta, censura i riscos competitius,
   necessitat o decisió, partició per pacient, calibratge i validesa fora de PRO-ACT).
   Recull les xifres de P1 i els resultats de P2.

## Contractes entre parts

### Contracte A · taula de visites (P1 → P2, P3)

Sortida de `features.prepare_visits(proact.build_visits(...))`: una fila per pacient i visita.

| Columna | Tipus | Notes |
|---|---|---|
| `subject_id` | str/int | |
| `months_from_onset` | float | temps de la visita des de l'inici de símptomes |
| `days` | float | ja existeix: dies des de l'inici de l'assaig. `days / 30.44` dona el temps des de l'entrada (per a l'entrada retardada) |
| `q1_speech` … `q12_resp_insufficiency`, `q5_cutting`, `gastrostomy`, `is_alsfrs_r` | float, bool | ítems ALSFRS-R; subescales i variables `*_wo_*` ja calculades |
| `age`, `sex_male`, `bulbar_onset`, `diagnostic_delay_months` | | basals |
| `fvc_pct`, `weight_change_pct`, `bmi` | float, NaN si falta | **noves** (prioritat 3) |
| `died`, `death_months_from_onset` | bool, float | |

`synthetic.py` ha de generar sempre aquestes mateixes columnes. Qualsevol canvi de columna
s'avisa al grup abans de fer merge.

### Contracte B · API de predicció (P2 → P3)

```python
# src/ela/api.py
def predict_patient(visits: pd.DataFrame, horizon: float = 6) -> pd.DataFrame:
    # Per defecte 6 mesos (abans 12): discrimina millor fora de mostra. horizon=12 segueix disponible.
    """visits: les visites d'UN pacient (Contracte A).
    Retorna una fila per visita amb:
      months_from_onset,
      p_peg, p_niv, p_death,        # probabilitat que cada desenllaç arribi primer en H mesos
      p_niv_before_peg,             # P(VNI abans que PEG)
      window,                       # 'oberta' | 'tancant-se' | 'risc elevat'
      top_features                  # list[str]: les 3 variables que més pesen
    """
```

P2 escriu primer una versió stub (valors constants) perquè P3 pugui començar de seguida, i la
substitueix pels models reals sense canviar la signatura.

## Punts de sincronització

| Quan | Què |
|---|---|
| Ara (15 min) | Repartiment, creació de branques, acordar el Contracte A i B tal com són aquí |
| Migdia d'avui | P2 publica el stub de l'API; P1 confirma columnes reals de PRO-ACT |
| Vespre d'avui | Merge 1: P1 amb FVC/pes, P2 amb línia base i API real, P3 amb vista neuròleg |
| Demà al matí | Merge 2: resultats definitius amb dades reals; congelar models |
| Demà, últimes hores | Només app i pitch; cap canvi de model |

## Avisos

- **Llicència i acord d'IA de PRO-ACT:** les dades no es poden redistribuir i l'acord del 2026
  prohibeix fer-hi servir eines d'IA públiques. Els CSV de `datasets/` estan pujats al
  repositori via Git LFS, en contra del que diu el `README.md` i el `.gitignore`. Cal decidir-ho
  en equip (repositori privat no vol dir que estigui permès).
- **Entorn:** `lifelines` necessita compilar `autograd-gamma`; si `pip install` falla, instal·lar
  `wheel` i `setuptools` actualitzats o fer servir conda.
