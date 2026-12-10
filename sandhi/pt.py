# SPDX-FileCopyrightText: 2026 Liaison patch contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# -*- coding: utf-8 -*-
"""
liaison_pt.py
=============
Portuguese sandhi module — **encadeamento** (resyllabification) +
**linking voicing** (s/S → z/Z), three optional modes (``off`` by
default).

The Portuguese sandhi is structurally that of Spanish (a final
consonant migrates to the onset) with ONE idiosyncratic variation:
the final consonant /s/ — palatal [ʃ] in pausal form in the
repository g2p (Lisbon convention: « os » → ``oS``, « amigos » →
``a.mi.guS``) — **voices** when it links: [ʃ] → [ʒ] (« os amigos »
→ [oʒɐˈmiɡuʃ] → ``o.Z@.mi.guS``; the alveolar variant [s] → [z] is
covered by the same table). Two cross-word phenomena that a
strictly word-by-word g2p cannot produce:

* **encadeamento**: the final consonant of W1 (s→S, r→R, l, d, z…)
  — coda of its last syllable in isolated form — becomes the
  **onset** of the first syllable of the vowel-initial W2: « os
  amigos » → ``o.Z@.mi.guS``; « ser útil » → ``se.Ru.til``; « mar
  azul » → ``ma.R@.zul``; « dos elefantes » → ``du.Ze.le.f@~teS``.
* **linking voicing** (EP/BP): the final /s/ voices before a vowel
  — table ``{S: Z, s: z}`` — mirror of the French voicing « les »
  → /le/ + /z/; the other consonants (R, l, d…) migrate unchanged.

Not handled (documented):

* atonic **élision** (« de água » → [dɐˈaɡwɐ]) — it WOULD DELETE a
  syllabic nucleus and misalign the F0 plans of the prosody patch
  (the framework invariant: a linking key is never a nucleus);
  moreover it is regional (colloquial BP);
* **progressive nasalization** (« um elefante » → [ũe...]: « um »
  ends in a nasal vowel ``u~``, with no migratory consonant — the
  pair stays without sandhi, which is the careful form).

Patch constraints (respected and tested on a clone):

  * **no modification of the synthesis engine** — the patch lives
    in the utils layer (text/g2p), like the prosody and fr/it/es
    liaison patches; the engine receives an ordinary SAMPA whose
    CV onsets of the linked words (``o.Z@.mi.guS``) are exactly the
    convention of its own Portuguese g2p;
  * **compatible with all languages** — the tables only apply to
    Portuguese word pairs; for any other profile the patch is
    inactive (warning + no-op);
  * **compatible with the prosody patch** (``--expressive``) and
    with the fr/it/es patches (disjoint profiles in the same
    registry): the encadeamento moves a CONSONANT (never a
    nucleus), so the nucleus indices of the F0 plans stay aligned;
    never across a pause (« % », « | », comma);
  * **independent of the previous g2p commits** — no import from
    ``g2p_pt``: the active g2p is only called through its public
    interface ``(text, warnings) -> str`` (``setlang`` profile),
    word by word. All the tables are fresh.

The three modes (option ``--liaison`` / ``Pipeline(liaison=...)``)
----------------------------------------------------------------------
1. ``pre``  — **before the g2p**: rewriting of the orthographic
   TEXT. W1 amputated of its final consonant (« os » → « o », «
   ser » → « se ») and W2 with a consonantized initial in the
   voiced LINKED form (« amigos » → « jamigos »: the « j » encodes
   the linked [ʒ], « útil » → « rútil »), each rewriting CHECKED by
   round-trip. Measured and accepted limits: the **atonic vowel
   reduction** of Portuguese (a/ǝ, e/ǝ, o/u — « as » → « a » read
   [a] against ``@S`` amputated to ``@``; « sol » → « so » read
   [su] against ``sO``) — documented tolerances, mirror of
   Spanish/Italian.
2. ``g2p`` — **inside the g2p layer** (RECOMMENDED): sandhi-aware
   Portuguese gateway — the base g2p is queried word by word
   (oracle), the pairs are merged at the SAMPA level with the
   voiced consonant in ONSET position: « os amigos » →
   ``o.Z@.mi.guS``. Without a pair, output bit-identical to the
   g2p.
3. ``post`` — **after the g2p**: pure SAMPA post-processor. The g2p
   stays fully intact; the patch aligns the tokens word by word
   onto the produced SAMPA (including the breathed SAMPA « % » of
   the expressive plan) and moves the consonant at word-word
   boundaries. NEVER inserts across a pause. As in Spanish, the
   encadeamento is a DISPLACEMENT (two slots rewritten) — the g2p
   and post modes produce identical outputs (the oracle being the
   identity), the difference is architectural.

Invariants
----------
* ``liaison=off`` → outputs bit-identical to the pipeline without
  the patch;
* a mode never modifies a sentence without a sandhi pair;
* encadeamento only if W1 ends in a SIMPLE consonant (never a
  glide, never a vocalized nasal ``u~``/``@~``), only if W2 begins
  with a vowel; never across a pause.

Phonological references (fresh tables): M. H. M. Mateus,
E. d'Andrade, « The Phonology of Portuguese » (OUP, 2000) —
encadeamento, linking voicing; J. M. Câmara, « Estrutura da Língua
Portuguesa » (Vozes, 1970); Luís, C. « Sandhi in European
Portuguese » proc. SST 2002. TTS usage: the linked consonant is
the onset of the following syllable (convention of the
repository's Portuguese g2p).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Callable, Dict, FrozenSet, List, Optional, Tuple

# --- covtl-sandhi levels (Branch B package; standalone copies of the
#     v3 patch import nothing and use the embedded fallback) --------
try:
    from .base import (LEVEL_CAREFUL, LEVEL_MINIMAL, LEVEL_STANDARD,
                       level_rank, load_wordlist)
except ImportError:                                    # pragma: no cover
    LEVEL_MINIMAL, LEVEL_STANDARD, LEVEL_CAREFUL = 1, 2, 3

    def level_rank(level: str) -> int:
        return {'off': 0, 'minimal': 1, 'standard': 2,
                'careful': 3}[str(level or 'off').lower()]

    def load_wordlist(filename, fallback):
        return fallback


def _rank(level) -> int:
    """Effective rank: ``None`` = standard (exact v3 behavior,
    bit-identical to the 5-language patch)."""
    return LEVEL_STANDARD if level is None else level_rank(level)

__all__ = [
    'LIAISON_MODES',
    'LIAISON_LANGS',
    'apply_liaison_pre',
    'liaison_g2p',
    'apply_liaison_post',
    'liaison_oracle',
    'supports_liaison',
    'plan_pairs',
]

#: Modes accepted by the option.
LIAISON_MODES: Tuple[str, ...] = ('off', 'pre', 'g2p', 'post')

#: Supported languages (the sandhi handled here is that of Portuguese).
LIAISON_LANGS: FrozenSet[str] = frozenset({'pt'})

G2PCallable = Callable[..., str]


# ===========================================================================
# 1. Fresh phonological tables
# ===========================================================================

#: Vowels of the engine SAMPA (test "vocalic token onset").
_TOK_VOWELS = frozenset('aeiouyEO269@2')

#: Multi-character SAMPA keys.
_TOKEN_PAIRS = ('tS', 'dZ')

#: Linking voicing (EP/BP): the final /s/ voices before a vowel —
#: palatal variant of the g2p (S=[ʃ] → Z=[ʒ], Lisbon convention)
#: AND alveolar variant (s → z).
_LINK_VOICING: Dict[str, str] = {'S': 'Z', 's': 'z'}

#: Spelling of the linked consonant for the pre mode: Z → « j »
#: (jato, jamigos), z → « z », R → « r », other consonants →
#: themselves. None = not writable.
_LINK_SPELLING: Dict[str, str] = {
    'Z': 'j', 'z': 'z', 'R': 'r', 'r': 'r', 'l': 'l', 'n': 'n',
    'd': 'd', 't': 't', 'm': 'm', 'v': 'v', 'f': 'f', 'b': 'b',
    'g': 'g', 'p': 'p', 'k': 'k', 's': 'z', 'S': 'j',
}

#: Portuguese atonic vowel reduction, tolerated for the round-trip
#: of the pre mode (the pseudo-word goes through the RULES, the
#: right word through the LEXICON): « jamigos » → ``Za.mi.goS``
#: vs ``Z@.mi.guS``, « se » → ``s@`` vs ``se`` amputated from
#: ``seR``. Pairs (want, got).
_PRE_TOLERANCE = frozenset({
    ('@', 'a'), ('a', '@'), ('e', '@'), ('@', 'e'),
    ('o', 'u'), ('u', 'o'), ('O', 'u'), ('O', 'o'),
})


def _token_keys(tok: str) -> List[str]:
    """Connected token → list of keys (affricates 'tS'/'dZ' kept)."""
    keys: List[str] = []
    for group in tok.split('.'):
        i = 0
        while i < len(group):
            two = group[i:i + 2]
            if two in _TOKEN_PAIRS:
                keys.append(two)
                i += 2
                continue
            keys.append(group[i])
            i += 1
    return keys


def _split_final_consonant(tok1: str) -> Optional[Tuple[str, str]]:
    """(rest, consonant) if the last syllable of tok1 ends in a
    single movable consonant, else None.

    'oS' → ('o', 'S'); 'seR' → ('se', 'R'); 'duS' → ('du', 'S');
    'maR' → ('ma', 'R'). None if the token ends in a vowel or a
    nasal vowel ('u~', '@~j', 'ko~': the final nasal is VOCALIZED
    in Portuguese — no migratory consonant), a glide, or if the
    amputation would leave a syllable without a nucleus."""
    if not tok1:
        return None
    last = tok1.split('.')[-1]
    keys = _token_keys(last)
    if len(keys) < 2:
        return None
    c = keys[-1]
    if len(c) != 1 or c in ('j', 'w', 'ɥ', '~'):
        return None
    if c in _TOK_VOWELS:
        return None
    rest_last = ''.join(keys[:-1])
    if not any(k in _TOK_VOWELS for k in keys[:-1]):
        return None
    head = tok1.rsplit('.', 1)[0] if '.' in tok1 else ''
    rest = f'{head}.{rest_last}' if head else rest_last
    return rest, c


def _starts_with_vowel(tok2: str) -> bool:
    """W2 begins with a SAMPA vowel (vocalic onset)."""
    if not tok2:
        return False
    first = _token_keys(tok2.split('.')[0])
    return bool(first) and first[0] in _TOK_VOWELS


#: Function words (closed class): the encadeamento after them is
#: categorical → MINIMAL level. After any other W1 (lexical word),
#: the encadeamento is productive → STANDARD. The /s/→[z] voicing
#: is part of the encadeamento RULE itself (the level is a COVERAGE
#: filter, never a phonology change — cf. base.py). Editable view:
#: sandhi/data/pt_function_words.txt.
_FUNC_WORDS: FrozenSet[str] = load_wordlist(
    'pt_function_words.txt', frozenset({
        # articles / determiners / atonic pronouns
        'o', 'a', 'os', 'as', 'um', 'uma', 'uns', 'umas',
        'do', 'da', 'dos', 'das', 'no', 'na', 'nos', 'nas',
        'meu', 'minha', 'meus', 'minhas', 'teu', 'tua',
        'seu', 'sua', 'seus', 'suas',
        'ele', 'ela', 'eles', 'elas', 'eu', 'tu',
        'me', 'te', 'se', 'lhe', 'lhes', 'nos', 'vos',
        # prepositions / conjunctions / relatives
        'de', 'em', 'por', 'para', 'com', 'sem', 'sob',
        'sobre', 'entre', 'ate', 'até', 'e', 'ou', 'mas',
        'que', 'se', 'como', 'quando', 'onde', 'porque',
        'este', 'esta', 'esse', 'essa', 'isto', 'isso',
        'aquele', 'aquela', 'aquilo',
    }))


def _link_key(cons: str) -> str:
    """Linked consonant: voiced form if /s/, unchanged otherwise."""
    return _LINK_VOICING.get(cons, cons)


# ===========================================================================
# 2. Text splitting (fresh mirror of the conventions of g2p_pt:
#    sentence [.!?;:]+ → '|', comma → ' ', words
#    [A-Za-zÁÀÂÃÇÉÊÍÓÔÕÚáàâãçéêíóôõú]+)
# ===========================================================================

_SENT_SPLIT = re.compile(r'[.!?;:]+\s*')
_COMMA_SPLIT = re.compile(r'\s*[,–—]\s*')
_WORD_SPLIT = re.compile(r"[A-Za-zÁÀÂÃÇÉÊÍÓÔÕÚáàâãçéêíóôõú]+")
_GAP_SENT = re.compile(r'[.!?;:]')
_GAP_COMMA = re.compile(r'[,–—]')


def _norm(text: str) -> str:
    """NFC, typographic apostrophes, strip (minimal mirror)."""
    text = unicodedata.normalize('NFC', text or '')
    return text.replace('’', "'").strip()


# ===========================================================================
# 3. Oracle: per-word of the active g2p (identity — repository lexicon)
# ===========================================================================

def liaison_oracle(word: str, g2p: G2PCallable,
                   _cache: Optional[Dict[str, str]] = None) -> str:
    """SAMPA token of a word: per-word of the active g2p (lexicon →
    exceptions → rules).

    The Portuguese per-word is backed by the repository lexicon and
    measured exact on a clone (« os » → ``oS``, « amigos » →
    ``a.mi.guS``, « ser » → ``seR``…): the oracle is the identity.
    The function exists for the symmetry of the architecture (and
    for the day a correction is needed)."""
    if _cache is not None:
        cached = _cache.get(word)
        if cached is not None:
            return cached
    low = word.lower()
    try:
        tok = (g2p(low, warnings=None) or '').strip()
    except Exception:
        tok = ''
    if _cache is not None:
        _cache[low] = tok
    return tok


def supports_liaison(lang: str) -> bool:
    """Is the sandhi module active for this language?"""
    return (lang or '').lower() in LIAISON_LANGS


# ===========================================================================
# 4. Decision shared by the three modes
# ===========================================================================

class _Pair:
    __slots__ = ('i', 'w1', 'w2', 'kind', 'insert', 'tok1', 'tok2')

    def __init__(self, i: int, w1: str, w2: str, kind: str,
                 insert: str, tok1: str, tok2: str):
        self.i = i
        self.w1, self.w2 = w1, w2
        self.kind = kind          # 'link' (encadeamento + voicing)
        self.insert = insert      # linked consonant (voiced if /s/)
        self.tok1, self.tok2 = tok1, tok2


def _decide(w1: str, w2: str, tok1: str,
            tok2: str) -> Optional[Tuple[str, str]]:
    """(kind, insert) if the pair (W1, W2) carries an encadeamento,
    else None: W2 vowel-initial (token) AND last syllable of W1
    with a simple consonantal final → ('link', consonant voiced if
    /s/, unchanged otherwise)."""
    if not tok1 or not tok2:
        return None
    if _starts_with_vowel(tok2):
        split = _split_final_consonant(tok1)
        if split:
            return ('link', _link_key(split[1]))
    return None


def _pair_level(w1: str, decision: Tuple[str, str]) -> int:
    """Minimal level of application of the rule that fired."""
    return (LEVEL_MINIMAL if w1.lower() in _FUNC_WORDS
            else LEVEL_STANDARD)


def _decide_level(w1: str, w2: str, tok1: str, tok2: str,
                  level: str = None) -> Optional[Tuple[str, str]]:
    """v3 decision FILTERED by the covtl-sandhi coverage level."""
    rank = _rank(level)
    decision = _decide(w1, w2, tok1, tok2)
    if decision and _pair_level(w1, decision) <= rank:
        return decision
    return None


def plan_pairs(text: str, g2p: G2PCallable, level: str = None
               ) -> List[Tuple[List[str], List[Optional[_Pair]]]]:
    """Plan of the pairs, SENTENCE by SENTENCE (mirror of the ' | '
    of the SAMPA).

    Returns a list of sentences; each sentence is a list of parts
    (commas); each part is (words, pairs_by_index) — ``pairs[k]``
    describes the pair (word k, word k+1) if sandhi, else None.
    Words with an empty token stay in the list but never form a
    pair; the last slot of each part is None (a comma never links).

    ``level`` (covtl-sandhi): monotone COVERAGE filter —
    ``None``/``'standard'`` = exact v3 behavior, ``'minimal'`` =
    encadeamento after function words only, ``'careful'`` =
    standard (no register-dependent rule in Portuguese).
    """
    text = _norm(text)
    cache: Dict[str, str] = {}
    sentences: List[Tuple[List[str], List[Optional[_Pair]]]] = []
    for sentence in _SENT_SPLIT.split(text):
        sentence = (sentence or '').strip()
        if not sentence:
            continue
        parts: List[Tuple[List[str], List[Optional[_Pair]]]] = []
        for part in _COMMA_SPLIT.split(sentence):
            part = (part or '').strip()
            if not part:
                continue
            words = _WORD_SPLIT.findall(part)
            if not words:
                continue
            toks = [liaison_oracle(w, g2p, cache) for w in words]
            pairs: List[Optional[_Pair]] = [None] * len(words)
            for k in range(len(words) - 1):
                decision = _decide_level(words[k], words[k + 1],
                                         toks[k], toks[k + 1], level)
                if decision:
                    pairs[k] = _Pair(k, words[k], words[k + 1],
                                     decision[0], decision[1],
                                     toks[k], toks[k + 1])
            parts.append((words, pairs))
        if parts:
            sentences.append(parts)
    return sentences


def _word_core(tok: str, pair_out: Optional['_Pair']) -> str:
    """SAMPA emission of the word: token amputated of its final
    consonant if it carries an outgoing encadeamento, intact token
    otherwise."""
    if pair_out is not None:
        split = _split_final_consonant(tok)
        if split:
            return split[0]
    return tok


def _merge_group(words: List[str], toks: List[str],
                 pairs: List[Optional[_Pair]], start: int,
                 end: int) -> str:
    """SAMPA merge of a group of chained words [start, end]
    (boundaries included): SEGMENT BY SEGMENT reconstruction —
    each word emits (linked consonant received from the incoming
    pair) + (amputated/intact token), the words of the group being
    joined by '.'.

    Chain « os amigos antigos »: 'o' + '.' + 'Z@.mi' + '.' +
    'guS'... each pair composes — impossible by offset shifts: the
    encadeamento amputates the left token."""
    pieces: List[str] = []
    for i in range(start, end + 1):
        pin = pairs[i - 1] if i > start else None
        prefix = pin.insert if pin is not None else ''
        pieces.append(prefix + _word_core(
            toks[i], pairs[i] if i < end else None))
    return '.'.join(pieces)


# ===========================================================================
# 5. PRE mode — orthographic rewriting (before the g2p)
# ===========================================================================

def _strip_final_cons_spelling(w1: str) -> Optional[str]:
    """W1 amputated of its written final consonant: « os » → « o »,
    « ser » → « se », « paz » → « pa ». None if the amputation is
    hopeless (one-letter word)."""
    if len(w1) < 2 or w1[-1].lower() not in 'snrdlzcztbfpmkgqhvx':
        return None
    return w1[:-1]


def _add_initial_cons_spelling(w2: str, link: str) -> Optional[str]:
    """W2 with a consonantized initial in the LINKED form: « amigos »
    → « jamigos » (linked Z=[ʒ] encoded « j »), « útil » → « rútil »
    (R migrates). None if the linked key has no spelling."""
    if not w2:
        return None
    sp = _LINK_SPELLING.get(link)
    if not sp:
        return None
    return sp + w2


def _keys_match(got: List[str], want: List[str]) -> bool:
    if len(got) != len(want):
        return False
    return all(g == w or (w, g) in _PRE_TOLERANCE
               for g, w in zip(got, want))


def apply_liaison_pre(text: str, g2p: G2PCallable,
                      warnings: Optional[list] = None,
                      level: str = None) -> str:
    """``pre`` mode: rewrites the TEXT so that the unmodified g2p
    produces the sandhi.

    Encadeamento: W1 amputated (« os » → « o ») and W2 with a
    consonantized initial in the voiced linked form (« amigos » →
    « jamigos »), each rewriting CHECKED by round-trip up to the
    atonic vowel reduction tolerances (a/ǝ, e/ǝ, o/u). A word
    shared by two chained pairs composes its edits; a failed check
    leaves the WHOLE CHAIN without sandhi (never a wrong form,
    never an orphan word).

    Returns the rewritten text (identical when no pair finds its
    encoding)."""
    own = warnings is None
    if own:
        warnings = []
    text = _norm(text)
    if not text:
        return text
    cache: Dict[str, str] = {}

    spans = [(m.start(), m.end(), m.group(0))
             for m in _WORD_SPLIT.finditer(text)]
    # 1. decisions per pair (pause → no pair)
    decisions: List[Optional[Tuple[str, str]]] = [None] * len(spans)
    for k in range(len(spans) - 1):
        s1, e1, w1 = spans[k]
        s2, e2, w2 = spans[k + 1]
        gap = text[e1:s2]
        if _GAP_SENT.search(gap) or _GAP_COMMA.search(gap):
            continue
        tok1 = liaison_oracle(w1, g2p, cache)
        tok2 = liaison_oracle(w2, g2p, cache)
        decisions[k] = _decide_level(w1, w2, tok1, tok2, level)

    # 2. composed spelling GROUP BY GROUP (all-or-nothing per
    #    chain: if ONE word of the chain has no encoding, the
    #    WHOLE chain stays unedited)
    new_words: List[Optional[str]] = [None] * len(spans)

    def _build_word(k: int) -> Optional[str]:
        """Rewritten spelling of word k (None = intact, '' = failure)."""
        w = spans[k][2]
        tok = liaison_oracle(w, g2p, cache)
        pin = decisions[k - 1] if k > 0 else None   # incoming pair
        pout = decisions[k]                          # outgoing pair
        prefix = pin[1] if pin is not None else ''
        amput = ''
        if pout is not None:
            split = _split_final_consonant(tok)
            amput = split[1] if split else ''
        if not prefix and not amput:
            return None               # intact word — no edit
        out_w: Optional[str] = w
        if prefix:
            out_w = _add_initial_cons_spelling(w, prefix)
            if out_w is None:
                warnings.append(
                    f"liaison-pt pre: pas d'orthographe pour la "
                    f"consonne liée {prefix!r} devant {w!r} — chaîne "
                    f"non liée en mode pre (utiliser g2p ou post)")
                return ''
            if amput:
                out_w = _strip_final_cons_spelling(out_w)
        elif amput:
            out_w = _strip_final_cons_spelling(w)
        if not out_w:
            warnings.append(
                f"liaison-pt pre: pas d'amputation pour {w!r} — "
                f"chaîne non liée en mode pre")
            return ''
        if out_w == w:
            return None
        # round-trip: g2p(out_w) must render [prefix] + amputated
        # token (up to the atonic reduction tolerances)
        want: List[str] = []
        if prefix:
            want.append(prefix)
        want.extend(_token_keys(tok)[:-1] if amput else _token_keys(tok))
        got = (g2p(out_w, warnings=None) or '').strip()
        if not _keys_match(_token_keys(got), want):
            warnings.append(
                f"liaison-pt pre: aller-retour échoué pour {out_w!r} "
                f"({got!r}) — chaîne non liée en mode pre")
            return ''
        return out_w

    # groups = chains of consecutive pairs (pause = break);
    # None = word without edit (OK), '' = failure (the whole chain
    # stays without sandhi)
    k = 0
    while k < len(spans):
        j = k
        while j + 1 < len(spans) and decisions[j] is not None:
            j += 1
        if j > k:                     # chain [k..j]: all-or-nothing
            built = [_build_word(x) for x in range(k, j + 1)]
            if all(b != '' for b in built):
                for x, b in enumerate(built):
                    new_words[k + x] = b
        k = j + 1

    if all(nw is None for nw in new_words):
        return text
    out = text
    for (s, e, w), nw in sorted(zip(spans, new_words),
                                key=lambda t: t[0][0], reverse=True):
        if nw is not None:
            out = out[:s] + nw + out[e:]
    return out


# ===========================================================================
# 6. G2P / POST modes — merge at the SAMPA level
# ===========================================================================

def _find_slot(content: str, tok: str, from_pos: int) -> int:
    """Search ``tok`` in ``content`` as a slot delimited by word
    separators ('.' or ' ') from ``from_pos``; -1 if absent."""
    if not tok:
        return -1
    start = from_pos
    while True:
        idx = content.find(tok, start)
        if idx < 0:
            return -1
        before = content[idx - 1] if idx > 0 else '.'
        end = idx + len(tok)
        after = content[end] if end < len(content) else '.'
        if before in ('.', ' ') and after in ('.', ' '):
            return idx
        start = idx + 1


def apply_liaison_post(text: str, sampa: str, g2p: G2PCallable,
                       warnings: Optional[list] = None,
                       token_view: str = 'base',
                       replace_tokens: bool = False,
                       level: str = None) -> str:
    """Merge the sandhi pairs into an already produced SAMPA.

    Params
    ------
    sampa : SAMPA of the g2p (monotone) or of the expressive plan
        (« % » and « | » markers present).
    token_view / replace_tokens: architectural symmetry with the
        fr/it/es patches — the Portuguese oracle being the
        identity, the two views coincide; the encadeamento being a
        DISPLACEMENT, the two slots of each pair are always
        rewritten.

    Never an insertion across a pause (gap ≠ '.' / ' '); when the
    alignment of a sentence fails, it is returned unchanged.
    """
    own = warnings is None
    if own:
        warnings = []
    if not sampa or not (text or '').strip():
        return sampa
    planned = plan_pairs(text, g2p, level=level)
    if not planned:
        return sampa
    sentences = sampa.split(' | ')
    if len(sentences) != len(planned):
        warnings.append('liaison-pt: structure SAMPA inattendue — no-op')
        return sampa

    out_sentences: List[str] = []
    for sent, parts in zip(sentences, planned):
        words: List[str] = []
        pairs: List[Optional[_Pair]] = []
        for p_words, p_pairs in parts:
            words.extend(p_words)
            pairs.extend(p_pairs)
        merged, ok = _merge_sentence(sent, words, pairs, g2p)
        if not ok:
            warnings.append('liaison-pt: alignement SAMPA échoué — '
                            'phrase laissée inchangée')
        out_sentences.append(merged)
    return ' | '.join(out_sentences)


def _merge_sentence(sent: str, words: List[str],
                    pairs: List[Optional[_Pair]],
                    g2p: G2PCallable) -> Tuple[str, bool]:
    """Align the tokens of the sentence then reconstruct by
    SEGMENTS.

    1. sequential alignment: each word (non-empty token) occupies
       a slot delimited by '.' / ' '; the alignment must consume
       the sentence exactly (empty remainder outside '%').
    2. reconstruction: consecutive words joined by a pair form a
       GROUP merged by ``_merge_group``; the words outside groups
       and the pauses are copied verbatim."""
    cache: Dict[str, str] = {}

    def view(w: str) -> str:
        return liaison_oracle(w, g2p, cache)

    # 1. slots
    slots: List[Tuple[int, int]] = []
    token_words: List[int] = []
    pos = 0
    for wi, w in enumerate(words):
        tok = view(w)
        if not tok:
            continue
        idx = _find_slot(sent, tok, pos)
        if idx < 0:
            return sent, False
        slots.append((idx, idx + len(tok)))
        token_words.append(wi)
        pos = idx + len(tok)
    if sent[pos:].strip(' %'):
        return sent, False

    # 2. groups (the inter-word separator of the pt g2p is '.');
    #    a pair is merged only if the gap is a separator
    tok_of = {wi: slots[k] for k, wi in enumerate(token_words)}
    toks = [view(w) for w in words]
    segments: List[Tuple[int, int, str]] = []
    k = 0
    n_tok = len(token_words)
    while k < n_tok:
        j = k
        while j + 1 < n_tok:
            wi, wj = token_words[j], token_words[j + 1]
            pair = pairs[wi] if wi < len(pairs) else None
            if pair is None or wj != wi + 1:
                break
            gap = sent[tok_of[wi][1]:tok_of[wj][0]]
            if gap not in ('.', ' '):
                break                    # '%' / '|' / ',': pause
            j += 1
        if j > k:
            group_words = [token_words[x] for x in range(k, j + 1)]
            segments.append((k, j, _merge_group(
                words, toks, pairs,
                group_words[0], group_words[-1])))
        else:
            wi = token_words[k]
            segments.append((k, k, sent[tok_of[wi][0]:tok_of[wi][1]]))
        k = j + 1

    # 3. reconstruction: original gaps/pauses copied verbatim
    out = ''
    pos = 0
    for a, b, txt in segments:
        out += sent[pos:slots[a][0]]
        out += txt
        pos = slots[b][1]
    out += sent[pos:]
    return out, True


def liaison_g2p(text: str, g2p: G2PCallable,
                warnings: Optional[list] = None,
                level: str = None) -> str:
    """``g2p`` mode: sandhi-aware Portuguese gateway.

    The base g2p first produces the SAMPA (bit-identical without a
    pair), then the pairs are merged with the oracle tokens — the
    Portuguese oracle being the identity, the merge amounts to the
    voiced displacement, but the architectural path stays that of
    the French patch."""
    own = warnings is None
    if own:
        warnings = []
    base = g2p(_norm(text), warnings=warnings)
    if not base:
        return base
    return apply_liaison_post(
        text, base, g2p, warnings=warnings,
        token_view='base', replace_tokens=True, level=level)


# ===========================================================================
# 7. covtl-sandhi API — levels + decide_pair (Branch B)
# ===========================================================================

def sandhi_oracle(word: str, g2p: G2PCallable) -> str:
    """covtl-sandhi alias of :func:`liaison_oracle` (per-word)."""
    return liaison_oracle(word, g2p)


def decide_pair(w1: str, w2: str, tok1: str, tok2: str,
                first_in_part: bool = False,
                level: str = 'standard') -> Optional[Tuple[str, str]]:
    """Low-level decision for ONE pair (``apply_sandhi`` API of the
    package): ``(new_tok1, new_tok2)`` if sandhi, else None.
    Displacement with voicing: the left slot is amputated, the
    right one receives the linked key in onset — ``('os',
    'a.mi.guS', 'oS', 'a.mi.guS')`` → ``('o', 'Za.mi.guS')``.
    """
    decision = _decide_level(w1, w2, tok1, tok2, level)
    if not decision:
        return None
    split = _split_final_consonant(tok1)
    if not split:
        return None
    return (split[0], decision[1] + tok2)

def sandhi_g2p(text: str, g2p: G2PCallable, level: str = 'standard',
               warnings: Optional[list] = None) -> str:
    """covtl-sandhi alias of :func:`liaison_g2p` (g2p mode, with
    coverage level)."""
    return liaison_g2p(text, g2p, warnings=warnings, level=level)


def apply_sandhi_pre(text: str, g2p: G2PCallable,
                     level: str = 'standard',
                     warnings: Optional[list] = None) -> str:
    """covtl-sandhi alias of :func:`apply_liaison_pre` (pre mode,
    with coverage level)."""
    return apply_liaison_pre(text, g2p, warnings=warnings, level=level)


def apply_sandhi_post(text: str, sampa: str, g2p: G2PCallable,
                      level: str = 'standard',
                      warnings: Optional[list] = None,
                      token_view: str = 'base',
                      replace_tokens: bool = False) -> str:
    """covtl-sandhi alias of :func:`apply_liaison_post` (post mode,
    with coverage level)."""
    return apply_liaison_post(text, sampa, g2p, warnings=warnings,
                              token_view=token_view,
                              replace_tokens=replace_tokens,
                              level=level)
