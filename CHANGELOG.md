# Changelog — covtl-sandhi

## 0.1.2 (2026-12-11)

Same content as 0.1.1 below (documentation release). Version number
raised for PyPI only: 0.1.1 was published there on 2026-11-17 and PyPI
never allows a re-upload.

## 0.1.1 (2026-12-10)

Documentation-only release: two experimental observations (source:
notebook `nb03`, finding `F02`) are documented explicitly to prevent
misreadings of the coverage grid. No rule, API or table is changed —
the code facts below are locked by new tests.

### Added

- **[EXPERIMENTAL] en — the linking-r rule re-syllabifies, it does not
  add segments** (nb03/F02). For "far away" at an identical per-word
  g2p: `off` ≡ `minimal` exactly (`faR.@.we`); `standard` moves the
  syllable boundary only (`fa.R@.we` — same segment string `faR@we`
  once the dots are removed). The rule NEVER inserts an /r/: a
  non-rhotic token (`fa` + `@.we`) stays unchanged at every level.
  Per the F02 experiment the synthesized audio of the two
  syllabifications is bit-identical; the README now states this so the
  grid is not misread as "standard adds an audible r".
- **[EXPERIMENTAL] de — minimal and standard coincide on the shipped
  corpus** (nb03/F02). For every German sentence of the test corpus
  (`ein Apfel`, `das ist ein Ei`, `der alte Mann`, `ein Adler`,
  `wie ein Baum`) the outputs at `minimal` and `standard` are
  identical (`das ist.ajn aj` etc.): the boundary lands after a
  determiner either way. The two levels diverge only for a
  NON-determiner lexical W1 followed by a vowel-initial lexical W2
  (`ich esse …`: boundary at `standard` only, `iC E.s@.ajn a.pf@l`
  vs `iC.E.s@.ajn a.pf@l`). The README states this explicitly — the
  `de` grid is effectively a single level on the corpus, `careful`
  remains the only level that lifts the function-word exemption.

### Tests

- `test_en_far_away_levels_and_segment_invariance`: locks off ≡
  minimal, the segment-string invariance across the re-syllabification,
  and the non-rhotic no-op.
- `test_de_minimal_equals_standard_on_corpus` /
  `test_de_minimal_diverges_for_lexical_w1`: lock the corpus
  coincidence and the single discriminating pair type.

## 0.1.0 (2026-11-01)

Première release du package **covtl-sandhi** — extraction des règles
des patchs de liaison v1 (fr), v2 (fr + it) et v3 (fr/it/es/pt/de) du
dépôt [covtl-pipeline](https://github.com/FBerthommier/covtl-pipeline)
vers un package autonome, avec deux ajouts majeurs : l'**anglais** et
les **niveaux de couverture**.

### Architecture en deux branches

* **Branch A — `covtl-pipeline-sandhi-hook`** : patch git léger du
  pipeline (stub `vtl_synth/utils/sandhi/`, option `--sandhi` /
  `--sandhi-mode`). Sans le package, le hook est l'identité PURE :
  sorties bit-identiques au pipeline sans patch (vérifié sur clone
  vierge `main` @ `41f6571`, 384 tests passés / 3 échecs
  pré-existants inchangés).
* **Branch B — `covtl-sandhi` (ce package)** : les règles complètes,
  six langues. S'installe soit par `pip install .` (le hook trouve
  alors `import sandhi`), soit en COPIANT le dossier `sandhi/` par
  dessus le stub `vtl_synth/utils/sandhi/`.

### Nouveautés

* **Niveaux de couverture** `off / minimal / standard / careful`
  (option `--sandhi`, défaut CLI `off`, défaut API `standard`) :
  filtre MONOTONE sur la table de chaque langue — le niveau ne
  change jamais la phonologie d'une règle qui tire, seulement la
  classe de paires qui ont le droit de tirer :
  * `minimal` — règles catégoriques, exceptionless : fr liaisons
    obligatoires (déterminants, pronoms, copules) ; it *d eufonico* +
    déclencheurs monosyllabiques du raddoppiamento ; es alternances
    y→e / o→u ; pt encadeamento après mots-outils ; de
    Glottalversatz devant le nom qui suit l'article ; en a→an ;
  * `standard` (recommandé, = v3 exact pour fr/it/es/pt/de) —
    ajoute les règles productives : fr classe courante (adverbes,
    prépositions, adjectifs antéposés…) ; it raddoppiamento complet
    (oxytons, come/dove/qualche) ; es enlace ; pt encadeamento
    partout + voicing EP ; de frontière devant tout mot lexical ; en
    onset linking / linking-r ;
  * `careful` — registre hyperarticulé : fr style soutenu (liaison
    après nom/adjectif pluriel, heuristique -s/-x documentée) ; de
    frontière aussi devant les mots-outils ; it/es/pt/en : careful =
    standard, **dit honnêtement, jamais silencieusement**.
* **Nouveau module anglais `en`** : a→an (test PHONÉTIQUE sur le
  token — « an hour », « a one way » corrects par construction) et
  onset linking dont le linking-r (« far away » → `fa.R@.we`,
  « car engine » → `ka.REn.dZ@n`), mesurés sur le CMUdict gateway du
  pipeline. Le r britannique non prévocalique étant déjà dans le
  token CMU (`faR`), le linking-r n'est PAS une règle séparée.
* **API package** : `apply_sandhi` (bas niveau, per-word keys),
  `apply_sandhi_text` (gateway monotone, modes `g2p`/`post`/`pre`),
  `sandhi_rewrite_text` (mode pre : l'orthographe réécrite pour le
  plan expressif), `apply_sandhi_sampa` (chemin expressif, jamais à
  travers une pause `%`), `sandhi_oracle`, `join_words_keys`,
  `decide_pair` par module de langue.
* **Data files éditables** `sandhi/data/*.txt` : vues des tables
  (h aspiré, déclencheurs RS, mots-outils pt, exemption glottale de)
  — une entrée par ligne, commentaires `#`, repli = table embarquée
  (le package reste importable sans eux).
* **Rétrocompatibilité v1–v3** : les fonctions `liaison_*` historiques
  gardent leur signature ; appelées sans niveau elles reproduisent
  EXACTEMENT le comportement du patch 5 langues (v3). Le patch v3 et
  ce package sont interchangeables sur les mêmes phrases.

### Invariants (testés)

* `off` → identité bit-à-bit ; un module ne modifie jamais une phrase
  sans paire ; jamais d'insertion à travers une pause ; la clé de
  sandhi est toujours une consonne (jamais un noyau — les plans F0 du
  patch prosody restent alignés) ; le moteur de synthèse n'est jamais
  touché.

### Limites connues (documentées dans chaque module)

* mode `pre` : couverture partielle (fr : pas de repli pour « est »,
  « petit », « plus »… ; de/en : le Glottalversatz et l'onset linking
  n'ont pas de graphie → no-op avec avertissement) ;
* sinalefa es / smoothing en : hors périmètre (supprimerait un noyau
  et désalignerait les plans F0) ;
* fr `careful` : la frontière nom/verbe n'étant pas marquée à l'écrit,
  le pluriel est une heuristique -s/-x hors terminaisons verbales.
