# App PEG-ALS — Especificació funcional i tècnica

Document de referència per construir l'aplicació amb un editor de codi amb IA. No és codi: és el pla complet (rols, pantalles, dades, API, contracte del model, feedback i fases).

---

## 1. Context i objectiu

Prediem **quan un pacient d'ELA necessitarà una gastrostomia (PEG)** perquè el metge pugui actuar abans. El model:

- S'entrena amb PRO-ACT, temps zero = dia de randomització de l'assaig.
- Es desplega amb **predicció dinàmica (landmarking)**: a cada visita/entrada nova re-prediu amb tot l'historial acumulat.
- **Features principals:** subescala bulbar de l'ALSFRS-R, FVC%, pes/BMI i pendents (slopes) de les mateixes.
- **Sortides:** probabilitat de necessitar PEG en 6 mesos, i temps estimat fins a l'event per a cada landmark.
- **Competing risk:** mort com a esdeveniment competidor; events prevalents (PEG abans del dia 0) exclosos.

L'app té **dos usuaris**: el metge (consum prediccions + registra seguiment) i el pacient (registra mètriques des de casa).

---

## 2. Rols i flux general

```mermaid
flowchart LR
    P[Pacient] -->|pes, mètriques| APP((App))
    M[Metge] -->|dades de visita| APP
    APP -->|contracte 5.1-5.2| PROV[ModelProvider: mock avui, servei real demà]
    API_MODEL -->|probabilitat, temps, incertesa, pesos| APP
    APP --> M
    M -->|feedback / correcció| APP
    APP -->|dataset de feedback| RETRAIN[Reentrenament periòdic]
```

- **Pacient:** afegeix pes i mètriques simples → l'app recalcula la predicció automàticament.
- **Metge:** veu la predicció actualitzada, la interpreta, la pot corregir i donar feedback.
- **Data scientist:** (rol tècnic, fora de l'MVP) rep el feedback estructurat per reentrenar i publicar noves versions del model.

---

## 3. Requisits funcionals — Metge

### 3.1 Registrar dades de cada seguiment
- Formulari de visita amb: data, ALSFRS-R complet (o mínim subescala bulbar: parla, salivació, deglució), FVC% (o litres), pes, alçada (només primera vegada), símptomes rellevants (disfàgia, pèrdua d'apetit), i notes lliures.
- Validació inline (rang de valors, unitats) i avís de valors extrems.
- Historial de visites del pacient en format taula i línia temporal.

### 3.2 Interpretació autònoma del resultat (no només el número)
Cada predicció es mostra amb:
1. **Risc principal:** probabilitat de PEG en 6 mesos amb codi de color (verd/groc/taronja/vermell segons llindars configurables).
2. **Temps estimat** fins a l'event (mediana i rang, p. ex. "3,2 mesos [1,8–5,1]").
3. **Nivell de confiança del model:** per exemple, "alta / mitjana / baixa" basat en incertesa (IC) i quantitat de dades recents del pacient. Mai amagar la incertesa.
4. **Explicació en llenguatge natural generada per regles:** quines variables empenyen el risc amunt o avall (p. ex. "la puntuació bulbar ha caigut 2 punts en 3 mesos; això és el principal motor del risc").
5. **Factors amb pes:** llista de features amb la seva contribució (veure 5.3).

### 3.3 Gràfics
- **Corba de risc dinàmica:** probabilitat de PEG a 6 mesos per landmark al llarg del temps (línia + banda d'incertesa).
- **Evolució de variables:** bulbar, FVC%, pes/BMI amb pendents superposats.
- **Predicció vs realitat:** historial de prediccions anteriors del pacient amb el que finalment ha passat.
- **Mapa de confiança:** zona del model on és més/fiable (p. ex. segons quantes visites té el pacient i quant de recents són les dades). Aquesta és la resposta a "on està més segur el model, on menys": incertesa per subgrups de dades disponibles.
- **Què li ha donat pes:** gràfic de contribucions (barres signades) de cada feature a la predicció actual.

### 3.4 Corregir prediccions i donar feedback
- Botó "la predicció és errònia" amb formulari estructurat:
  - Tipus d'error: sobrepredicció / infrapredicció / moment equivocat / dades incorrectes.
  - Valor correcte segons el metge (p. ex. risc real percebut: baix/mitjà/alt, o mesos estimats pel metge).
  - Raó textual lliure (opcional).
  - Gravetat: error lleu / greu (els errors greus poden arribar a marcar-se com "cas per revisar el model").
- Les correccions **no canvien la predicció automàticament**: queden registrades com a dades de feedback i es mostren com a anotació del metge al costat de la predicció del model.
- Vista de llista "casos amb feedback pendent de revisió".

### 3.5 Predicció a demanda
- Botó "Recalcular ara" que re-invoca el model amb totes les dades actuals.
- **Mode simulació (what-if):** el metge pot modificar valors hipotètics (p. ex. "i si la FVC caigués un 10%?") i veure la predicció resultant, clarament marcada com a simulació, sense desar-la com a visita real.

### 3.6 Triar la vista de sortida
- Commutador de preferència per pacient o global: mostrar **"temps estimat fins a la intervenció"** o **"necessitat de fer la intervenció"** (probabilitat a 6 mesos). Per defecte: les dues, amb la preferida destacada.

---

## 4. Requisits funcionals — Pacient

- Formulari simple des del mòvil: **pes** (obligatori), FVC% si disposa d'espriòmetre (opcional), notes (com menjo, tos en menjar, etc.).
- Recordatoris/configuració de freqüència (p. ex. setmanal).
- Historial propi amb gràfic de pes.
- **El pacient NO veu la predicció** (decisió clínica: el risc el gestiona el metge). Configurable per desplegament.
- Cada entrada nova dispara el recàlcul i apareix a la vista del metge com a "dades del pacient", distingides de les dades de visita del metge (origen de la dada: `visit | patient`).

---

## 5. Contracte del model (API de predicció)

L'app NO implementa el model: el crida a través d'una **capa d'abstracció genèrica** (punt 5.4). Encara no sabem com s'hi accedirà (l'entrenament ens el cedeixen al MareNostrum 5, i el servei d'inferència es decidirà més tard), per això:

- **L'app només coneix el contracte de sota (5.1 i 5.2):** el JSON que envia i el JSON que rep. Res més.
- **Qui resol la crida és un "provider" intercanviable**, escollit per configuració, sense tocar cap altra part del codi.
- **L'app mai no parla directament amb MN5** ni amb cap màquina d'entrenament: del clúster només en surt un *artefacte* (fitxer del model entrenat), i aquest artefacte es publica on es decideixi més endavant.

### 5.1 Payload que l'app envia (contracte intern, estable)
`POST /v1/predict` amb el payload:

```json
{
  "patient_id": "string",
  "model_version": "opcional; si no, usa l'activa",
  "landmark_date": "2027-03-12",
  "history": [
    {"date": "2026-12-01", "source": "visit", "bulbar": 9, "fvc_pct": 78.0, "weight_kg": 71.2},
    {"date": "2027-01-15", "source": "visit", "bulbar": 8, "fvc_pct": 74.0, "weight_kg": 69.8},
    {"date": "2027-02-20", "source": "patient", "weight_kg": 68.1}
  ],
  "baseline": {"age": 63, "sex": "F", "onset_site": "bulbar", "bmi_at_baseline": 24.1}
}
```

### 5.2 Resposta que l'app rep (contracte intern, estable)

```json
{
  "prediction_id": "string",
  "model_version": "rsf-v1.2",
  "prob_peg_6m": {"value": 0.42, "ci_low": 0.28, "ci_high": 0.58},
  "expected_time_to_peg_months": {"median": 3.2, "ci_low": 1.8, "ci_high": 5.1},
  "confidence": {"level": "medium", "reasons": ["dades recents < 90 dies", "1 sola mesura de FVC"]},
  "feature_contributions": [
    {"feature": "bulbar_slope_3m", "value": -0.66, "contribution": "+0.18"},
    {"feature": "weight_slope_3m", "value": -0.9, "contribution": "+0.11"},
    {"feature": "bulbar_current", "value": 8, "contribution": "+0.07"}
  ],
  "risk_band": "high",
  "explanation": "Frasos generats per regles a partir de feature_contributions"
}
```

### 5.3 Notes per a l'editor de codi
- Totes les respostes es persisteixen a la taula `predictions` (historial de prediccions per pacient).
- `feature_contributions` seran SHAP o coeficients; l'app només els visualitza.
- Aquest contracte **no canvia mai** perquè canviï el darrere: si demà el model real retorna altres noms de camps, és el provider qui els tradueix al contracte intern.

### 5.4 Capa d'abstracció: `ModelProvider` (intercanviable més tard)

L'única frontissa entre l'app i el món dels models. Tota la resta del codi depèn **només** d'aquesta interfície, mai d'una implementació concreta.

```python
# app/models/base.py — LA interfície. Res més de l'app sap com es prediu.
class ModelProvider(ABC):
    @abstractmethod
    async def predict(self, request: PredictRequest) -> PredictResponse: ...

    @abstractmethod
    async def status(self) -> ModelStatus:
        """Per saber si el servei està viu i quina versió és l'activa."""
```

**Implementacions previstes** (es codifiquen només les que fan falta, quan fan falta):

| Provider | Quan s'usa | Com funciona |
|---|---|---|
| `MockProvider` | Desenvolupament i demo (el que es codifica ara) | Valors plausibles deterministes/aleatoris; implementa el contracte 5.1–5.2 exacte |
| `RestProvider` | Quan hi hagi un servei d'inferència (FastAPI/bento/etc.) amb URL i clau a variables d'entorn | POST HTTP; retalla `timeout` i tradueix errors |
| `ArtifactProvider` | Si es decideix carregar l'artefacte exportat de MN5 dins el mateix backend | `joblib.load()`/ONNX + entrada amb les features del contracte |
| `QueueProvider` (futur) | Si la inferència és lenta o per lots | Envia un job, guarda estat `pending` i el completa amb un worker |

**Selecció per configuració** (cap canvi de codi per canviar de provider):

```env
MODEL_PROVIDER=mock          # avui: mock | demés: rest | artifact | queue
MODEL_REST_URL=              # buit fins que sapiguem on serveix
MODEL_REST_API_KEY=
MODEL_ARTIFACT_PATH=         # buit fins que arribi l'artefacte de MN5
```

**Regles de comportament de la capa (independents del provider):**
1. Si el provider falla o no respon (timeout, caiguda), l'app **no es trenca**: mostra l'última predicció guardada amb distintiu "desactualitzada" + data.
2. Tota predicció es guarda amb `model_version` i `provider` usats.
3. La migració de mock → real **no pot requerir tocar cap pantalla ni endpoint de l'app**: només variables d'entorn i el fitxer del provider nou.
4. `status()` alimenta un indicador discret a la vista d'administració ("model operatiu, versió rsf-v1.2").

**Flux de l'artefacte (per tenir clar el paper de MN5):**

```mermaid
flowchart LR
    APPDB[(Dades + feedback)] --> EXP[Export anònim]
    EXP --> MN5[MareNostrum 5: entrenament]
    MN5 --> ART[Artefacte del model, ex. model_v1.2.joblib]
    ART --> SERV[Servei d'inferència: on es decideixi]
    APP((App)) -->|contracte 5.1-5.2 via ModelProvider| SERV
```

És a dir: l'app i MN5 no es toquen mai; l'únic pont és l'artefacte entrenat i el provider que el serveix.

---

## 6. Model de dades (PostgreSQL)

```text
patients        id, code (pseudònim), age, sex, onset_site, height_cm, created_at
visits          id, patient_id, date, author_id (metge), bulbar_alsfrs, alsfrs_total,
                fvc_pct, weight_kg, symptoms (jsonb), notes
patient_entries  id, patient_id, date, weight_kg, fvc_pct (opcional), notes, source='patient'
predictions     id, patient_id, model_version, landmark_date, payload_enviat (jsonb),
                response (jsonb), triggered_by ('visit'|'patient_entry'|'manual'|'simulation')
feedback        id, prediction_id, doctor_id, error_type, severity, corrected_value (jsonb),
                reason_text, created_at, reviewed (bool)
model_versions  id, tag, active (bool), trained_at, metrics (jsonb), notes
users           id, role ('doctor'|'patient'|'admin'), auth_ref, patient_id (si rol pacient)
```

---

## 7. Endpoints de l'app (backend)

```text
POST   /auth/login                 (JWT; rols doctor/pacient)
GET    /patients                   (lllista, només doctor)
POST   /patients                   (alta, doctor)
GET    /patients/:id/summary       (predicció actual + històric + feedback)
POST   /patients/:id/visits        (registrar visita; dispara predicció)
POST   /patients/:id/entries       (entrada del pacient; dispara predicció)
POST   /patients/:id/predictions   (recalcular a demanda; body opcional per simulació)
POST   /predictions/:id/feedback   (correcció del metge)
GET    /feedback?reviewed=false   (casos pendents de revisió)
PATCH  /feedback/:id               (marcar revisat)
GET    /patients/:id/charts        (sèries agregades per als gràfics)
```

---

## 8. Pantalles

**Metge**
1. Llista de pacients amb risc actual (targeta: nom pseudònim, risc 6 mesos, tendència ↗/↘, avís de feedback pendent).
2. Fitxa del pacient: predicció destacada + commutador temps/necessitat, corba de risc, evolució de variables, contribucions de features, timeline de visites i entrades del pacient.
3. Formulari de visita.
4. Panell de feedback pendent.

**Pacient**
5. Inici simple: "Com estàs avui?" + pes + opcions.
6. Historial propi (gràfic de pes).

---

## 9. Stack recomanat

- **Frontend:** React + TypeScript + Vite; Tailwind; Recharts o ECharts per als gràfics; responsive (el metge també des del mòvil).
- **Backend:** FastAPI (Python) + PostgreSQL + SQLAlchemy. SQLAlchemy perquè el mateix equip ja treballa en Python.
- **Model:** cap avui, i aquesta és la gràcia: tot passa per la interfície `ModelProvider` (punt 5.4). Per l'MVP només es codifica el `MockProvider`; els altres providers s'afegeixen quan es decideixi com es serveix el model entrenat a MN5.
- **Auth:** JWT amb rols; per a l'MVP, login simple d'usuari/contrasenya gestionat per l'admin.
- **Desplegament MVP:** docker-compose (frontend, backend, db). PWA si es vol icona al mòvil del pacient sense app nativa.

---

## 10. Privacitat (obligatori, dades de salut)

- Pseudònims de pacient a l'app (cap nom real; codi clínic només visible pel metge).
- Xifratge en trànsit i en repòs; contrasenyes amb hash (bcrypt/argon2).
- Registre d'auditoria de qui ha consultat/modificat què.
- GDPR/LOPDGDD: consentiment explícit del pacient per a l'ús de les seves dades.
- Si s'exporten dades per reentrenar: sempre anonimitzades.

---

## 11. Bucle de feedback i reentrenament

1. Les correccions dels metges s'emmagatzemen estructurades (`feedback`), mai com a text sol.
2. Job periòdic exporta `feedback` + outcome real (PEG sí/no, data) en format tabular.
3. L'equip de model reentrena, valida contra mètriques de referència i publica una `model_version` nova.
4. L'app marca a cada predicció la versió del model usada; les prediccions velles mai es sobreescriuen.

---

## 12. Fases

**MVP (hHackathon / demo)**
- Rols metge i pacient, alta manual.
- Registrar visita + entrada de pacient (pes).
- Predicció amb el contracte del punt 5 (mock o model real).
- Vista de predicció amb interpretació bàsica, corba de risc i contribucions.
- Feedback estructurat + llista de pendents.

**v2**
- Mode simulació what-if.
- Commutador temps/necessitat amb preferència per pacient.
- Mapa de confiança del model per subgrups.
- Recordatoris al pacient, PWA amb notificacions.
- Exportació per reentrenament i gestió de versions del model.
- Auditoria completa.

---

## 13. Prompts per a l'assistent de codi (en ordre, un per sessió)

No ho demanis tot d'una sola vegada: dona-li el context sencer una vegada i després demana una fase per sessió. Si l'assistent accepta fitxers de regles (Cursor rules, CLAUDE.md, AGENTS.md...), enganxa-hi el prompt 0.

**Prompt 0 — Context (només la primera vegada):**

> Formes part d'un equip que construeix una app clínica de predicció dinàmica de gastrostomia (PEG) en ELA. Estiguem plegats una especificació completa: [enganxa el contingut d'aquest document]. L'app es React+TypeScript al frontend i FastAPI+PostgreSQL al backend, en docker-compose. No implementis mai cap model estadístic: tota predicció ve per la interfície `ModelProvider` del punt 5.4 (ara mateix només existeix el MockProvider). Regles globals: (1) no toquis el contracte del punt 5.1–5.2, (2) res del que depengui d'un model concret entra fora d'un provider, (3) dades de salut: aplica el punt 10 sempre, (4) cada fase ha de compilar i passar uns mínims tests.

**Prompt 1 — Fonaments:**

> Fase 1: crea el projecte amb docker-compose (frontend React+TS+Vite+Tailwind, backend FastAPI+SQLAlchemy, PostgreSQL) i implementa l'esquema de la base de dades del punt 6. Afegeix un endpoint de health-check al backend i una pàgina buida al frontend que confirmi que es parlen. No avancis cap altra cosa.

**Prompt 2 — ModelProvider:**

> Fase 2: implementa la capa del punt 5.4: la interfície abstracta `ModelProvider` i el `MockProvider` que compleixi exactament el contracte dels punts 5.1 i 5.2 amb valors plausibles (probabilitats coherents amb la gravetat, contribucions de features que sumin sentit). Selecció del provider per variable d'entorn `MODEL_PROVIDER`. Escriu tests que validin el contracte.

**Prompt 3 — Autenticació i rols:**

> Fase 3: login JWT amb rols doctor/pacient/admin segons el punt 6. L'admin crea usuaris. Un pacient només pot accedir a les seves dades; un doctor només als seus pacients.

**Prompt 4 — API de l'app:**

> Fase 4: implementa tots els endpoints del punt 7. Registrar visita o entrada de pacient ha de disparar automàticament una predicció (guardant-la a `predictions` amb el provider i la versió del model). Si el provider falla, l'endpoint ha de respondre igualment i marcar la predicció com a desactualitzada.

**Prompt 5 — Pantalles del metge:**

> Fase 5: pantalles 1 a 4 del punt 8 (llista de pacients amb risc, fitxa del pacient amb la interpretació del punt 3.2 i els gràfics del punt 3.3, formulari de visita amb validacions, panell de feedback). Fes servir Recharts. Tot responsive.

**Prompt 6 — Pantalles del pacient:**

> Fase 6: pantalles 5 i 6 del punt 8, segons els requisits del punt 4. El pacient no veu mai cap predicció: valida-ho amb un test de permissions.

**Prompt 7 — Feedback i poliment:**

> Fase 7: formulari de feedback estructurat del punt 3.4 (tipus d'error, gravetat, valor corregit, raó) connectat a la taula `feedback`, amb la llista de pendents de revisió. Després: revisa tu mateix tota l'app contra l'especificació, llista el que falta i corregeix-ho.

**Consells d'ús:**
- Després de cada fase, prova-ho tu abans de continuar; si falla, enganxa l'error literal a l'assistent.
- Si es desvia del contracte del punt 5, atura'l: recorda-li el prompt 0.
- Per a la demo final, demana-li dades de prova (seed) amb 4–5 pacients amb trajectòries diferents (risc creixent, estable, amb feedback pendent).