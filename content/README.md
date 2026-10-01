# Banco de ejercicios — especificación

Banco de ejercicios de la plataforma de preparación del **Aptis ESOL General** (British Council). Cada fichero
`content/<componente>/<id>.json` es un "set" que reproduce un componente completo del examen real (formato vigente
desde abril de 2020). `build/build.py --check` valida la estructura; `build/build.py` publica en `www/data/`, genera
los audios (Kokoro TTS) y siembra el mazo de repaso.

Este documento es también el encargo para escribir sets nuevos, a mano o con un modelo: todos los del repositorio
siguen estas reglas.

## Sets oficiales (opcional, `<componente>-oficial.json`)
> No se incluye ninguno: el test oficial de práctica es material del British Council.

Si tienes un test oficial (por ejemplo, el de práctica del British Council) puedes importarlo para tu uso privado
con el mismo formato y el id `<componente>-oficial`. En Listening, con el audio original: `"official_audio": true` y
cada grabación con su ruta `audio` (los mp3 en `www/audio/<id>/`; no se genera TTS). Estos sets no entran en la
rotación de práctica ni en los simulacros (`plan.OFFICIAL`) y sirven de ancla: `plan.equating()` corrige la nota de
los sets propios con la diferencia frente al oficial.

## Reglas comunes de calidad (OBLIGATORIAS)
- Inglés **británico** (spelling y vocabulario: colour, flat, holiday, mobile, queue, timetable…).
- Cada ítem de opción múltiple tiene **una única respuesta correcta indiscutible**; los distractores son
  plausibles para un hispanohablante (falsos amigos, errores típicos de un español, colocaciones parecidas)
  pero claramente incorrectos para un nativo. Prohibido: dos opciones defendibles, opciones repetidas,
  pistas por longitud o forma (la correcta no debe ser sistemáticamente la más larga), posición de la
  respuesta sesgada (repartir A/B/C ~1/3 cada una).
- `explain`: en **español de España**, 1-2 frases, explica POR QUÉ la correcta y por qué falla el distractor
  tentador. Nada de "porque es así".
- Nivel según la parte (ver abajo). Temas variados y adultos (trabajo, viajes, salud, tecnología, medio
  ambiente, ciudad, compras, deporte, cultura, educación, familia, comida, transporte, dinero, ocio…).
  Nada de contenido sensible.
- Todo original (no copiar ítems de prácticas oficiales ni de academias).
- JSON válido UTF-8, sin comentarios. Índices desde 0. `id` = nombre del fichero sin `.json`.
- Antes de terminar: relee cada ítem como si fueras el candidato y resuélvelo sin mirar la clave; si dudas,
  rehazlo. Ejecuta `venv/bin/python build/build.py --check` (desde la raíz del repo)
  y corrige TODOS los errores de tus ficheros (ignora los de ficheros de otros).

---

## core/core-NN.json — Grammar & Vocabulary (25 min, 50 ítems)
```json
{
  "id": "core-01", "title": "Core 1",
  "grammar": [
    {"stem": "If I ___ more time, I would learn Japanese.", "options": ["had", "have", "would have"],
     "answer": 0, "explain": "…", "topic": "second conditional", "level": "B1"}
  ],
  "vocab": [
    {"kind": "synonym", "instr": "Select a word from the list that has the most similar meaning to the word on the left.",
     "bank": ["…10 palabras…"], "items": [{"prompt": "big", "answer": "large", "explain": "…"}]},
    {"kind": "context-a2", "instr": "Complete each sentence using a word from the drop-down list.", "bank": […], "items": [{"prompt": "I usually ___ the bus to work.", "answer": "take", "explain": "…"}]},
    {"kind": "context-b1", "instr": "Complete each sentence using a word from the drop-down list.", …},
    {"kind": "definition", "instr": "Select a word from the list that matches each definition.", "bank": […], "items": [{"prompt": "a person who designs buildings", "answer": "architect", "explain": "…"}]},
    {"kind": "collocation", "instr": "Select a word from the list that is most often used with the word on the left.", "bank": […], "items": [{"prompt": "heavy", "answer": "traffic", "explain": "…"}]}
  ]
}
```
- **grammar**: exactamente 25. Opción múltiple de 3 (opciones de 1-3 palabras). El `stem` lleva `___` en el hueco.
  Reparto de niveles: 5 A1, 6-7 A2, 6-7 B1, 6-7 B2 (y alguno C1 está bien en los últimos sets). Orden: de fácil a
  difícil. Enunciados de ≤ 15 palabras. Mayoría inglés escrito formal; 3-4 por set de inglés hablado en un
  minidiálogo de dos líneas (`"A: …\nB: …___…"`), p. ej. adverbios de discurso (actually / anyway / exactly),
  respuestas cortas, tags, so/neither, would rather. Puntos gramaticales del British Council–EAQUALS Core
  Inventory: tiempos (presentes, pasados, perfectos, futuros, continuous), condicionales 0-3 y mixtos,
  unless/provided/as long as, pasiva (incl. have something done), estilo indirecto y reporting verbs,
  verbo + gerundio/infinitivo (stop/remember/try…), modales (obligación, deducción presente y pasada),
  used to / be used to / get used to, wish / if only, relativos (defining / non-defining, whose, where),
  comparativos/superlativos (much/far + comparative, the… the…), cuantificadores (few/a few, little, any,
  each/every), artículos, preposiciones dependientes, linkers (despite/although/in spite of, however, whereas),
  inversión sencilla (Not only… / Hardly…), question tags, so/such, enough/too, phrasal verbs gramaticales.
- **vocab**: exactamente 5 tareas, en este orden y nivel:
  1. `synonym` (A1): 5 palabras muy frecuentes (primeras 1000), sinónimo de la misma categoría gramatical.
  2. `context-a2` (A2): 5 frases sueltas (≤ 15 palabras) con un hueco de 1 palabra, vocabulario 1000-2000.
  3. `context-b1` (B1): igual, vocabulario 2000-3000.
  4. `definition` (B1): 5 definiciones tipo diccionario de learners → palabra.
  5. `collocation` (B2): palabra objetivo → la palabra que forma con ella la colocación más frecuente (inmediatamente
     contigua: "heavy → traffic", "take → advantage", "commit → crime"); los distractores NO deben formar
     colocación natural con esa palabra. Nada de idioms.
  - **Sets de simulacro (core-08…10)**: el vocabulario sigue el ORDEN y la dificultad del test oficial de práctica: `synonym` A2-B1 · `definition` («To … is to …») B1-B2 · `context-b1` B1-C1 · `synonym`
    B1-B2 (pares británico/americano, polisemia) · `collocation` de nombre compuesto (brain drain, jet lag). Bancos
    desordenados y con distractores que se parecen (misma inicial, falsos amigos): la plantilla de arriba es más fácil
    que el examen real.
  Cada tarea: `bank` de **10 palabras distintas** (5 respuestas + 5 distractores de la misma categoría), 5 `items`
  con respuestas distintas, todas dentro del banco.

## reading/reading-NN.json — Reading (35 min)
```json
{
  "id": "reading-01", "title": "Reading 1",
  "p1": {"intro": "Read the email from Sam to his friend.",
         "text": "Hi Lucy,\nThanks for your message. The weather here is {0} today. …",
         "gaps": [{"options": ["sunny", "hungry", "early"], "answer": 0, "explain": "…"}]},
  "p2": [
    {"title": "A new library", "first": "Primera frase (fija).", "sentences": ["2.ª", "3.ª", "4.ª", "5.ª", "6.ª"], "explain": "pistas de cohesión en español"},
    {"title": "…", "first": "…", "sentences": ["…5 frases en el orden correcto…"], "explain": "…"}
  ],
  "p3": {"topic": "Working from home", "instr": "Four people give their opinion about working from home. Read the texts and answer the questions.",
         "people": [{"name": "Person A", "text": "70-80 palabras"}, …4],
         "items": [{"statement": "Who thinks that … ?", "answer": 2, "explain": "…"}, …7]},
  "p4": {"title": "The history of the bicycle", "paragraphs": ["…7 párrafos…"],
         "headings": ["…8 títulos…"], "answers": [3, 0, 6, 1, 7, 2, 5], "explain": "…"}
}
```
- **p1 (A1)**: nota/email/postal de 6 frases (40-50 palabras); la 1.ª sin hueco; cada una de las 5 siguientes con
  un hueco `{0}`…`{4}` (sustantivo, verbo o adjetivo de 1 palabra, vocabulario muy básico). 3 opciones por hueco;
  solo una encaja en esa frase.
- **p2 (A2)**: DOS textos distintos (80-90 palabras cada uno: noticia breve, instrucciones, biografía, aviso…).
  `first` es la frase 1 (fija) y `sentences` son las otras 5 **en el orden correcto** (la app las baraja). Debe
  haber un único orden posible, garantizado por cohesión: pronombres (he/it/they/this), artículos (a → the),
  sustitución, conectores (then/after that/however/as a result), repetición léxica. Ninguna frase puede ir en
  dos sitios.
- **p3 (B1)**: 4 personas (`Person A`… o nombres) opinando sobre el mismo tema, 70-80 palabras cada una;
  7 afirmaciones "Who …?" con respuesta = índice de la persona (0-3). **Tres personas son respuesta dos veces y
  una persona solo una.** Paráfrasis (nunca copiar palabras del texto); ideas que se solapan entre personas
  para que haya que leer con cuidado; la respuesta exige combinar frases.
- **p4 (B2)**: texto de **700-750 palabras** (artículo de revista/periódico/divulgación), **7 párrafos**,
  **8 títulos** (uno sobra), títulos de ≤ 10 palabras SIN repetir palabras clave del párrafo (paráfrasis de la
  idea principal). `answers[i]` = índice del título del párrafo i. El título sobrante debe ser tentador (encaja
  con un detalle de algún párrafo, no con su idea principal). Baraja: los títulos no deben ir en el orden de
  los párrafos.

## listening/listening-NN.json — Listening (~40 min, 25 ítems, se puede escuchar 2 veces)
Las grabaciones se generan con TTS a partir de `lines`. Voces: `F1` `F2` `F3` `F4` (mujeres británicas),
`M1` `M2` `M3` `M4` (hombres británicos), `AF` `AM` (americanos, úsalos poco). Escribe habla natural
(contracciones, "well", "actually", "I mean", autocorrecciones ocasionales), sin acotaciones ni efectos de sonido.
Los números/horas/precios escríbelos como se dicen ("half past ten", "twelve pounds fifty").
```json
{
  "id": "listening-01", "title": "Listening 1",
  "p1": [
    {"question": "What time does the film start?", "options": ["7.15", "7.45", "8.15"], "answer": 1, "explain": "…",
     "lines": [{"v": "F1", "t": "Hi Jack, it's Emma…"}]}
  ],
  "p2": {"topic": "Four people are talking about learning a new skill.",
         "instr": "Four people are talking about learning a new skill. Complete the sentences. Use each answer only once. You will not need two of them.",
         "options": ["…6 frases que completan 'Speaker X …' …"],
         "speakers": [{"name": "Speaker 1", "lines": [{"v": "M2", "t": "…70-90 palabras…"}], "answer": 3}, …4]},
  "p3": {"topic": "A man and a woman are discussing online shopping.",
         "lines": [{"v": "M1", "t": "…"}, {"v": "F2", "t": "…"}, …],
         "items": [{"statement": "Shops will disappear from city centres.", "answer": 0, "explain": "…"}, …4]},
  "p4": [
    {"context": "Listen to a man talking about his experience of working abroad.",
     "lines": [{"v": "M3", "t": "…~300 palabras…"}],
     "items": [{"stem": "What does he say about …?", "options": ["…", "…", "…"], "answer": 2, "explain": "…"},
               {"stem": "What is his overall attitude to …?", "options": […], "answer": 0, "explain": "…"}]},
    {"context": "…", "lines": […], "items": […2…]}
  ]
}
```
- **p1**: exactamente **13** grabaciones de ~30 s, una pregunta de 3 opciones cada una. Ítems 1-5 nivel A1
  (mensaje de voz de alguien conocido, 15-40 palabras; se menciona la respuesta: hora, número, lugar, precio, día,
  **y al menos un distractor**, como en el test oficial: un plan que cambia, una corrección, una comparación o algo
  que se descarta; una sola respuesta indiscutible);
  6-10 A2 (monólogo o diálogo hombre+mujer, 60-80 palabras; **los distractores SÍ se mencionan** en el audio,
  p. ej. una hora que se cambia); 11-13 B1 (90-120 palabras, respuesta parafraseada, hay que integrar información).
  Enunciados ≤ 10 palabras.
- **p2 (B1)**: 4 hablantes (70-90 palabras cada uno, voces distintas) sobre el mismo tema; 6 opciones (2 sobran);
  `answer` = índice de opción; contenidos que se solapan para que cada hablante tenga un distractor plausible;
  respuesta parafraseada.
- **p3 (B2)**: diálogo hombre-mujer de **~400 palabras** (entrevista, debate, conversación) sobre un tema
  abstracto; 4 opiniones en el orden en que aparecen; `answer` 0 = man, 1 = woman, 2 = both. Al menos una de
  cada tipo. Las opiniones nunca se dicen literalmente y se construyen a lo largo de varias frases
  (acuerdo/desacuerdo parcial, "I see your point, but…").
- **p4 (B2)**: 2 monólogos de **~300 palabras** (charla, reseña, programa de radio, presentación de trabajo);
  2 preguntas de 3 opciones cada uno sobre actitud, opinión o intención del hablante; la 2.ª sobre su postura
  global. La respuesta está implícita (tono, matices, concesiones), nunca literal; todas las opciones "suenan"
  en el audio.

## writing/writing-NN.json — Writing (50 min, un mismo contexto: club, curso o grupo)
```json
{
  "id": "writing-01", "title": "Cycling club",
  "p1": {"context": "You want to join a cycling club. You have 5 messages from a member of the club. Write short answers (1-5 words) to each message.",
         "questions": ["What's your name?", "…5…"]},
  "p2": {"context": "You are a new member of the cycling club. Fill in the form. Write in sentences. Use 20-30 words.",
         "question": "Please tell us why you are interested in cycling."},
  "p3": {"context": "You are a member of the cycling club. You are talking to three other members in the club chat room. Talk to them using sentences. Use 30-40 words per answer.",
         "messages": [{"who": "Sophie", "text": "…"}, {"who": "Tom", "text": "…"}, {"who": "Raj", "text": "…"}]},
  "p4": {"from": "Email from the club secretary",
         "message": "Dear member,\n… (50-80 palabras: un CAMBIO, problema u oferta: excursión cancelada/aplazada, cuota que sube, horario nuevo, sede que cierra…)",
         "informal": "Write an email to your friend. Write about your feelings and what you think the club should do about it. Write 40-50 words.",
         "formal": "Write an email to the president of the club. Write about your feelings and what you think the club should do. Write 120-150 words."}
}
```
- p1: preguntas sencillas tipo mensaje (gustos, rutina, lugar, tiempo libre…), relacionadas con el club.
- p3: tres mensajes de ≤ 30 palabras de miembros distintos; uno pide información/experiencia personal, otro
  opinión, otro algo sobre tu ciudad/país o una recomendación.
- p4: el destinatario formal varía (president, manager, secretary, coordinator, customer services).

## speaking/speaking-NN.json — Speaking (12 min)
```json
{
  "id": "speaking-01", "title": "Speaking 1",
  "p1": {"questions": ["Please tell me about your favourite holiday.", "…", "…"]},
  "p2": {"photo": {"src": "img/speaking/s01-p2.jpg", "alt": "texto corto", "desc": "descripción objetiva y detallada en inglés (para el corrector)"},
         "questions": ["Describe this picture.", "Q2 experiencia personal", "Q3 opinión general con razones"]},
  "p3": {"photos": [{"src": "img/speaking/s01-p3a.jpg", "alt": "…", "desc": "…"}, {"src": "img/speaking/s01-p3b.jpg", "alt": "…", "desc": "…"}],
         "questions": ["Tell me what you see in the two pictures.", "Q2 comparar/contrastar", "Q3 opinión, preferencia o especulación"]},
  "p4": {"photo": {"src": "img/speaking/s01-p4.jpg", "alt": "…", "desc": "…"},
         "questions": ["Tell me about a time when …", "How did you feel …?", "Why do you think … / What should …?"]}
}
```
- p1: 3 preguntas personales (≤ 12 palabras): casa, trabajo, ocio, rutina, comida, amigos, ciudad…
- p2: foto de gente haciendo algo cotidiano. Q1 describirla, Q2 relacionarla con la propia experiencia, Q3 opinión
  general con razones (≤ 15 palabras cada una).
- p3: dos fotos que contrastan (mercado vs supermercado, tren vs coche, campo vs ciudad…). Q1 "Tell me what you
  see in the two pictures.", Q2 comparar un aspecto, Q3 opinión/preferencia/especulación.
- p4: foto solo de contexto; 3 preguntas abstractas (≤ 20 palabras): experiencia personal → sentimientos/opinión
  → visión social amplia.
- Fotos: JPEG, lado mayor 1200 px, calidad ~80, en `www/img/speaking/`. Licencia libre (CC0, CC BY, CC BY-SA,
  PDM) desde Openverse (`https://api.openverse.org/v1/images/?q=…&license_type=commercial,modification`) o
  Wikimedia Commons; atribución en `content/speaking/photos.json`
  (`[{"file": "s01-p2.jpg", "title": "…", "creator": "…", "license": "…", "source": "url"}]`).
  Mira cada foto antes de usarla: personas reales haciendo algo identificable, sin texto/marcas de agua
  dominantes, nada inapropiado, buena calidad.

## srs/*.json — Mazo de repaso (vocabulario y frases para producir)
```json
[{"card": "t:take-into-account", "kind": "term",
  "payload": {"tag": "collocation", "prompt": "tener en cuenta (algo)", "cloze": "We need to ___ the cost before deciding.",
              "term": "take (sth) into account", "example": "We need to take the cost into account before deciding."}}]
```
- `card` único con prefijo `t:` y slug. `prompt` = significado en español (o definición breve); `cloze` = ejemplo
  con `___` donde va la expresión; `term` = la expresión inglesa; `example` = el ejemplo completo.
- `tag`: `collocation`, `phrasal verb`, `linker`, `speaking p2`, `speaking p3`, `speaking p4`, `email formal`,
  `email informal`, `opinion`, `grammar pattern`, `word formation`.
