// Convierte los ficheros de contenido (data/<componente>/<id>.json) en pantallas para el motor.
import { loadJSON } from './lib.js';

export const TIME = { core: 25 * 60, reading: 35 * 60, listening: 40 * 60, writing: 50 * 60, speaking: 12 * 60 };

export const PARTS = {
  core: { 1: 'Grammar', 2: 'Vocabulary' },
  reading: { 1: 'Sentence comprehension', 2: 'Text cohesion', 3: 'Opinion matching', 4: 'Long text comprehension' },
  listening: { 1: 'Information recognition', 2: 'Information matching', 3: 'Opinion matching', 4: 'Monologue comprehension' },
  writing: { 1: 'Word-level writing', 2: 'Short text', 3: 'Three responses', 4: 'Formal & informal emails' },
  speaking: { 1: 'Personal information', 2: 'Describe a photo', 3: 'Compare two photos', 4: 'Abstract topic' },
};

// Instrucciones como aparecen en Aptis (en inglés: así te las vas a encontrar)
// Enunciado oficial de cada tipo de tarea de vocabulario (el del contenido puede variar en la redacción)
const VOCAB_INSTR = {
  synonym: 'Select a word from each drop-down list on the right that has the same or a very similar meaning to each word on the left.',
  'context-a2': 'Complete each sentence using a word from each drop-down list.',
  'context-b1': 'Complete each sentence using a word from each drop-down list.',
  definition: 'Complete each definition using a word from the drop-down list.',
  collocation: 'Select a word from each drop-down list on the right that is most often used with each word on the left.',
};

const INSTR = {
  core: {
    1: 'Choose the word or phrase that best completes the sentence.',
  },
  reading: {
    1: 'Choose one word from the list for each gap.',
    2: 'Put the sentences in the right order. The first sentence is done for you.',
    3: 'Read the texts. Who expresses each opinion?',
    4: 'Read the passage quickly. Choose a heading for each numbered paragraph (1–7) from the drop-down box. There is one more heading than you need.',
  },
  listening: {
    1: 'Listen and choose the correct answer. You can listen to each recording two times only.',
    2: 'Complete the sentences below. Use each answer only once. You will not need two of the answers.',
    3: 'Listen to two people discussing a topic. Who expresses which opinion: the man, the woman or both?',
    4: 'Listen and answer the questions below.',
  },
};

export async function loadIndex() { return loadJSON('index.json'); }
export async function loadSet(component, id) { return loadJSON(`${component}/${id}.json`); }

// Pantallas de un test de Core / Reading / Listening (todas las partes o solo una)
export function screensFor(component, set, onlyPart) {
  const S = [];
  const add = (part, task, instr) => {
    if (onlyPart && Number(onlyPart) !== part) return;
    S.push({ part, partTitle: PARTS[component][part], task, instr: instr ?? INSTR[component]?.[part] });
  };
  if (component === 'core') {
    set.grammar.forEach((it, i) => add(1, { id: `${set.id}-g${i + 1}`, type: 'mcq', items: [it] }));
    set.vocab.forEach((t, i) => add(2, { id: `${set.id}-v${i + 1}`, type: 'vocab', ...t }, VOCAB_INSTR[t.kind] || t.instr));
  } else if (component === 'reading') {
    add(1, { id: `${set.id}-r1`, type: 'gapselect', ...set.p1 });
    set.p2.forEach((t, i) => add(2, { id: `${set.id}-r2${'ab'[i]}`, type: 'order', ...t }));
    add(3, { id: `${set.id}-r3`, type: 'opinions', ...set.p3 }, set.p3.instr || INSTR.reading[3]);
    add(4, { id: `${set.id}-r4`, type: 'headings', ...set.p4 });
  } else if (component === 'listening') {
    set.p1.forEach((t, i) => add(1, { id: `${set.id}-l1-${i + 1}`, type: 'mcq', audio: t.audio, script: t.script, context: t.context, items: [{ ...t, stem: t.stem ?? t.question }] }));
    add(2, { id: `${set.id}-l2`, type: 'lmatch', ...set.p2 }, set.p2.instr || INSTR.listening[2]);
    add(3, { id: `${set.id}-l3`, type: 'lopinion', ...set.p3 }, set.p3.instr || INSTR.listening[3]);
    set.p4.forEach((t, i) => add(4, { id: `${set.id}-l4-${i + 1}`, type: 'mcq', audio: t.audio, script: t.script, context: t.context, items: t.items }));
  }
  return S;
}

export function makeTest(component, set, { part, mode }) {
  return {
    id: part ? `${set.id}-p${part}` : set.id,
    setId: set.id,
    component,
    title: set.title || set.id,
    partOnly: part ? Number(part) : null,
    timeLimit: mode === 'exam' && !part ? TIME[component] : null,
    screens: screensFor(component, set, part),
  };
}
