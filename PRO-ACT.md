# PRO-ACT a fons: què és, què conté i com l'usarem al repte

## Pregunta

Què és exactament la base de dades PRO-ACT, quins datasets conté, quina informació dóna cada un, com s'hi accedeix i com la mapem al nostre repte de predir el moment de la gastrostomia i de la VNI en l'ELA?

## Resum executiu

1. **PRO-ACT és una base de dades oberta d'assaigs clínics d'ELA** (Pooled Resource Open-Access ALS Clinical Trials Database), creada per Prize4Life, el Northeast ALS Consortium (NEALS) i el Neurological Clinical Research Institute del Massachusetts General Hospital. Actualment agrupa **13.717 subjectes anonimitzats de 44 assaigs de fase II/III** amb més de **18,8 milions de valors longitudinales** ([pàgina principal](https://ncri1.partners.org/ProACT)).
2. **L'accés és gratuït però regulat**: cal registrar-se, acceptar els termes d'ús i, des de 2026, també un acord específic sobre ús d'IA (només eines empresarials segures, res d'eines públiques) ([formulari de registre](https://ncri1.partners.org/ProACT/Account/Register)). Un cop registrat es descarreguen fitxers per tipus de dada ([Data Sets](https://ncri1.partners.org/proact/data/index)).
3. **Estructura**: cada fitxer té un `SubjectID` comú entre fitxers, i el temps es dóna com a **delta en dies des de l'inici de l'assaig** (els deltes negatius són esdeveniments previs al reclutament, p. ex. onset i diagnòstic). No hi ha dates de calendari ([How to Use PRO-ACT](https://ncri1.partners.org/ProACT/Home/HowToUse)).
4. **Fitxers clau per al nostre repte**: ALSFRS(R) (9.751 subjectes, 85.096 registres), FVC (capacitat vital forçada), SVC, Vital Signs (pes, alçada), Laboratori, Demografia, Subject ALS History, Treatment Group, Mortality/Death Report, El Escorial, Riluzole, i nous: Handgrip Strength i dades de neurofilaments.
5. **Del ALSFRS(R) hem de derivar nosaltres els esdeveniments**: la gastrostomia es detecta amb l'ítem 3 (swallowing) ≤ 1 i el pas de l'ítem 5a (cutting sense gastrostomia) al 5b (amb gastrostomia); la VNI amb l'ítem 12 (respiratory insufficiency) ≤ 3. PRO-ACT **no inclou dates directes de gastrostomia ni de VNI**.
6. **FVC ve donat com a Subject Liters i Subject Normal**: el percentatge del previst es calcula com Subject Liters / Subject Normal × 100, i és el que compararem amb el llindar del 50% per a la VNI.
7. **El repte DREAM original (2015)** va usar un subconjunt de 1.822 pacients de PRO-ACT amb fitxers training (918) / leaderboard (279) / validation (625), i va definir com calcular el pendent de l'ALSFRS-R entre mesos 3 i 12 ([guia del repte](https://ncri1.partners.org/ProACT/Home/ALSPrize)) — és la nostra plantilla per definir mètriques i particions.

## Metodologia

Cerca iterativa sobre fonts públiques: web general i notícies, obrint les fonts primàries (site oficial de PRO-ACT, article de disseny a Neurology, repositoris GitHub amb codi de càrrega de PRO-ACT). No s'ha pogut obrir l'article de Neurology directament (bloqueja l'accés automatitzat), però s'ha contrastat amb resums indexats (PubMed, Semantic Scholar).

## Resultats

### 1. Què és PRO-ACT i qui hi ha darrere

- Base de dades oberta creada per **Prize4Life**, el **Northeast ALS Consortium (NEALS)** i el **Neurological Clinical Research Institute (NCRI) del Massachusetts General Hospital**, amb dades donades per 20 institucions i empreses (Alexion, Amylyx, Biogen historically, Cytokinetics, Novartis, Sanofi, Teva, The ALS Association, etc.) ([pàgina principal](https://ncri1.partners.org/ProACT)).
- Conté dades **plenament anonimitzades** seguint convencions HIPAA: s'eliminen inicials, dates, identificadors de centre i assaig; cada subjecte té un `SubjectID` aleatori nou ([How to Use](https://ncri1.partners.org/ProACT/Home/HowToUse)).
- Versió actual: **13.717 subjectes, 44 assaigs fase II/III** (braços actiu i placebo), 18.821.490 valors. Versió 2014 (article de disseny): 16 assaigs + 1 observacional, 8.635+ pacients ([Atassi et al., Neurology 2014](https://www.neurology.org/doi/10.1212/WNL.0000000000000951)).
- Tots els fàrmacs testats van resultar **no superiors al placebo**, de manera que la base serveix com a recurs sense biaix de tractament efectiu.
- Estadístiques d'ús (desembre 2026): ~3.442 usuaris registrats, 88 països, ~25.446 descàrregues.

### 2. Com s'hi accedeix (passos pràctics)

1. Anar al [formulari de registre](https://ncri1.partners.org/ProACT/Account/Register) i omplir la sol·licitud d'accés.
2. Acceptar: (a) els **Terms and Conditions** (no identificació de subjectes, no difusió, no venda, no compartir credencials) i (b) l'**acord d'ús d'IA** vigent el 2026: prohibició d'usar eines d'IA públiques (chatbots, assistents de codi públics) sobre el dataset; només eines empresarials segures ([registre](https://ncri1.partners.org/ProACT/Account/Register)).
3. Un cop aprovat el login, descarregar els fitxers des de [Data Sets](https://ncri1.partners.org/proact/data/index) (cal estar registrat; la pàgina mostra només el recompte públic). Cada formulari ve amb el seu **data dictionary** (fitxers `PROACT_..._Dictionary.csv`) que explica cada columna.
4. Format: fitxers tabulars (xlsx/csv), un per tipus de dada, amb `SubjectID` com a clau comuna.

### 3. Estructura general: SubjectID + Delta

- Cada registre pertany a un `SubjectID` i té un **delta en dies des del dia 0 de l'assaig** (visita de screening). Delta negatiu = abans de l'inici de l'assaig.
- **Onset Delta** = dies entre l'inici dels símptomes i l'inici de l'assaig (sempre negatiu); **Diagnosis Delta** = dies entre el diagnòstic i l'inici de l'assaig (sempre negatiu). La diferència és el retard diagnòstic ([How to Use](https://ncri1.partners.org/ProACT/Home/HowToUse)).
- Important per a nosaltres: **no hi ha dates de calendari ni de centre ni de país**, de manera que no podem fer validació temporal externa per període; sí que podem fer particions per assaig (desconegut) o aleatòries per subjecte.

### 4. Els datasets disponibles i què contenen

Recompte actual a la [pàgina Data Sets](https://ncri1.partners.org/proact/data/index) (fila = formulari; valors aproximats):

| Formulari | Subjectes | Registres | Valors | Què és |
|---|---|---|---|---|
| Laboratori (labs) | 13.717 | 4.037.813 | 18.821.490 | Analítiques longitudinals: Test Name, Test Result, Test Unit, Laboratory Delta |
| ALSFRS(R) | 9.751 | 85.096 | 1.148.680 | Ítems individuals + total, amb ALSFRS-Delta |
| Adverse Events | 10.287 | 85.191 | 853.355 | Esdeveniments adversos |
| Vital Signs | 10.214 | 152.145 | 620.197 | PA, pols, temperatura, **pes i alçada** (en g/kg/lb i cm/in), FR |
| FVC | 9.428 | 50.259 | 205.608 | Capacitat vital forçada |
| SVC | 1.991 | 234.032 | 2.061.477 | Capacitat vital lenta |
| Concomitant Medications | 11.950 | 91.056 | 943.338 | Medicació concomitant |
| Mortality / Death Report | 12.233 | 14.898 | 50.016 | Subject Died + Death Days (dies des de l'inici de l'assaig) |
| Demographics | 13.717 | 13.717 | 56.866 | Edat, sexe, raça, ètnia, edat d'inici |
| Subject ALS History | 5.430 | 5.430 | 10.062 | Símptomes, localització, **lloc d'inici (Limb/Bulbar/Other/Spine)**, Onset Delta, Diagnosis Delta |
| Family History | 5.504 | 5.509 | 9.377 | Antecedents familiars d'ELA |
| Treatment Group | 9.994 | 11.675 | 22.361 | Braç: actiu vs placebo + Treatment Group Delta |
| El Escorial | 12.036 | 12.036 | 20.191 | Criteris diagnòstics El Escorial |
| Riluzole use | 11.051 | 11.216 | 22.361 | Ús de riluzol |
| Muscle Strength | 5.054 | 34.411 | 166.996 | Tests de força muscular |
| Handgrip Strength | 1.529 | 19.747 | 178.215 | Força de mà (nou) |
| Neurofilaments | 916 | 4.150 | 20.750 | NfL/pNfH (nou, mostres petites) |

### 5. Els tres fitxers que més ens interessen

**ALSFRS(R)** ([How to Use](https://ncri1.partners.org/ProACT/Home/HowToUse)):
- 12 ítems de 0 a 4 (màx 48): Speech, Salivation, **Swallowing (Q3)**, Handwriting, **Cutting without/with Gastrostomy (Q5a/Q5b)**, Dressing & Hygiene, Turning in Bed, Walking, Climbing Stairs, Dyspnea (Q10a), Orthopnea (Q10b), **Respiratory Insufficiency (Q12)**. A l'ALSFRS antic (10 ítems, màx 40) l'ítem 10 és "breathing".
- Hi ha pacients amb ALSFRS i d'altres amb ALSFRS-R; el total ve com a `ALSFRS Total` / `ALSFRS-R Total`, i el temps com a `ALSFRS-Delta` (en dies des de l'inici de l'assaig, igual per a ambdues escales).
- **Q5a i Q5b són mútuament excloents**: un pacient amb gastrostomia respon Q5b (no ha de tallar el menjar) i no Q5a. El **salt de Q5a a Q5b és la senyal més neta de col·locació de sonda**, reforçada per Q3 ≤ 1.
- Q12 ≤ 3 indica ús de ventilació (BiPAP); 0 = ventilació invasiva (traqueostomia).
- Les visites són aproximadament mensuals; hi ha ~1 valor d'ALSFRS-R perdut per mes de mitjana. Si falta un ítem però hi ha valors abans i després, s'ha imputat (per això hi ha valors no enters com 1.5).
- **Estructura típica del CSV** (vista en exemples públics): `subject_id, delta_frs, Q1_Speech, Q2_Salivation, Q3_Swallowing, Q4_Handwriting, Q5a/Q5b..., Q10a, Q10b, Q10c, Q11, Q12, ALSFRS_R_Total, Mode_of_Administration, ALSFRS_Responded_By`.

**FVC (Forced Vital Capacity)**: `Subject Liters`, `Subject Normal` (valor esperat per sexe/edat/alçada), unitats i `Forced Vital Capacity Delta`. El **% del previst = Subject Liters / Subject Normal × 100**. El llindar clàssic de VNI és FVC < 50% del previst. També hi ha SVC (capacitat vital lenta, sovint més alta que la FVC).

**Vital Signs**: inclou **Weight** (en grams, quilograms i lliures), **Height** (cm/in), pes basal i final, PA, pols, temperatura i freqüència respiratòria, amb `Vital Signs Delta`. Amb pes + alçada podem calcular **IMC longitudinal**, clau per a la nutrició.

**Mortality (Death Report)**: `Subject Died` (sí/no) i `Death Days` (dies des de l'inici de l'assaig fins a la mort). És el nostre **risc competitiu**: qui mor abans no pot observar-se que li posin gastrostomia.

**Demographics + Subject ALS History**: edat, sexe, raça/ètnia, edat d'inici, **lloc d'inici (bulbar vs limb/spine)**, Onset Delta i Diagnosis Delta. El lloc d'inici bulbar és un predictor fort de disfàgia precoç.

**Laboratori**: format llarg (Test Name / Result / Unit / Delta) amb més de 4 milions de registres: creatinina, àcid úric (pronòstic conegut), ALP, WBC, neutròfils, CK, albúmina, hemoglobina, etc. S'han convertit unitats i fusionat sinònims; hi pot haver valors no fisiològics per errors d'entrada.

### 6. El precedent: el repte DREAM Phil Bowen (2015)

- Abans de publicar PRO-ACT es va fer una competició oberta amb un subconjunt de **1.822 pacients**: predir el **pendent de l'ALSFRS(-R) entre els mesos 3 i 12** usando només dades dels mesos 0-3 ([guia del repte](https://ncri1.partners.org/ProACT/Home/ALSPrize)).
- Fitxers: training (n=918), test/leaderboard (n=279), validation final (n=625). Mètriques: RMSD i correlació de Pearson del pendent.
- Regles que podem reutilitzar: fusionar Q5a/Q5b, descartar visites sense els 10 ítems, convertir dies a mesos (m = dies/365.24×12), definir Reference Visit, First Visit (>3 mesos) i Last Visit (>12 mesos), pendent = (ALSFRS(Last) − ALSFRS(First)) / mesos.
- Guanyadors: equips de Stanford (Mackey) i Sentrana; metodologies amb random forests (Hothorn). Publicació resum: Küffner et al. 2015, Nature Biotechnology.

### 7. Què NO té PRO-ACT (limitacions clau per al nostre repte)

- **No té dates de gastrostomia ni de VNI explícites**: cal derivar-les de l'ALSFRS-R (Q3 ≤ 1, salt Q5a→Q5b, Q12 ≤ 3). Són **censurades per intervals** (només se sap entre quines visites va passar).
- **No té dates de calendari, centre ni país**: el temps és relatiu a l'inici de cada assaig. No es pot fer validació temporal externa ni detectar deriva temporal.
- **Població d'assaigs**: criteris d'inclusió típics (18-75 anys, < 36 mesos de malaltia, FVC ≥ 70%, Q3 i Q12 ≥ 3) exclouen ~60% dels pacients reals; quasi ningú entra amb sonda o VNI ja col·locades → **truncament per l'esquerra** i infrarepresentació de progressors ràpids i d'inici bulbar.
- Dades que varien d'un assaig a l'altre (p. ex. neurofilaments només en 916 subjectes).
- Q12 mesura **ús de BiPAP rebut**, no necessitat clínica; i Q3/Q5b mesuren que la persona **porta** sonda, no que la necessiti: l'etiqueta és una decisió clínica, no un fet biològic.

### 8. Com l'usarem nosaltres (mapa al repte)

1. **Temps zero**: inici de l'assaig (delta = 0), amb entrada retardada per gestionar el truncament per l'esquerra; también comparar amb temps des de l'onset (Onset Delta negatiu).
2. **Etiquetes**: temps fins a gastrostomia (Q3 ≤ 1 o salt Q5a→Q5b) i temps fins a VNI (Q12 ≤ 3), censurades per interval entre visites; mort com a risc competitiu (Aalen-Johansen / Fine-Gray / multiestat).
3. **Predictors per visita** (només dades prèvies): subescales de l'ALSFRS-R (bulbar Q1-Q3, motora Q4-Q9, respiratòria Q10-Q12 — excloent els ítems que defineixen l'esdeveniment), FVC % del previst i la seva trajectòria, pes/IMC i pèrdua de pes, edat, sexe, lloc d'inici, deltes d'onset/diagnòstic, analítiques clau, pendents calculats només amb dades anteriors.
4. **Modelatge**: baseline Cox/GBM per esdeveniment; diferencial = predicció dinàmica (landmarking o joint model) i model de riscos competitius per respondre "quin arriba primer"; split sempre per subjecte (mai per visita).
5. **Validació**: índex C, AUC dependent del temps, calibratge per horitzó (3/6/12 mesos), corbes de decisió; particions per subjecte; informe seguint TRIPOD+AI.

## Notes de fonts

| Font | Credibilitat | Darrera actualització |
|---|---|---|
| [PRO-ACT — Home](https://ncri1.partners.org/ProACT) | 5/5 | 2026 (v1.12.7837.18082) |
| [PRO-ACT — Data Sets](https://ncri1.partners.org/proact/data/index) | 5/5 | 12/8/2026 |
| [PRO-ACT — How to Use PRO-ACT](https://ncri1.partners.org/ProACT/Home/HowToUse) | 5/5 | 2026 |
| [PRO-ACT — Formulari de registre i acords](https://ncri1.partners.org/ProACT/Account/Register) | 5/5 | 2026 |
| [PRO-ACT — Guia del repte DREAM Phil Bowen](https://ncri1.partners.org/ProACT/Home/ALSPrize) | 5/5 | 2026 |
| [Atassi et al. 2014, Neurology — disseny de PRO-ACT](https://www.neurology.org/doi/10.1212/WNL.0000000000000951) | 5/5 | 2014 (article; pàgina no accessible automatitzadament) |
| [GitHub kjfdf/PROACT — scripts predicció pèrdua d'autonomia (gastrostomia, VNI) sobre PRO-ACT](https://github.com/kjfdf/PROACT) | 4/5 | 2017 |
| [Exemple públic d'estructura del CSV ALSFRS](https://facweb1.redlands.edu/fac/jim_bentley/Data/MATH_260/Survival/Make_Data.html) | 3/5 | - |

Conflictes i avisos: el recompte de subjectes varia segons la versió (8.635 el 2014, 10.723 en repositoris de 2017, 13.717 el 2026); l'article de Neurology no s'ha pogut obrir directament (bloqueig automatitzat) i s'ha contrastat via PubMed/Semantic Scholar. L'acord d'IA del registre és nou (2026) i cal respectar-lo estrictament.

## Preguntes obertes

- Quin subconjunt de subjectes té ALSFRS-R (9.751) amb prou seguiment per derivar esdeveniments amb Q3/Q5a→Q5b i Q12? Quants arriben realment a gastrostomia/VNI dins del seguiment?
- Com definim exactament el temps zero per a cada anàlisi: inici de l'assaig, diagnòstic o onset? (Recomanat: inici de l'assaig amb entrada retardada, i contrastar amb onset.)
- L'FVC del dataset està en % del previst calculable (Subject Liters/Subject Normal); confirmarem si hi ha camps ja en percentatge en alguna versió.
- L'equip ja té algú amb compte PRO-ACT aprovat, o cal registrar-se avui? I VOC-ALS a Synapse?

## Recomanacions / Propers passos

1. Registrar un compte PRO-ACT per membre de l'equip (o un de compartit segons termes) i descarregar: ALSFRS(R), FVC, SVC, Vital Signs, Demographics, Subject ALS History, Treatment Group, Death Report, Labs (seleccionades), El Escorial, Riluzole.
2. Construir un notebook d'exploració: distribució de deltes, cobertura per subjecte, quants subjectes tenen Q5b o Q12 ≤ 3 observats, Kaplan-Meier de cada esdeveniment amb mort com a risc competitiu.
3. Definir les etiquetes d'esdeveniment amb censura per interval i un script de "feature builder" que, donat un temps de predicció, usi només dades amb delta < aquest temps.
4. Baseline: Cox amb subescala bulbar + FVC% + IMC + edat + lloc d'inici, split per subjecte; comparar amb el C 0.91 de Lizio 2026 (gastrostomia a 6 mesos).
5. Diferencial: landmarking dinàmic + model competitiu gastrostomia vs VNI, i un tauler senzill de visualització per visita.To continue this session, run: vibe --continue
Or: vibe --resume b5c0e333