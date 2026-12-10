# SPDX-FileCopyrightText: 2026 Liaison patch contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# -*- coding: utf-8 -*-
"""
liaison_de.py
=============
German boundary module — **Glottalversatz** (glottal stop before a
vowel initial), three optional modes (``off`` by default). It is
the "anti-liaison" member of the framework: where French inserts a
latent consonant and Spanish moves a final consonant, German
MARKS the word boundary.

**Glottalversatz (Knacklaut)**: before a vowel-initial lexical
word, careful German sets a glottal stop (re-articulation) instead
of linking — « ein Apfel » → [aɪn ˈʔapfəl], « der alte Mann » →
[deːɐ̯ ˈʔaltə ˈman], « ich esse ein Apfel » → [ɪç ˈʔɛsə aɪn
ˈʔapfəl]. The repository's base g2p joins ALL adjacent words with
« . » (maximal coarticulation: ``ajn.a.pf@l`` = [aɪ.na.pfəl] —
smooth, non standard). FUNCTION words with a vowel initial (ein,
und, es, ich, in, auf, auch…) remain smoothly linked in casual
speech (« und auch » → [ʊnt‿aʊx]): the module therefore inserts
the boundary only before LEXICAL words (noun, verb, adjective,
adverb — closed exemption class).

**Engine encoding**: the glottal stop [ʔ] is NOT a phoneme of the
engine inventory (``ALL_PHONEME_KEYS`` has no ``?``). The module
encodes it as a WORD BOUNDARY: replacing the syllabic link « . »
with a space — the space is the native word separator of the
engine SAMPA (the French g2p uses it: ``mO~ a.mi``), where the
engine produces a re-articulation (inter-word gap), the standard
realization of glottal boundaries in systems without a /ʔ/
phoneme. Documented as an engine constraint, with no modification
of the engine whatsoever.

Patch constraints (respected and tested on a clone):

  * **no modification of the synthesis engine** — the patch lives
    in the utils layer (text/g2p), like the prosody and fr/it/es/
    pt liaison patches; the engine receives an ordinary SAMPA;
  * **compatible with all languages** — the tables only apply to
    German word pairs; for any other profile the patch is inactive
    (warning + no-op);
  * **compatible with the prosody patch** (``--expressive``) and
    with the fr/it/es/pt patches (disjoint profiles): the inserted
    boundary adds or removes NO syllabic NUCLEUS (it separates
    existing consonants/vowels), so the nucleus sequence of the F0
    plans stays aligned; never across a pause (« % », « | »,
    comma) — and the boundary is inserted only where the g2p had
    put a « . » link;
  * **independent of the previous g2p commits** — no import from
    ``g2p_de``: the active g2p is only called through its public
    interface ``(text, warnings) -> str`` (``setlang`` profile),
    word by word. All the tables are fresh.

The three modes (option ``--liaison`` / ``Pipeline(liaison=...)``)
----------------------------------------------------------------------
1. ``pre``  — **before the g2p**: NO German spelling encodes the
   glottal stop (unlike the French respelling or the Spanish y→e
   alternation). The ``pre`` mode is therefore structurally
   INACTIVE for German: no-op + explicit warning. This is the
   third point of the architecture comparison: the pre mode can
   only do what the spelling encodes — French (partial), Italian
   (partial), Spanish (full alternation, partial enlace),
   Portuguese (partial), German (nothing).
2. ``g2p`` — **inside the g2p layer** (RECOMMENDED): boundary-
   aware German gateway — the base g2p produces the SAMPA
   (bit-identical without a pair), the module inserts the word
   boundary before each vowel-initial lexical word: « ein Apfel »
   → ``ajn a.pf@l``. Without a pair, output bit-identical.
3. ``post`` — **after the g2p**: pure SAMPA post-processor (same
   edition on the monotone SAMPA or on the breathed SAMPA « % »
   of the expressive plan). The German oracle being the identity,
   g2p and post produce identical outputs — the difference is
   architectural (mirror of Spanish/Portuguese).

Invariants
----------
* ``liaison=off`` → outputs bit-identical to the pipeline without
  the patch;
* a mode never modifies a sentence without a vowel-initial lexical
  word;
* boundary only if W2 begins with a SAMPA vowel AND does not
  belong to the closed class of function words; never across a
  pause.

Phonological references (fresh tables): P. Eisenberg, « Grundriss
der deutschen Grammatik. Der Laut » (Metzler); K. Kohler, «
Glottal stops and glottal friction in German and other languages
» (JIPA 1994) — Glottalversatz before a lexical vowel onset;
Duden, « Aussprachewörterbuch » (Bd. 6). TTS usage: word boundary
= re-articulation (the engine has no /ʔ/ phoneme, cf.
``constants.ALL_PHONEME_KEYS``).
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

#: Supported languages (the sandhi handled here is that of German).
LIAISON_LANGS: FrozenSet[str] = frozenset({'de'})

G2PCallable = Callable[..., str]


# ===========================================================================
# 1. Fresh phonological tables
# ===========================================================================

#: Vowels of the engine SAMPA (test "vocalic token onset").
_TOK_VOWELS = frozenset('aeiouyEO269@2')

#: Multi-character SAMPA keys.
_TOKEN_PAIRS = ('tS', 'dZ')

#: FUNCTION words with a vowel initial (closed class): smooth
#: linking in casual speech — NO glottal stop before them.
#: Articles/determiners (ein-), pronouns (personal, possessive),
#: conjunctions, prepositions and common particles. LEXICAL words
#: (noun, verb, adjective, adverb) take the boundary. Editable
#: view: sandhi/data/de_glottal_exempt.txt (fallback = the
#: embedded table).
_GLOTTAL_EXEMPT: FrozenSet[str] = load_wordlist(
    'de_glottal_exempt.txt', frozenset({
    # articles / determiners
    'ein', 'eine', 'einen', 'einem', 'einer', 'eines',
    # personal and possessive pronouns
    'ich', 'er', 'es', 'ihn', 'ihm', 'ihnen', 'ihr', 'ihre',
    'ihren', 'ihrem', 'ihres', 'euch', 'euer', 'uns',
    # conjunctions
    'und', 'oder', 'aber', 'ob',
    # prepositions
    'in', 'im', 'an', 'am', 'auf', 'aus', 'über', 'unter', 'ohne',
    # particles
    'auch',
}))

#: Determiners / articles (closed class): the glottal boundary
#: before the NOUN following the article is the categorical core
#: of the Glottalversatz → MINIMAL level (« ein Apfel », « das ist
#: ein Ei »). Before any other vowel-initial lexical word:
#: STANDARD. ``careful`` = hyperarticulation: the boundary also
#: applies before function words (no more exemption).
_DETERMINERS: FrozenSet[str] = frozenset({
    'der', 'die', 'das', 'den', 'dem', 'des',
    'ein', 'eine', 'einen', 'einem', 'einer', 'eines',
    'kein', 'keine', 'keinen', 'keinem', 'keiner', 'keines',
    'mein', 'meine', 'dein', 'deine', 'sein', 'seine',
    'ihr', 'ihre', 'unser', 'unsere', 'euer', 'eure',
    'dieser', 'diese', 'dieses', 'jeder', 'jede', 'jedes',
    'welcher', 'welche', 'welches', 'alle', 'mancher',
})


def _starts_with_vowel(tok2: str) -> bool:
    """W2 begins with a SAMPA vowel (vocalic onset)."""
    if not tok2:
        return False
    first = _token_keys(tok2.split('.')[0])
    return bool(first) and first[0] in _TOK_VOWELS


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


# ===========================================================================
# 2. Text splitting (fresh mirror of the conventions of g2p_de:
#    sentence [.!?;:]+ → '|', comma → ' ', words [A-Za-zÄÖÜäöüß]+)
# ===========================================================================

_SENT_SPLIT = re.compile(r'[.!?;:]+\s*')
_COMMA_SPLIT = re.compile(r'\s*[,–—]\s*')
_WORD_SPLIT = re.compile(r"[A-Za-zÄÖÜäöüß]+")
_GAP_SENT = re.compile(r'[.!?;:]')
_GAP_COMMA = re.compile(r'[,–—]')


def _norm(text: str) -> str:
    """NFC, typographic apostrophes, strip (minimal mirror)."""
    text = unicodedata.normalize('NFC', text or '')
    return text.replace('’', "'").strip()


# ===========================================================================
# 3. Oracle: per-word of the active g2p (identity)
# ===========================================================================

def liaison_oracle(word: str, g2p: G2PCallable,
                   _cache: Optional[Dict[str, str]] = None) -> str:
    """SAMPA token of a word: per-word of the active g2p (lexicon →
    exceptions → rules), measured exact on a clone (« ein » →
    ``ajn``, « Apfel » → ``a.pf@l``, « esse » → ``E.s@``): the
    oracle is the identity — the symmetry of the architecture is
    preserved."""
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
        self.kind = kind          # 'glottal' (word boundary)
        self.insert = insert      # ' ' (engine word boundary)
        self.tok1, self.tok2 = tok1, tok2


def _decide(w1: str, w2: str, tok1: str, tok2: str,
            include_function_words: bool = False
            ) -> Optional[Tuple[str, str]]:
    """(kind, insert) if the pair (W1, W2) carries a
    Glottalversatz, else None: W2 vowel-initial (token) AND W2 a
    LEXICAL word (outside the closed class of function words) →
    ('glottal', ' ').

    ``include_function_words`` (``careful`` level,
    hyperarticulation): the boundary also applies before function
    words — the exemption is lifted.
    """
    if not tok1 or not tok2:
        return None
    if w2.lower() in _GLOTTAL_EXEMPT \
            and not include_function_words:
        return None
    if _starts_with_vowel(tok2):
        return ('glottal', ' ')
    return None


def _pair_level(w1: str, decision: Tuple[str, str]) -> int:
    """Minimal level of application of the rule that fired."""
    return (LEVEL_MINIMAL if w1.lower() in _DETERMINERS
            else LEVEL_STANDARD)


def _decide_level(w1: str, w2: str, tok1: str, tok2: str,
                  level: str = None) -> Optional[Tuple[str, str]]:
    """v3 decision FILTERED by the covtl-sandhi coverage level."""
    rank = _rank(level)
    decision = _decide(
        w1, w2, tok1, tok2,
        include_function_words=(rank >= LEVEL_CAREFUL))
    if decision and _pair_level(w1, decision) <= rank:
        return decision
    return None


def plan_pairs(text: str, g2p: G2PCallable, level: str = None
               ) -> List[Tuple[List[str], List[Optional[_Pair]]]]:
    """Plan of the pairs, SENTENCE by SENTENCE (mirror of the ' | '
    of the SAMPA).

    Returns a list of sentences; each sentence is a list of parts
    (commas); each part is (words, pairs_by_index) — ``pairs[k]``
    describes the pair (word k, word k+1) if glottal boundary,
    else None. The last slot of each part is None (a comma is
    already a boundary).

    ``level`` (covtl-sandhi): monotone COVERAGE filter —
    ``None``/``'standard'`` = exact v3 behavior, ``'minimal'`` =
    boundary after article/determiner only, ``'careful'`` = +
    before function words (hyperarticulation).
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


# ===========================================================================
# 5. PRE mode — no spelling encodes the glottal stop
# ===========================================================================

def apply_liaison_pre(text: str, g2p: G2PCallable,
                      warnings: Optional[list] = None,
                      level: str = None) -> str:
    """``pre`` mode: INACTIVE for German (documented no-op).

    No German spelling encodes the Glottalversatz — neither a
    respelling (the glottal stop is not a letter), nor an
    alternation (no equivalent of y→e). The only encoding available
    is phonetic (word boundary in the SAMPA), which is precisely
    the job of the ``g2p``/``post`` modes. A warning is emitted per
    candidate boundary so that the pre mode stays observable (and
    comparable across languages)."""
    own = warnings is None
    if own:
        warnings = []
    text = _norm(text)
    if not text:
        return text
    cache: Dict[str, str] = {}
    spans = [(m.start(), m.end(), m.group(0))
             for m in _WORD_SPLIT.finditer(text)]
    for k in range(len(spans) - 1):
        s1, e1, w1 = spans[k]
        s2, e2, w2 = spans[k + 1]
        gap = text[e1:s2]
        if _GAP_SENT.search(gap) or _GAP_COMMA.search(gap):
            continue
        tok1 = liaison_oracle(w1, g2p, cache)
        tok2 = liaison_oracle(w2, g2p, cache)
        if _decide_level(w1, w2, tok1, tok2, level):
            warnings.append(
                f"liaison-de pre: aucun encodage orthographique du "
                f"Glottalversatz devant {w2!r} — utiliser les modes "
                f"g2p ou post")
    return text


# ===========================================================================
# 6. G2P / POST modes — insertion of the word boundary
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
    """Insert the glottal boundaries into an already produced
    SAMPA.

    Before the slot of a vowel-initial lexical word, the syllabic
    link « . » of the g2p is replaced by a SPACE (native word
    boundary of the engine = re-articulation). A gap that is not
    « . » (space already present, « % », « | », comma) is left
    as-is — never an edition across a pause.

    token_view / replace_tokens: architectural symmetry with the
    fr/it/es/pt patches — the German oracle being the identity,
    the two views coincide and the edition (a single character per
    boundary) does not depend on the flag.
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
        warnings.append('liaison-de: structure SAMPA inattendue — no-op')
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
            warnings.append('liaison-de: alignement SAMPA échoué — '
                            'phrase laissée inchangée')
        out_sentences.append(merged)
    return ' | '.join(out_sentences)


def _merge_sentence(sent: str, words: List[str],
                    pairs: List[Optional[_Pair]],
                    g2p: G2PCallable) -> Tuple[str, bool]:
    """Align the tokens of the sentence then replace the '.' links

    1. sequential alignment: each word (non-empty token) occupies
       a slot delimited by '.' / ' '; the alignment must consume
       the sentence exactly (empty remainder outside '%').
    2. boundaries: right to left, the '.' gap before the slot of
       each glottal-boundary word becomes ' ' (the insertions on
       the right do not shift the offsets on the left)."""
    cache: Dict[str, str] = {}

    def view(w: str) -> str:
        return liaison_oracle(w, g2p, cache)

    # 1. slots
    slot_by_word: Dict[int, Tuple[int, int]] = {}
    pos = 0
    for wi, w in enumerate(words):
        tok = view(w)
        if not tok:
            continue
        idx = _find_slot(sent, tok, pos)
        if idx < 0:
            return sent, False
        slot_by_word[wi] = (idx, idx + len(tok))
        pos = idx + len(tok)
    if sent[pos:].strip(' %'):
        return sent, False

    # 2. glottal boundaries: '.' → ' ' before the right word's slot
    out = sent
    for k in range(len(words) - 2, -1, -1):
        pair = pairs[k] if k < len(pairs) else None
        if pair is None:
            continue
        s2 = slot_by_word.get(k + 1)
        if s2 is None or s2[0] == 0:
            continue
        if out[s2[0] - 1] == '.':
            out = out[:s2[0] - 1] + ' ' + out[s2[0]:]
    return out, True


def liaison_g2p(text: str, g2p: G2PCallable,
                warnings: Optional[list] = None,
                level: str = None) -> str:
    """``g2p`` mode: boundary-aware German gateway.

    The base g2p first produces the SAMPA (bit-identical without a
    candidate boundary), then the glottal boundaries are set (post
    mode) — the oracle being the identity, the g2p/post
    architectural paths of the framework reach the same edition."""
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
    The glottal boundary is carried by the RIGHT slot, as a
    leading SPACE (native word boundary of the engine):
    ``('ein', 'a.pf@l')`` → ``('ajn', ' a.pf@l')``.
    """
    decision = _decide_level(w1, w2, tok1, tok2, level)
    if not decision:
        return None
    return (tok1, ' ' + tok2)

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
