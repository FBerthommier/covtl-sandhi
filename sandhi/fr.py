# SPDX-FileCopyrightText: 2026 Liaison patch contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# -*- coding: utf-8 -*-
"""
liaison_fr.py
=============
French liaison patch — three optional modes (``off`` by default).

Liaison is a cross-word sandhi: the final latent consonant of a word
(written, mute at the end of a group) is pronounced before a
vowel-initial word — « faut il » → /fo.til/, « mon ami » →
/mO~.na.mi/, « les amis » → /le.za.mi/.

Patch constraints (respected and tested on a clone):

  * **no modification of the synthesis engine** — the patch lives in
    the utils layer (text/g2p), like the prosody patch; the engine
    receives an ordinary linked SAMPA (``mO~.na.mi``) that it
    synthesizes as-is (verified: the linked forms pass syltraj
    without the ``V~.V`` collapse — the liaison consonant
    interposes between the vowels);
  * **compatible with all languages** — the tables only apply to
    French word pairs; for any other profile the patch is inactive
    (warning + no-op);
  * **compatible with the prosody patch** (``--expressive``) — the
    inserted consonant is never a nucleus, so the nucleus indices of
    the F0 plans stay aligned; never an insertion across a pause
    (« % », « | », comma);
  * **independent of the previous g2p commits** — no import from
    ``g2p_fr``/``g2p_fr_legacy``: the active g2p is only called
    through its public interface ``(text, warnings) -> str``
    (``setlang`` profile), word by word. All the tables are fresh.

The three modes (option ``--liaison`` / ``Pipeline(liaison=...)``)
----------------------------------------------------------------------
1. ``pre``  — **before the g2p**: rewriting of the orthographic
   TEXT. W1 is replaced by a fallback spelling (« faut » → « faute »,
   « grand » → « grante », « mon » → « monne ») that the UNMODIFIED
   g2p converts into [pron(W1) + latent]; W2 stays a separate word
   (lexical/exceptions path of the g2p). Measured and accepted
   limits: the consonant lands in the coda of W1 (not in the onset
   of the following syllable), small vowel-symbol shifts
   (``o~``/``O~``, ``e``/``E``) and partial coverage (no correct
   fallback for « est », « petit », « en », « plus », « vieux »,
   « ces », « plein », « jamais », « beaucoup »). The most decoupled
   mode, the least faithful.
2. ``g2p`` — **inside the g2p layer** (RECOMMENDED): liaison-aware
   French gateway — the base g2p is queried word by word (oracle),
   the linked pairs are merged at the SAMPA level with the consonant
   in ONSET position: « faut il » → ``fo.til``, « mon ami » →
   ``mO~.na.mi``. The oracle incidentally corrects the per-word
   outputs of the base g2p on the closed class (« il »→``il``
   instead of ``i``). Without a pair, the output is bit-identical to
   the base g2p.
3. ``post`` — **after the g2p**: pure SAMPA post-processor. The g2p
   stays fully intact; the patch aligns the tokens word by word onto
   the produced SAMPA (including the breathed SAMPA « % » of the
   expressive plan) and inserts the latent consonant at word-word
   boundaries. NEVER inserts across a pause. Inherits the defects
   of the base g2p (e.g. « il »→``i``: « faut il » → ``fo.ti``) —
   inserting cannot correct a token.

Invariants
----------
* ``liaison=off`` → outputs bit-identical to the pipeline without
  the patch;
* a mode never modifies a sentence without a liaison pair;
* insertion only if W1 ends in a vowel (never a double consonant),
  W2 begins with a vowel, never after « et », never before an *h
  aspiré* (closed list) or a proper noun (non-initial capital),
  never across a pause.

Phonological references (fresh tables): P. Delattre, « La liaison
en français », The French Review 24/4 (1951); P. Encrevé, « La
liaison sans enchaînement », Langue française 58 (1988); F. Tranel,
Aspects of French Phonology, Oxford (2000), liaison chapter. TTS
usage: latent consonant = onset of the following syllable; devoicing
of the latents (/d/→[t]: « grand ami » → /gRa~.ta.mi/); « neuf » →
/v/ before a- (neuf ans /n2.va~/), /f/ elsewhere (neuf heures
/n2.f9R/).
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

#: Supported languages (liaison is a French sandhi).
LIAISON_LANGS: FrozenSet[str] = frozenset({'fr'})

G2PCallable = Callable[..., str]


# ===========================================================================
# 1. Fresh phonological tables
# ===========================================================================

#: Oral vowels of the engine SAMPA (stable keys, cf. phonemes + lang sets).
_ORAL_VOWELS = frozenset('aeiouyEO@269')

#: Nasal vowels emitted by the French g2p.
_NASAL_VOWELS = frozenset(('a~', 'E~', 'O~', '9~', 'o~'))

#: Latent consonant according to the last written LETTER of W1;
#: standard devoicing d→t (« grand ami » → /gRa~.ta.mi/).
_LATENT_BY_LETTER: Dict[str, str] = {
    't': 't', 'd': 't', 's': 'z', 'x': 'z', 'z': 'z',
    'n': 'n', 'r': 'R', 'p': 'p', 'f': 'f', 'g': 'g',
}


def _latent_phone(w1: str, w2: str) -> Optional[str]:
    """Latent consonant of W1 before W2 (None = no liaison)."""
    low1, low2 = w1.lower(), w2.lower()
    if low1 == 'neuf':                      # neuf ans /n2.va~/
        return 'v' if low2[:1] in ('a', 'à', 'â') else 'f'
    last = low1[-1:] if low1 else ''
    return _LATENT_BY_LETTER.get(last)


#: Trigger words (closed class) — the pronunciation of W1 (ending in
#: a vowel) and the onset of W2 (vowel) filter below.
_TRIGGERS: FrozenSet[str] = frozenset({
    # determiners / possessives / demonstratives
    'les', 'des', 'ces', 'cet', 'cette', 'mes', 'tes', 'ses', 'nos',
    'vos', 'mon', 'ton', 'son', 'un',
    # pronouns
    'il', 'ils', 'elle', 'elles', 'on', 'en', 'nous', 'vous',
    # copulas, auxiliaries, modals (3rd pers.)
    'est', 'sont', 'ont', 'avait', 'avaient', 'etait', 'etaient',
    'étais', 'étaient', 'es', 'font', 'vont', 'doit', 'peut', 'veut',
    'faut', 'dit', 'fait', 'vais', "c'est", "n'est", 'est-ce',
    # adverbs, prepositions, negation, linking conjunctions
    'très', 'tres', 'trop', 'plus', 'moins', 'bien', 'souvent',
    'pendant', 'quand', 'sans', 'dans', 'chez', 'jamais', 'comment',
    'pas', 'tout', 'tous', 'mais', 'rien', 'combien', 'tres',
    'avant', 'assez', 'vraiment', 'dont',
    # preposed adjectives
    'petit', 'grand', 'gros', 'bon', 'mauvais', 'premier', 'dernier',
    'second', 'ancien', 'certain', 'vingt', 'cent', 'plein', 'long',
    'vieux', 'ancienne', 'grande',
    # numerals
    'deux', 'trois', 'six', 'dix', 'neuf', 'beaucoup',
})

#: Never a liaison from W1 (« et » — classical rule).
_BLOCKERS_W1: FrozenSet[str] = frozenset({'et'})

#: MINIMAL sub-class of the triggers: OBLIGATORY liaisons
#: (categorical, exceptionless) — determiners / possessives /
#: demonstratives, pronouns, copulas and être/avoir auxiliaries.
#: The rest of ``_TRIGGERS`` (adverbs, prepositions, negation,
#: preposed adjectives, numerals, full/modal verbs) belongs to the
#: STANDARD level (common optional liaison).
_TRIGGERS_MINIMAL: FrozenSet[str] = frozenset({
    # determiners / possessives / demonstratives
    'les', 'des', 'ces', 'cet', 'cette', 'mes', 'tes', 'ses', 'nos',
    'vos', 'mon', 'ton', 'son', 'un',
    # pronouns
    'il', 'ils', 'elle', 'elles', 'on', 'en', 'nous', 'vous',
    # copulas / être and avoir auxiliaries (3rd pers.)
    'est', 'sont', 'ont', 'avait', 'avaient', 'etait', 'etaient',
    'étais', 'étaient', 'es',
})

#: CAREFUL level (style soutenu): liaison after a PLURAL noun/
#: adjective — W1 outside ``_TRIGGERS`` ending in -s/-x (latent /z/)
#: but NOT a detectable verb form (personal endings -es/-ent/-ez/
#: -ons): closed, documented heuristic, the noun/verb boundary not
#: being marked in writing. Real invariables (« puis », « toujours »)
#: stay admitted — their liaison is in fact sustainable
#: (« puis il »).
_PLURAL_VERB_ENDINGS: Tuple[str, ...] = ('es', 'ent', 'ez', 'ons')


def _plural_candidate(low1: str) -> bool:
    """W1 (lowercase) = probable plural noun/adjective (careful)."""
    if len(low1) < 3 or low1[-1:] not in ('s', 'x'):
        return False
    if low1.endswith(_PLURAL_VERB_ENDINGS):
        return False                     # probable verb form
    return True


#: *h aspiré* (usual closed list) — blocks the liaison on W2.
#: Editable view: sandhi/data/fr_h_aspire.txt (one entry per line,
#: '#' comments, fallback = the embedded table).
_H_ASPIRE: FrozenSet[str] = load_wordlist(
    'fr_h_aspire.txt', frozenset({
    'héros', 'heros', 'haut', 'hauts', 'haute', 'hautes', 'hauteur',
    'hauteurs', 'hache', 'haie', 'haine', 'hall', 'halle', 'harpe',
    'hasard', 'hélas', 'helas', 'hectare', 'homard', 'huche', 'hoyau',
    'hamburger',
}))

#: Per-word corrections of the base g2p, required for liaison
#: fidelity (measured on a clone: « il »→``i``, « est »→``e``,
#: « petit »→``ti``, « plus »→``py``…). The oracle applies them to
#: the words of a liaison pair; the rest of the sentence keeps the
#: base g2p tokens (liaison=off → bit-identical).
_PRON_OVERRIDES: Dict[str, str] = {
    'il': 'il',          # base: 'i'   — /il/
    'ils': 'il',         # base: 'i'   — /il/
    'elle': 'El',        # base: 'a'   — /ɛl/
    'est': 'E',          # base: 'e'   — /ɛ/
    'cet': 'sE',         # base: 'st'  — /sɛ/
    'ces': 'se',         # base: 'se.@.Es' — /se/
    'petit': 'p@.ti',    # base: 'ti'  — /pə.ti/
    'plus': 'ply',       # base: 'py'  — /ply/
    'second': 's@gO~',   # base: 'zgO~' — /sə.gɔ̃/
    'huit': 'ɥit',       # base: 'ɥi'  — /ɥit/
    'dernier': 'dER.nje',     # base: 'dERn.je'
    'ancien': 'a~sjE',   # base: 'a~sjE~' (nasal!) — /ɑ̃.sjɛ/
    'certain': 'sER.tE', # base: 'sERtE~' (nasal!) — /sɛʁ.tɛ/
}


def _pre_entry(low1: str, w2: str
               ) -> Optional[Tuple[str, str]]:
    """Entry of the ``pre`` mode: (fallback spelling, expected token).

    Unmeasured or drifted entries (the base says something other
    than the expected token) are absent → the pair is reported and
    not linked in ``pre`` mode (use g2p/post). Partial, documented
    coverage.
    """
    low2 = w2.lower()
    if low1 == 'neuf':
        # /v/ before a-, /f/ elsewhere (both measured)
        if low2[:1] in ('a', 'à', 'â'):
            return ('neuve', 'n9v')
        return ('neufe', 'n2f')
    return _PRE_RESPELL.get(low1)


#: Fallback spellings measured on a clone: W1' is a word that the
#: UNMODIFIED g2p converts exactly into [pron(W1) + latent];
#: « attendu » ("expected") is the token measured for W1'. W2 stays
#: a separate word.
_PRE_RESPELL: Dict[str, Tuple[str, str]] = {
    'faut':    ('faute', 'fot'),
    'grand':   ('grante', 'gRa~t'),     # written d → t (devoicing)
    'avant':   ('avante', 'ava~t'),
    'vous':    ('vouze', 'vuz'),
    'nous':    ('nouze', 'nuz'),
    'mon':     ('monne', 'mo~n'),       # o~ vs O~: accepted shift
    'ton':     ('tonne', 'tOn'),
    'son':     ('sonne', 'sOn'),
    'un':      ('unne', '9~n'),
    'on':      ('onne', 'o~n'),         # o~ accepted
    'ont':     ('onte', 'o~t'),
    'sont':    ('sonte', 'so~t'),
    'font':    ('fonte', 'fO~t'),
    'vont':    ('vonte', 'vo~t'),
    'les':     ('léze', 'lez'),
    'des':     ('déze', 'dez'),
    'mes':     ('méze', 'mez'),
    'tes':     ('téze', 'tez'),
    'ses':     ('séze', 'sez'),
    'nos':     ('nose', 'noz'),
    'vos':     ('voze', 'voz'),
    'deux':    ('deuze', 'd2z'),
    'trois':   ('troize', 'tRwaz'),
    'six':     ('size', 'siz'),
    'dix':     ('dize', 'diz'),
    'tous':    ('touze', 'tuz'),
    'tout':    ('toute', 'tut'),
    'très':    ('trèze', 'tREz'),
    'trop':    ('trope', 'tROp'),
    'quand':   ('quante', 'ka~t'),
    'sans':    ('sanze', 'sa~z'),
    'dans':    ('danze', 'da~z'),
    'chez':    ('chèze', 'SEz'),
    'bon':     ('bonne', 'bOn'),
    'mais':    ('mèze', 'mEz'),
    'pas':     ('paze', 'paz'),
    'vingt':   ('vinte', 'vE~t'),
    'cent':    ('sante', 'sa~t'),
    'long':    ('longue', 'lO~g'),
    'ancien':  ('ancienne', 'a~sjEn'),
    'certain': ('certaine', 'sER.tEn'),
    'premier': ('première', 'pR@m.jER'),   # e/E: accepted shift
    'dernier': ('dernière', 'd@R.ni.ER'),
    'second':  ('seconte', 's@ko~t'),
    'souvent': ('souvente', 'suva~t'),
    'pendant': ('pendante', 'pa~da~t'),
    'comment': ('commente', 'ko~ma~t'),    # o~ accepted
    'peut':    ('peute', 'p2t'),
    'veut':    ('veute', 'v2t'),
    'doit':    ('doite', 'dwat'),
    'dit':     ('dite', 'dit'),
    'fait':    ('faite', 'fEt'),
    'vais':    ('vaise', 'vEz'),
}


# ===========================================================================
# 2. Text splitting (fresh mirror of the package conventions,
#    cf. chunking.py / g2p_fr_legacy.py: sentence [.!?;:]+ → '|',
#    comma → ' ', words [A-Za-zÀ-ÿ'’]+)
# ===========================================================================

_SENT_SPLIT = re.compile(r'[.!?;:]+\s*')
_COMMA_SPLIT = re.compile(r'\s*[,–—]\s*')
_WORD_SPLIT = re.compile(r"[A-Za-zÀ-ÿ'’]+")
_GAP_SENT = re.compile(r'[.!?;:]')
_GAP_COMMA = re.compile(r'[,–—]')


def _norm(text: str) -> str:
    """NFC, typographic apostrophes, strip (minimal mirror)."""
    text = unicodedata.normalize('NFC', text or '')
    return text.replace('’', "'").strip()


def _first_is_vowel(tok: str) -> bool:
    if not tok:
        return False
    if tok[:2] in _NASAL_VOWELS:
        return True
    return tok[0] in _ORAL_VOWELS


# ===========================================================================
# 3. Oracle: per-word of the active g2p + closed-class corrections
# ===========================================================================

def liaison_oracle(word: str, g2p: G2PCallable,
                   _cache: Optional[Dict[str, str]] = None) -> str:
    """SAMPA token of a word: patch correction if defined, else
    per-word of the active g2p (lexicon → exceptions → rules)."""
    if _cache is not None:
        cached = _cache.get(word)
        if cached is not None:
            return cached
    low = word.lower()
    if low in _PRON_OVERRIDES:
        tok = _PRON_OVERRIDES[low]
    else:
        try:
            tok = (g2p(low, warnings=None) or '').strip()
        except Exception:
            tok = ''
    if _cache is not None:
        _cache[low] = tok
    return tok


def _base_token(word: str, g2p: G2PCallable,
                cache: Dict[str, str]) -> str:
    """Per-word token of the base g2p (no correction)."""
    low = word.lower()
    if low in cache:
        return cache[low]
    try:
        tok = (g2p(low, warnings=None) or '').strip()
    except Exception:
        tok = ''
    cache[low] = tok
    return tok


def supports_liaison(lang: str) -> bool:
    """Is the liaison patch active for this language?"""
    return (lang or '').lower() in LIAISON_LANGS


# ===========================================================================
# 4. Decision shared by the three modes
# ===========================================================================

class _Pair:
    __slots__ = ('i', 'w1', 'w2', 'latent', 'tok1', 'tok2')

    def __init__(self, i: int, w1: str, w2: str, latent: str,
                 tok1: str, tok2: str):
        self.i = i
        self.w1, self.w2 = w1, w2
        self.latent = latent
        self.tok1, self.tok2 = tok1, tok2


def _decide(w1: str, w2: str, tok1: str, tok2: str,
            first_in_part: bool,
            include_plural: bool = False) -> Optional[str]:
    """Latent consonant if the pair (W1, W2) must be linked, else None.

    The latent is the last written LETTER of W1, mute in the
    isolated pronunciation (« ils » /il/ + latent s → « ils ont »
    /il.zO~/); it is NOT inserted when the token already pronounces
    it in final position (« sept heures » /sE.t9R/: natural link,
    no double consonant).

    ``include_plural`` (level ``careful``) extends the trigger class
    to plural nouns/adjectives (-s/-x, outside verb forms) —
    style-soutenu liaison: « enfants adorables » →
    /A~.fa~.za.dO.rabl/, « idées intéressantes ».
    """
    if not tok1 or not tok2:
        return None
    low1, low2 = w1.lower(), w2.lower()
    if low1 in _BLOCKERS_W1:
        return None
    if low2 in _H_ASPIRE:
        return None
    if w2[:1].isupper() and not first_in_part:
        return None                       # proper noun (non-initial)
    if low1 not in _TRIGGERS:
        if not (include_plural and _plural_candidate(low1)):
            return None
    if not _first_is_vowel(tok2):
        return None                       # W2 not vowel-initial
    latent = _latent_phone(w1, w2)
    if not latent:
        return None
    if tok1.endswith(latent):
        return None                       # already pronounced finally
    return latent


def _pair_level(w1: str, latent: str) -> int:
    """Minimal level of application of the rule that fired."""
    low1 = w1.lower()
    if low1 in _TRIGGERS_MINIMAL:
        return LEVEL_MINIMAL
    if low1 in _TRIGGERS:
        return LEVEL_STANDARD
    return LEVEL_CAREFUL                  # plural outside the closed class


def plan_pairs(text: str, g2p: G2PCallable, level: str = None
               ) -> List[Tuple[List[str], List[Optional[_Pair]]]]:
    """Plan of the pairs, SENTENCE by SENTENCE (mirror of the ' | '
    of the SAMPA).

    Returns a list of sentences; each sentence is a list of parts
    (commas); each part is (words, pairs_by_index) — ``pairs[k]``
    describes the pair (word k, word k+1) if liaison, else None.
    Words with an empty token stay in the list (they align with the
    SAMPA that skips them) but never form a pair.

    ``level`` (covtl-sandhi): monotone COVERAGE filter on the
    table — ``None``/``'standard'`` = exact v3 behavior,
    ``'minimal'`` = obligatory liaisons only, ``'careful'`` =
    + style soutenu (plural nouns). The level NEVER changes the
    phonology of a rule that fires (cf. ``base.level_rank``).
    """
    rank = _rank(level)
    include_plural = rank >= LEVEL_CAREFUL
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
                w1, w2 = words[k], words[k + 1]
                latent = _decide(w1, w2, toks[k], toks[k + 1], k == 0,
                                 include_plural=include_plural)
                if latent and _pair_level(w1, latent) <= rank:
                    pairs[k] = _Pair(k, w1, w2, latent,
                                     toks[k], toks[k + 1])
            parts.append((words, pairs))
        if parts:
            sentences.append(parts)
    return sentences


def _merge_pair_tokens(tok1: str, latent: str, tok2: str) -> str:
    """SAMPA merge of a pair: latent in ONSET of W2."""
    return f'{tok1}.{latent}{tok2}'


# ===========================================================================
# 5. PRE mode — orthographic rewriting (before the g2p)
# ===========================================================================

def apply_liaison_pre(text: str, g2p: G2PCallable,
                      warnings: Optional[list] = None,
                      level: str = None) -> str:
    """``pre`` mode: rewrites the TEXT so that the unmodified g2p
    produces the liaison.

    Each carrying W1 is replaced (in place, punctuation preserved)
    by its ``_PRE_RESPELL`` fallback spelling — controlled at
    runtime against the expected token. W2 stays a separate word.
    Returns the rewritten text (identical when no pair finds a
    fallback).
    """
    own = warnings is None
    if own:
        warnings = []
    rank = _rank(level)
    include_plural = rank >= LEVEL_CAREFUL
    text = _norm(text)
    if not text:
        return text
    cache: Dict[str, str] = {}

    spans = [(m.start(), m.end(), m.group(0))
             for m in _WORD_SPLIT.finditer(text)]
    edits: List[Tuple[int, int, str]] = []
    for k in range(len(spans) - 1):
        s1, e1, w1 = spans[k]
        s2, e2, w2 = spans[k + 1]
        gap = text[e1:s2]
        if _GAP_SENT.search(gap) or _GAP_COMMA.search(gap):
            continue                      # sentence pause / comma
        # is w1 the first word of its part? (else a capital on w2
        # = proper noun → no liaison)
        if k == 0:
            first_in_part = True
        else:
            prev_gap = text[spans[k - 1][1]:s1]
            first_in_part = bool(
                _GAP_SENT.search(prev_gap) or _GAP_COMMA.search(prev_gap))
        tok1 = liaison_oracle(w1, g2p, cache)
        tok2 = liaison_oracle(w2, g2p, cache)
        latent = _decide(w1, w2, tok1, tok2, first_in_part,
                         include_plural=include_plural)
        if not latent or _pair_level(w1, latent) > rank:
            continue
        entry = _pre_entry(w1.lower(), w2)
        if not entry:
            warnings.append(
                f"liaison pre: pas d'orthographe de repli pour {w1!r} "
                f"devant {w2!r} ({latent!r}) — paire non liée en mode pre "
                f"(utiliser le mode g2p ou post)")
            continue
        respell, expected = entry
        got = (g2p(respell, warnings=None) or '').strip()
        if got != expected:
            warnings.append(
                f"liaison pre: repli {respell!r} pour {w1!r} drifté "
                f"({got!r} != {expected!r}) — ignoré")
            continue
        edits.append((s1, e1, respell))

    if not edits:
        return text
    out = text
    for s, e, rep in sorted(edits, reverse=True):
        out = out[:s] + rep + out[e:]
    return out


# ===========================================================================
# 6. G2P / POST modes — merge at the SAMPA level
# ===========================================================================

def _find_slot(content: str, tok: str, from_pos: int) -> int:
    """Search ``tok`` in ``content`` as a slot delimited by word
    separators ('.' or ' ') from ``from_pos``; -1 if absent. The
    internal dots of the token (syllable boundaries, e.g. 'a.mi')
    are part of the token and do not create false slots."""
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
    """Merge the liaison pairs into an already produced SAMPA.

    Params
    ------
    sampa : SAMPA of the g2p (monotone) or of the expressive plan
        (« % » and « | » markers present).
    token_view : ``'base'`` — the SAMPA comes from the base g2p
        (``post`` mode); ``'oracle'`` — it comes from the patch
        oracle (``g2p`` expressive mode). Only affects alignment.
    replace_tokens : False = insertion only (``post`` mode: the g2p
        tokens stay intact); True = the pair is rewritten with the
        oracle tokens (``g2p`` mode: latent in onset + corrected
        per-word).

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
        warnings.append('liaison: structure SAMPA inattendue — no-op')
        return sampa

    out_sentences: List[str] = []
    for sent, parts in zip(sentences, planned):
        # sentence → list of words + pairs (None at part boundaries:
        # a comma never links)
        words: List[str] = []
        pairs: List[Optional[_Pair]] = []
        for p_words, p_pairs in parts:
            words.extend(p_words)
            pairs.extend(p_pairs)
            if p_pairs:
                pairs[len(pairs) - 1] = pairs[len(pairs) - 1]  # already None
        merged, ok = _merge_sentence(
            sent, words, pairs, g2p, token_view, replace_tokens)
        if not ok:
            warnings.append('liaison: alignement SAMPA échoué — '
                            'phrase laissée inchangée')
        out_sentences.append(merged)
    return ' | '.join(out_sentences)


def _merge_sentence(sent: str, words: List[str],
                    pairs: List[Optional[_Pair]],
                    g2p: G2PCallable, token_view: str,
                    replace_tokens: bool) -> Tuple[str, bool]:
    """Align the tokens of the sentence then insert the latents."""
    cache: Dict[str, str] = {}

    def view(w: str) -> str:
        if token_view == 'oracle':
            return liaison_oracle(w, g2p, cache)
        return _base_token(w, g2p, cache)

    # 1. sequential alignment: each word (non-empty token) occupies
    #    a slot delimited by '.' / ' ' in the SAMPA sentence.
    slot_by_word: Dict[int, Tuple[int, int]] = {}
    pos = 0
    for wi, w in enumerate(words):
        tok = view(w)
        if not tok:
            continue                      # word without token: skipped
        idx = _find_slot(sent, tok, pos)
        if idx < 0:
            return sent, False
        slot_by_word[wi] = (idx, idx + len(tok))
        pos = idx + len(tok)
    if sent[pos:].strip(' %'):
        return sent, False                # unaligned remainder

    # 2. insertions (right to left to keep the offsets)
    out = sent
    for k in range(len(words) - 2, -1, -1):
        pair = pairs[k] if k < len(pairs) else None
        if pair is None:
            continue
        s1 = slot_by_word.get(k)
        s2 = slot_by_word.get(k + 1)
        if s1 is None or s2 is None or s2[0] <= s1[1]:
            continue
        gap = sent[s1[1]:s2[0]]
        if gap not in ('.', ' '):
            continue                       # '%' / '|' / comma: pause
        if replace_tokens:
            repl = _merge_pair_tokens(pair.tok1, pair.latent, pair.tok2)
            out = out[:s1[0]] + repl + out[s2[1]:]
        else:
            # insertion only: ' ' (nasal pause) or '.' → '.' + latent
            out = out[:s1[1]] + '.' + pair.latent + out[s2[0]:]
    return out, True


def liaison_g2p(text: str, g2p: G2PCallable,
                warnings: Optional[list] = None,
                level: str = None) -> str:
    """``g2p`` mode: liaison-aware French gateway.

    The base g2p first produces the SAMPA (bit-identical without a
    pair), then the pairs are merged with the corrected oracle
    tokens (``replace_tokens=True``)."""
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
    Rank + v3 decision filtered; the latent is carried by the RIGHT
    slot, in onset: ``('faut', 'il', 'fo', 'i')`` →
    ``('fo', 'ti')``; careful plural: ``('enfants',
    'adorables', 'A~.fa~', 'a.dO.rabl')`` → ``('A~.fa~',
    'za.dO.rabl')``.
    """
    rank = _rank(level)
    latent = _decide(w1, w2, tok1, tok2, first_in_part,
                     include_plural=(rank >= LEVEL_CAREFUL))
    if not latent or _pair_level(w1, latent) > rank:
        return None
    return (tok1, latent + tok2)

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
