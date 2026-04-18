Perfecto. Con eso ya tenemos suficiente para definir el producto con precisión. Déjame estructurarlo completo.

---

## Qué es el producto

Una herramienta web donde un emprendedor escribe en lenguaje natural qué negocio quiere abrir, y recibe un ranking de colonias en CDMX con un mapa, un score explicado, y las razones concretas detrás de cada recomendación.

---

## Las tres capas del sistema

**1. Capa de interpretación (el cerebro)**

El usuario escribe: *"quiero una ferretería para familias de nivel medio"*

Claude traduce eso a variables medibles:

| Concepto del usuario | Variable medible | Fuente |
|---|---|---|
| "familias" | Alta densidad de vivienda, NSE C/C+ | Censo INEGI |
| "nivel medio" | Ingreso medio por hogar, tipo de vivienda | Censo INEGI |
| "ferretería" | Giro comercial 467 (DENUE), competencia existente | DENUE |
| implícito | Acceso vehicular, estacionamiento | OSM / Google |

Esto lo hace Claude en cada consulta, sin que el usuario sepa nada de variables.

**2. Capa de scoring**

Cada colonia recibe un puntaje compuesto (0–100) con pesos configurables:

- Demanda potencial — ¿hay el perfil de cliente correcto?
- Oferta existente — ¿cuánta competencia directa hay? (curva de saturación, no lineal)
- Accesibilidad — ¿llega el cliente fácilmente?
- Costo estimado de renta — proxy por zona
- Potencial de crecimiento — colonias en transición

**3. Capa de presentación**

- Mapa con colonias coloreadas por score (coroplético)
- Ranking lateral con las top 5–10 colonias
- Card por colonia: score, por qué sí, por qué no, dato llamativo
- Lenguaje 100% humano, sin jerga técnica

---

## El flujo del usuario

```
Describe tu negocio  →  Claude interpreta  →  Se calcula score  →  Mapa + ranking  →  Explorar colonia
```

Sin formularios. Sin filtros. Sin conocimiento previo requerido.

---

## Las decisiones críticas que debes tomar ahora

**Datos: ¿estáticos o en vivo?**
DENUE y censos son datasets que descargas, limpias una vez y embebés. Google Places requiere API key con costo por consulta. Para un MVP, DENUE + censos preprocesados es suficiente y gratis.

**El scoring: ¿reglas fijas o aprendizaje?**
La versión más simple y defendible es un modelo de scoring con pesos definidos por ti (o ajustables por tipo de negocio). El ML viene después, cuando tengas feedback real.

**La interpretación: ¿Claude en cada consulta o catálogo?**
Opción A — Claude interpreta en tiempo real cada descripción (flexible, caro en tokens, lento). Opción B — Catálogo de ~50 tipos de negocio preprocesados (rápido, barato, menos mágico). Opción C — híbrido: catálogo para casos conocidos, Claude para los raros.

---

## Lo que hace que esto sea difícil (y valioso)

El reto real no es el mapa ni la UI. Es la capa de interpretación siendo honesta: "familias de nivel medio" en CDMX no tiene una definición oficial única, y el scoring va a tener sesgos. La propuesta de valor se sostiene si las recomendaciones son *defendibles* y *explicadas*, aunque no sean perfectas.

---

Demanda real — ¿sobreviven negocios de este giro aquí? (DENUE 2016–2025, tasa de supervivencia + flujo neto de aperturas/cierres)
Calidad de demanda — ¿a los que sobreviven les va bien? (rating Google Maps por giro y colonia)
Competencia — ¿hay espacio o está saturado? (densidad DENUE con curva no lineal: poca = mercado no probado, mucha = saturación)
Público objetivo — ¿está el cliente que busco? (perfil socioeconómico inferido de equipamientos urbanos: parques, iglesias, mercados, gimnasios, guarderías… todos en DENUE por SCIAN)
Accesibilidad — ¿llega el cliente fácilmente? (distancia a Metro/Metrobús, vialidades primarias — datos abiertos CDMX)



## El modelo completo

**Demanda real** — DENUE 2016–2025
Tasa de supervivencia a 3+ años por giro y colonia. Flujo neto anual de aperturas vs cierres. Es tu señal más fuerte: mide si ese tipo de negocio *funciona* ahí, no si debería funcionar.

**Demanda potencial** — Censo INEGI 2020
Densidad poblacional, viviendas habitadas, crecimiento 2010→2020. Responde: ¿hay suficiente gente que *podría* ser cliente, aunque todavía no haya negocios probados?

**Calidad de la demanda** — Google Places API
Rating promedio y número de reseñas por giro y colonia. Separa "sobrevivir" de "prosperar". Un negocio con 4.5★ no solo existe: tiene clientes que regresan.

**Público objetivo** — DENUE (códigos SCIAN) + Datos abiertos CDMX
Perfil socioeconómico inferido de equipamientos presentes en la colonia:

| Equipamiento | SCIAN | Señal |
|---|---|---|
| Gimnasios, cafeterías specialty | 713940, 722515 | NSE medio-alto, jóvenes |
| Escuelas privadas | 611 | Familias con hijos, NSE medio+ |
| Guarderías | 624110 | Familias jóvenes |
| Mercados públicos | 472111 | NSE bajo-medio, compra diaria |
| Iglesias católicas | 813110 | Comunidad consolidada, adultos |
| Iglesias evangélicas | 813210 | Colonias populares en transición |
| Parques y jardines | datos CDMX | Familias, nivel por mantenimiento |

Claude traduce la descripción del usuario ("familias jóvenes de clase media") a un vector de equipamientos esperados, y mide qué tan bien los tiene cada colonia.

**Competencia** — DENUE snapshot más reciente
Densidad de competidores directos por km². Curva no lineal: 0 competidores = mercado no probado, 3–8 = validado con espacio, 15+ = saturado.

**Accesibilidad** — Datos abiertos CDMX + OSM
Distancia a Metro, Metrobús, Trolebús. Presencia de vialidad primaria. Penalización fuerte por encima de 800m sin transporte masivo.

---

## Cómo se usan técnicamente

Todos los datasets se procesan una sola vez, se unen por clave de colonia (`CVEGEO` o polígono), y se guardan en una tabla plana:

```
colonia_id | giro_scian | supervivencia_3yr | flujo_neto | rating_avg | 
rating_count | perfil_nse | densidad_competencia | dist_transporte
```

Con esa tabla, cada consulta del usuario es solo un query + ponderación de pesos. La IA no busca datos en tiempo real — ya están precalculados. Solo Google Places requiere llamada en vivo, y puede cachearse por colonia+giro.