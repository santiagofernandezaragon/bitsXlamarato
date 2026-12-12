# bitsXlaMarató 2026: repte ELA

**Monitoratge de l'ELA des de casa.** Una gravació de veu amb el mòbil estima l'afectació
bulbar. Amb l'ALSFRS-R calculem l'estadi (King's / MiToS) i el risc de necessitar
gastrostomia (PEG) o ventilació no invasiva (VNI) en els propers 6–12 mesos.

| Mòdul | Dataset | Sortida |
|---|---|---|
| Clínic | PRO-ACT (més de 8.600 pacients, longitudinal) | Estadi King's/MiToS, ΔFS, risc de PEG/VNI/mort |
| Veu | VOC-ALS (153 persones, 1.224 àudios) | Severitat de la parla (ALSFRS-R ítem 1, controls sans = 5) |
| App | — | Demo Streamlit que ho integra |

## Posada en marxa

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .          # fa importable el paquet `ela`
pytest                    # estadiatge + pipelines de cap a cap
streamlit run app/streamlit_app.py
```

## Pipelines clínics (PRO-ACT)

```bash
python scripts/run_pipelines.py --synthetic   # sense dades reals: genera PRO-ACT sintètic i ho executa tot
python scripts/run_pipelines.py               # amb les dades netejades de data/proact_processed/
python scripts/run_pipelines.py --processed DIR   # dades ja netejades (subjects.csv i visits_long.csv)
python scripts/run_pipelines.py --events peg --horizons 6 --no-survival
```

- **Risc**: tindrà la fita (PEG, VNI o mort) en els propers 6 o 12 mesos des de la primera visita?
  Es compara una regressió logística (model base) amb XGBoost en CV per pacient. Treu AUC amb IC
  bootstrap, Brier, corba de calibratge, SHAP i coeficients.
  Sortides: `reports/<font>/<fita>_<H>m/` i `models/<font>/`.
- **Supervivència**: Kaplan-Meier per lloc d'inici (amb log-rank) i Cox amb C-index en CV i hazard ratios.
  Sortides: `reports/<font>/survival_<fita>/`.
- **Fites** (`features.py`):
  - PEG: primera visita amb l'ítem 5b
  - VNI: primera visita amb l'ítem 12 <4
  - mort: segons DeathData

  PEG i VNI es detecten a la visita on apareixen, així que el moment real queda entre aquesta visita i l'anterior.
- **Mort abans de la PEG o la VNI** (risc competitiu):
  - Risc a H mesos: si el pacient mor dins la finestra sense la fita, compta com a **0 conegut**, sempre
    que la mort sigui com a molt `GRACE_MONTHS` (3) mesos després de l'última visita. Si és més tard,
    no sabem què va passar entremig i el pacient queda exclòs. És la mateixa regla que al model
    dinàmic (`evaluation.horizon_labels`).
  - Supervivència (Kaplan-Meier i Cox): la mort es tracta com a censura, una simplificació que
    sobreestima el risc. Per a la incidència acumulada, vegeu `competing.py`.

⚠ Els resultats sobre dades `--synthetic` serveixen per provar el codi. **No tenen cap valor clínic.**

## Prioritats 1 i 2: predicció dinàmica i riscos competitius

```bash
python scripts/run_dynamic.py --synthetic     # o sense --synthetic amb PRO-ACT real
```

- **Predicció dinàmica** (`dynamic.py`). Cada visita és un landmark. Les característiques són l'estat
  a la visita més la història fins aleshores (pendent des de la 1a visita, canvi recent, nº de visites).
  El target és "la fita arriba en H mesos?".
  - Si el pacient **mor dins la finestra sense la fita, compta com a 0 conegut**. Així la probabilitat
    és la incidència acumulada i no se sobreestima.
  - Els pesos fan que cada pacient compti igual.
  - Informe: AUC per nº de visita (milloren les prediccions amb més visites?), calibratge i
    trajectòria de risc de pacients d'exemple.
- **Riscos competitius** (`competing.py`):
  - Incidència acumulada d'Aalen-Johansen del **primer** desenllaç (PEG, VNI o mort), en total i
    per inici bulbar o espinal.
  - Model multiclasse dinàmic: a cada visita, P(PEG primer / VNI primer / mort primer / cap) en H mesos.
  - Mètrica clau del repte: entre els que tenen PEG o VNI, AUC per a "la VNI arriba abans que la PEG".
- **Mort i visites**: PEG i VNI només es veuen a les visites. Si la mort arriba més de
  `GRACE_MONTHS` (3) mesos després de l'última visita, no sabem què va passar entremig, i
  el cas es tracta com a censurat i no com a "mort primer".
- **FVC, pes i IMC** (prioritat 3, `proact.add_measurements`): si hi ha els fitxers FVC i VITALSIGNS,
  cada visita rep la mesura més recent **anterior o del mateix dia** (mai posterior; com a molt
  92 dies abans). `fvc_pct` = millor dels 3 intents en % del teòric; `weight_change_pct` = % de canvi
  respecte al primer pes registrat; `bmi` amb la primera alçada. Entren automàticament als models,
  amb el seu pendent i canvi recent als dinàmics. Els dies de la mesura feta servir queden a
  `fvc_pct_days` i `weight_kg_days` per poder-ho auditar.

## Dades netejades

`proact.build_visits` detecta sol si una carpeta té les sortides de `src/cleaning` (`visits_long.csv` i
`subjects.csv`) o els CSV originals. Tots els scripts busquen per defecte a `data/proact_processed/`;
`--data-dir DIR` ho canvia. A `run_pipelines.py` i `run_dynamic.py`, `--processed DIR` fa el mateix però desa
a una font a part, `proact_clean` (`reports/proact_clean/`, `models/proact_clean/`, amb historial propi).

- **Data de la gastrostomia**: 5b respost I 5a buit, o esdeveniment advers. Algun assaig omple totes dues
  caselles a tothom, i comptar-ho com a PEG donava un terç de falsos positius entre les PEG per 5b a
  6 mesos. Si hi ha l'ALSFRS original a `datasets/`, la data en surt directament; si no, de `gast_time`.
- **Fuita de l'ítem 5**: els models de PEG i de "què arriba primer" no fan servir l'ítem 5 ni res que
  en depengui (`fine_motor_wo_q5`, `alsfrs_wo_peg` i `alsfrs_wo_both` el descompten).
- **Mesures**: FVC, pes i la resta són l'última mesura **anterior** o del mateix dia (com a molt 92 dies
  abans). `fvc_pct_days` i `weight_kg_days` en guarden el dia real.
- **Gastrostomia després de l'última visita** (esdeveniment advers): compta com a PEG si passa com a
  molt `GRACE_MONTHS` (3) mesos després, com la mort.
- **Dades antigues**: si el carregador avisa que són de la "versió antiga", torneu-les a generar.
  Aquella versió podia agafar mesures posteriors i deixava sense desenllaç els pacients que no surten
  a DEATHDATA:

  ```bash
  python scripts/clean_proact.py --src DIR_AMB_F_PROACT_CSV --out DIR_NOU
  ```
- **Valors que falten**: l'XGBoost rep les dades imputades amb la mediana de cada fold, com la logística
  (`--no-impute-all` ho desactiva, per comparar). Sense això aprenia de quines variables falten, cosa que pot identificar l'assaig. `diagnostic_delay_months`
  només s'usa per a la mort. `python scripts/check_missing.py --processed DIR` mostra, en recomptes
  agregats, com es relacionen els buits amb la PEG i amb `gast_source`.
- El carregador imprimeix recomptes agregats. Mireu-los abans d'interpretar els resultats.

## Historial d'experiments

```bash
python scripts/run_pipelines.py --label "mort com a risc competitiu"
python scripts/run_dynamic.py --label "afegeix FVC"
python scripts/compare_runs.py --last 5                  # --synthetic per a les dades sintètiques
python scripts/compare_runs.py --metric brier n
python scripts/compare_runs.py --source proact_clean          # dades netejades
python scripts/compare_runs.py --source proact proact_clean   # totes dues fonts en una taula
```

Cada execució afegeix una línia a `reports/<font>/history.jsonl` amb la data, el commit, l'etiqueta i
les mètriques **agregades** de cada model (res per pacient). `compare_runs.py` mostra una fila per
execució i la diferència amb l'anterior que té la mateixa mètrica. Un `*` avisa que ha canviat la n o
la prevalença: llavors la diferència no es deu només al model. Mireu també l'IC de l'AUC (és a
l'historial) abans de donar per bona una millora petita. `reports/proact/` i
`reports/proact_clean/` són al `.gitignore`, així que l'historial és local.

## Dades (MAI al git)

- **PRO-ACT**: cal registrar-se a https://ncri1.partners.org/proact i demanar la còpia a l'organització.
  Deixeu els CSV a `data/raw/proact/`.
- **VOC-ALS**: cal registrar-se a https://www.synapse.org/Synapse:syn53009474/wiki/624730 i baixar
  `VOC-ALS.xlsx` i els àudios a `data/raw/voc_als/`.

Les veus permeten identificar les persones i les dues bases tenen llicència d'ús restringida.
El `.gitignore` ja exclou `data/`, `*.csv`, `*.xlsx` i `*.wav`. **No ho forceu amb `git add -f`.**

## Estructura

```
src/ela/
  config.py       rutes
  alsfrs.py       ítems canònics, subescales, total, ΔFS, pendent per pacient
  staging.py      King's i MiToS des de l'ALSFRS-R + temps fins a fita
  proact.py       càrrega i harmonització de PRO-ACT  (⚠ verificar noms de columnes)
  api.py          predicció per a l'app (Contracte B): probabilitats, semàfor i variables clau
  benchmark.py    comparació de models (naïf, Lizio, dinàmics) amb els mateixos folds
  metrics.py      AUC, calibratge, Brier i corbes de decisió, amb bootstrap per pacient
  validation.py   validació interna-externa i sensibilitat de les etiquetes
  voc_als.py      metadades i índex d'àudios de VOC-ALS (⚠ verificar noms)
  voice.py        característiques acústiques: jitter, shimmer, HNR, F0, ritme /pa-ta-ka/, eGeMAPS
  evaluation.py   CV agrupada per pacient, dataset landmark amb horitzó, IC bootstrap
  features.py     visites -> característiques basals + temps de les fites (PEG, VNI, mort)
  risk.py         risc binari a H mesos: logística vs XGBoost, calibratge, SHAP
  survival.py     Kaplan-Meier + Cox (C-index en CV, hazard ratios)
  synthetic.py    generador de dades sintètiques amb format PRO-ACT (per provar el codi)
  dynamic.py      prioritat 1: predicció actualitzada a cada visita (landmarking)
  competing.py    prioritat 2: PEG vs VNI vs mort (Aalen-Johansen + model multiclasse dinàmic)
  history.py      historial d'experiments (mètriques agregades per execució) i comparació
scripts/run_pipelines.py
scripts/run_dynamic.py
scripts/compare_runs.py
scripts/check_missing.py
scripts/run_benchmark.py
scripts/run_validation.py
scripts/extract_voice_features.py
app/streamlit_app.py
notebooks/        EDA i experiments (nom: NN_autor_tema.ipynb)
tests/
```

## Definicions d'estadiatge (vegeu `src/ela/staging.py`)

- **MiToS** (Chiò 2015, Taula 1). Dominis perduts:
  - moviment: ítem 8 ≤1 o ítem 6 ≤1
  - deglució: ítem 3 ≤1
  - comunicació: ítem 1 ≤1 **i** ítem 4 ≤1
  - respiració: ítem 10 ≤1 o ítem 12 ≤2

  L'estadi és el nombre de dominis perduts; 5 = mort.
- **King's** (Roche 2012), estimat des de l'ALSFRS-R segons Balendra 2014:
  - regions: bulbar (algun dels ítems 1–3 <4), extremitat superior (ítem 4 o 5 <4),
    extremitat inferior (ítem 8 <4)
  - 4A: gastrostomia (s'ha respost l'ítem 5b)
  - 4B: ítem 10 = 0 o ítem 12 <4

## Regles de modelatge

1. Particions **per pacient** (`evaluation.group_folds`). VOC-ALS té unes 8 gravacions per persona.
2. Les característiques només poden fer servir dades **fins a la visita de referència** (`landmark_dataset`).
3. Comenceu amb un model base (regressió logística o Cox) abans d'XGBoost.
4. Reporteu AUC o C-index **amb IC**, calibratge i SHAP.

## Pla de la hackathon

| Fase | Hores | Objectiu |
|---|---|---|
| 0 | 0–2 | Enunciat, mentor clínic, rols, dades descarregades |
| 1 | 2–8 | Neteja, estadiatge automàtic, EDA (trajectòries per inici bulbar/espinal) |
| 2 | 8–20 | Risc de PEG/VNI a 6/12 mesos, supervivència, model de veu |
| 3 | 16–28 | App integrada: estadi + risc + veu + SHAP |
| 4 | últimes 4–6 | Pitch: problema → demo → resultats → límits → pròxims passos |

**Rols**: (1) PRO-ACT i models clínics · (2) VOC-ALS i veu · (3) App i visualització · (4) Clínica, validació i pitch.

## Referències (carpeta del Drive del repte)
ALSFRS-R (Shefner 2024) · King's (Roche 2012) · MiToS (Chiò 2015) · PRO-ACT (Zach 2015) ·
Chiò 2009 (factors pronòstics) · Caravaca Puchades 2025 i McFarlane 2025 (PRECISION-ALS) ·
Lizio 2026 (PEG a 6 mesos) · EAN 2024 (guia clínica) · VOC-ALS (Dubbioso 2024, *Sci Data*).
