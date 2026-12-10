# SPDX-FileCopyrightText: 2026 Liaison patch contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# -*- coding: utf-8 -*-
"""
liaison_it.py
=============
Italian liaison module — raddoppiamento sintattico + *d* eufonico,
three optional modes (``off`` by default).

The Italian "liaison" is not the French latent consonant: they are
TWO cross-word sandhi, both invisible (or nearly) in the spelling,
that a strictly word-by-word g2p cannot produce:

* **raddoppiamento sintattico** (RS): after a trigger word, the
  initial consonant of the following word geminates — « città
  bella » → /tʃit.taˈbːɛl.la/ → ``tSi.tta.bbE.lla``; « a casa » →
  /ak.ˈkaː.sa/ → ``a.kka.sa``; « come va » → /ˈko.mev.ˈvaː/ →
  ``ko.me.vva``. Triggers: (a) any oxytone — the Italian spelling
  ALWAYS marks the final accent of a stressed final vowel (città,
  però, virtù, caffè, sarà, andò, è, più, può…); (b) a closed
  class of function words without a written accent (a, da, e, o,
  ma, se, che, come, dove, qualche, fra, tra, su, fu, qui, qua,
  sta, sto, va, fa, do). NOT triggers (norm): per, con, in, di,
  non, articles and atonic pronouns. The gemination cancels before
  a vowel initial (però è: nothing) and is postponed before a
  glide (/j/, /w/: variable norm). No blocking before a proper
  noun: RS is a phonetic consequence, not a grammatical rule
  (« a Roma » → ``a.RRo.ma``) — documented difference from the
  French patch.
* **d eufonico**: the conjunction « e » and the preposition « a »
  (bare) take an /d/ before a vowel-initial word — « e io » →
  /eˈdio/ → ``e.di.o``; « a esempio » → ``a.de.ze.mpjo``.
  Classical usage: « o » → « od » before an o- initial (« od
  oggi »). When the spelling ALREADY carries the d (« ed anche »),
  the RS applies to that written d: /ed.ˈdaŋ.ke/ → ``ed.da.nke`` —
  « e anche » (bare e + inserted d) and « ed anche » (written ed +
  geminated d) reach the same sandhi [edː]. « è » is not euphonic
  (« è ora »: never *èd ora*).

Patch constraints (respected and tested on a clone):

  * **no modification of the synthesis engine** — the patch lives
    in the utils layer (text/g2p), like the prosody and French
    liaison patches; the engine receives an ordinary SAMPA whose
    onset geminates (``a.kka.sa``, ``bE.lla``) are exactly the
    convention of its own Italian g2p (``cluster_onset``);
  * **compatible with all languages** — the tables only apply to
    Italian word pairs; for any other profile the patch is
    inactive (warning + no-op);
  * **compatible with the prosody patch** (``--expressive``) and
    with the French liaison patch (disjoint fr/it profiles in the
    same registry): the inserted key is never a nucleus, so the
    nucleus indices of the F0 plans stay aligned; never an
    insertion across a pause (« % », « | », comma);
  * **independent of the previous g2p commits** — no import from
    ``g2p_it``: the active g2p is only called through its public
    interface ``(text, warnings) -> str`` (``setlang`` profile),
    word by word. All the tables are fresh.

The three modes (option ``--liaison`` / ``Pipeline(liaison=...)``)
----------------------------------------------------------------------
1. ``pre``  — **before the g2p**: rewriting of the orthographic
   TEXT. The d eufonico becomes its real spelling (« e io » →
   « ed io », « a esempio » → « ad esempio » — the unmodified g2p
   already knows « ed/ad/od »). The RS doubles the WRITTEN initial
   of the right word (« a casa » → « a ccasa », « che cosa » →
   « che ccosa », « che » → « cche »: the h keeps the /k/), each
   doubling CHECKED by round-trip (the g2p on the rewritten word
   must yield exactly [geminate + pronunciation of the word], up
   to the tolerances). Measured and accepted limits: mid
   closed/open vowels of the rule table (``E``/``e``, ``O``/``o``:
   « bella » → ``bbe.lla`` vs ``bbE.lla`` in the g2p), voiced
   Tuscan intervocalic s in the rules (``casa`` → ``kka.za``),
   non-encodable initial affricates (« a cena »: « ccena » would
   be read back /k.tS…/ → pair not linked), lexicon hiatuses vs
   rule diphthongs (« andò via », « come mai » → not linked),
   initial « q » outside the table (« a quando » → not linked).
2. ``g2p`` — **inside the g2p layer** (RECOMMENDED): sandhi-aware
   Italian gateway — the base g2p is queried word by word (oracle),
   the pairs are merged at the SAMPA level with the geminate in
   ONSET position: « città bella » → ``tSi.tta.bbE.lla``, « e io »
   → ``e.di.o``. The oracle has NO closed-class correction to make
   (the Italian per-word is backed by the Wikipron lexicon: « il »
   → ``il``, « che » → ``ke``, measured on a clone) — unlike
   French (« il » → ``i``), the Italian gateway is a pure merge.
   Without a pair, output bit-identical to the g2p.
3. ``post`` — **after the g2p**: pure SAMPA post-processor. The g2p
   stays fully intact; the patch aligns the tokens word by word
   onto the produced SAMPA (including the breathed SAMPA « % » of
   the expressive plan) and inserts the geminate/d at word-word
   boundaries. NEVER inserts across a pause. Italian
   particularity: the post mode suffers from no wrong/false
   ambiguity — the trigger (written final accent) is
   ORTHOGRAPHIC, it is therefore read on the realigned text and
   not lost in the phonetic output; the g2p and post modes produce
   identical outputs (the oracle being the identity), the
   difference is architectural.

Invariants
----------
* ``liaison=off`` → outputs bit-identical to the pipeline without
  the patch;
* a mode never modifies a sentence without a sandhi pair;
* gemination only if the left token ends in a vowel (never a
  triple consonant), /d/ insertion only for the closed class
  e/a/o/ed/ad/od, never across a pause.

Phonological references (fresh tables): L. Serianni, « Grammatica
italiana » (Mondadori, 1989) — RS triggers, d eufonico; M. Dardano
& P. Trifone, « Grammatica italiana » (Zanichelli) — RS;
L. Bertinetto & M. Loporcaro, « The sound pattern of Italian… »,
Journal of the IPA 35 (2005) — phonetic realization of the RS.
TTS usage: geminate = onset of the following syllable (mirror of
the ``cluster_onset`` convention of the g2p: ``bE.lla``);
geminated affricate = lengthened stop (``a.ttSe.na``, mirror of
``zz`` → ``t t s``).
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

#: Supported languages (the sandhi handled here is that of Italian).
LIAISON_LANGS: FrozenSet[str] = frozenset({'it'})

G2PCallable = Callable[..., str]


# ===========================================================================
# 1. Fresh phonological tables
# ===========================================================================

#: Vowels of the engine SAMPA (union of the language sets, cf.
#: phonemes + language_vowel_sets) — test "vowel/glide token onset".
_TOK_VOWELS = frozenset('aeiouyEO269@2')

#: Italian orthographic vowels (test "W2 vowel-initial" for the d
#: eufonico — spelling, not phonetics: « io » counts as
#: vowel-initial → « ed io »).
_ORT_VOWELS = frozenset('aeiouàèéìòóùíú')

#: Written final accent = oxytone (absolute rule of the Italian
#: spelling: a stressed final vowel is ALWAYS accented in writing).
_FINAL_ACCENTED = frozenset('àèéìòóùíú')

#: RS trigger function words WITHOUT a written accent (closed
#: class, Serianni 1989; oxytones and accented monosyllables — già,
#: giù, più, può, è, perché… — are covered by _FINAL_ACCENTED).
#: Out of the list (non-triggers per the norm): per, con, in, di,
#: non, un, il, lo, la, le, gli, mi, ti, si, ci, vi, del, al,
#: nel… Editable view: sandhi/data/it_rs_triggers.txt (one
#: function word per line; a word ADDED there is standard level;
#: the fallback is the embedded table below).
_RS_TRIGGERS: FrozenSet[str] = load_wordlist(
    'it_rs_triggers.txt', frozenset({
    # prepositions / conjunctions / function words
    'a', 'da', 'e', 'o', 'ma', 'se', 'che', 'come', 'dove', 'qualche',
    'fra', 'tra', 'su', 'fu',
    # accented monosyllables without a written accent
    'qui', 'qua', 'sta', 'sto', 'va', 'fa', 'do',
}))

#: MINIMAL sub-class: MONOSYLLABIC triggers of the RS (the d
#: eufonico is minimal by nature — categorical, exceptionless).
#: The STANDARD level adds the polysyllables of the list (« come »,
#: « dove », « qualche ») and ALL the written oxytones (« città »,
#: « però »…): productive raddoppiamento. ``careful`` = standard —
#: no Italian rule is register-dependent (documented honestly,
#: never silently).
_RS_TRIGGERS_MINIMAL: FrozenSet[str] = frozenset({
    'a', 'da', 'e', 'o', 'ma', 'se', 'che', 'fra', 'tra', 'su', 'fu',
    'qui', 'qua', 'sta', 'sto', 'va', 'fa', 'do',
})

#: d eufonico — real spellings for the ``pre`` mode: (fallback,
#: measured expected token). The base g2p already knows ed/ad/od.
_EUPHONIC_RESPELL: Dict[str, Tuple[str, str]] = {
    'e': ('ed', 'ed'),
    'a': ('ad', 'ad'),
    'o': ('od', 'od'),          # classical usage, before an initial o-
}

#: Forms ALREADY written with the d: no orthographic insertion in
#: ``pre`` mode (the RS of the written d has no spelling), but the
#: d is geminated at the SAMPA level by the g2p/post modes
#: (« ed anche » → ``ed.da.nke``).
_EUPHONIC_WRITTEN: FrozenSet[str] = frozenset({'ed', 'ad', 'od'})

#: Affricates: the geminate lengthens the OCCLUSION (tS→t·tS,
#: dZ→d·dZ), mirror of the g2p convention (« zz » → ``t t s``).
_GEM_AFFRICATE: Dict[str, str] = {'tS': 't', 'dZ': 'd'}

#: Glides: never geminated (variable norm → pair postponed).
_GEM_SKIP: FrozenSet[str] = frozenset('jw')


def _is_rs_trigger(low: str) -> bool:
    """Does the word (lowercase) trigger the raddoppiamento?"""
    if not low:
        return False
    return low in _RS_TRIGGERS or low[-1] in _FINAL_ACCENTED


def _orth_vowel_initial(low: str) -> bool:
    """W2 begins with an ORTHOGRAPHIC vowel (d eufonico)."""
    return bool(low) and low[0] in _ORT_VOWELS


def _tok_ends_with_vowel(tok: str) -> bool:
    """RS guard: the left token ends in a vowel (never a geminate
    slapped after a final consonant)."""
    return bool(tok) and tok[-1] in _TOK_VOWELS


def _gem_key(tok2: str) -> Optional[str]:
    """Gemination key of the onset of tok2 (None = postponed).

    * affricate ``tS``/``dZ`` → stop (``t``/``d``);
    * glide ``j``/``w`` or vowel → None;
    * other consonant → the consonant itself.
    """
    first = tok2.split('.')[0] if tok2 else ''
    if not first:
        return None
    two = first[:2]
    if two in _GEM_AFFRICATE:
        return _GEM_AFFRICATE[two]
    k = first[0]
    if k in _TOK_VOWELS or k in _GEM_SKIP:
        return None
    return k


# ===========================================================================
# 2. Text splitting (fresh mirror of the conventions of g2p_it:
#    sentence [.!?;:]+ → '|', comma → ' ', words
#    [A-Za-zÀÈÉÌÒÙàèéìòóù]+ — WITHOUT apostrophe, like the tokenizer
#    of the Italian g2p)
# ===========================================================================

_SENT_SPLIT = re.compile(r'[.!?;:]+\s*')
_COMMA_SPLIT = re.compile(r'\s*[,–—]\s*')
_WORD_SPLIT = re.compile(r"[A-Za-zÀÈÉÌÒÙàèéìòóù]+")
_GAP_SENT = re.compile(r'[.!?;:]')
_GAP_COMMA = re.compile(r'[,–—]')


def _norm(text: str) -> str:
    """NFC, typographic apostrophes, strip (minimal mirror)."""
    text = unicodedata.normalize('NFC', text or '')
    return text.replace('’', "'").strip()


# ===========================================================================
# 3. Oracle: per-word of the active g2p (no correction needed)
# ===========================================================================

def liaison_oracle(word: str, g2p: G2PCallable,
                   _cache: Optional[Dict[str, str]] = None) -> str:
    """SAMPA token of a word: per-word of the active g2p (lexicon →
    exceptions → rules).

    Unlike the French patch (whose base g2p damages the closed
    class: « il » → ``i``, « est » → ``e``), the Italian per-word
    is backed by the Wikipron lexicon and measured exact on a
    clone (« il » → ``il``, « che » → ``ke``, « come » →
    ``ko.me``…): the oracle is the identity. The function exists
    for the symmetry of the architecture (and for the day a
    correction is needed)."""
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
        self.kind = kind          # 'rs' (raddoppiamento) | 'd' (eufonico)
        self.insert = insert      # key inserted at the boundary
        self.tok1, self.tok2 = tok1, tok2


def _decide(w1: str, w2: str, tok1: str,
            tok2: str) -> Optional[Tuple[str, str]]:
    """(kind, insert) if the pair (W1, W2) carries a sandhi, else
    None.

    * W2 vowel-initial (spelling) → *d* eufonico: insert ``'d'``
      for bare e/a (insertion of the d) and for written ed/ad/od
      (gemination of the written d); bare « o » only before an
      initial o-; any other W1 → None (« è » is not euphonic).
    * W2 consonant-initial → raddoppiamento sintattico if W1 is a
      trigger (written oxytone or function word): insert =
      gemination key of the onset of W2 (None if glide/vowel →
      postponed).
    """
    if not tok1 or not tok2:
        return None
    low1, low2 = w1.lower(), w2.lower()
    if _orth_vowel_initial(low2):
        if low1 in _EUPHONIC_WRITTEN or low1 in ('e', 'a'):
            return ('d', 'd')
        if low1 == 'o' and low2[:1] in ('o', 'ò', 'ó'):
            return ('d', 'd')
        return None
    if not _is_rs_trigger(low1):
        return None
    if not _tok_ends_with_vowel(tok1):
        return None               # guard: never a geminate after a C
    gem = _gem_key(tok2)
    if not gem:
        return None               # glide/vowel: variable norm
    return ('rs', gem)


def _pair_level(w1: str, decision: Tuple[str, str]) -> int:
    """Minimal level of application of the rule that fired."""
    if decision[0] == 'd':
        return LEVEL_MINIMAL               # d eufonico: categorical
    if w1.lower() in _RS_TRIGGERS_MINIMAL:
        return LEVEL_MINIMAL
    return LEVEL_STANDARD                  # polysyllable / oxytone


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
    The pairs can CHAIN (« così come va »: così→come AND come→va).
    Words with an empty token stay in the list (they align with the
    SAMPA that skips them) but never form a pair; the last slot of
    each part is None (a comma never links).

    ``level`` (covtl-sandhi): monotone COVERAGE filter —
    ``None``/``'standard'`` = exact v3 behavior, ``'minimal'`` =
    d eufonico + monosyllabic triggers, ``'careful'`` = standard
    (no register-dependent rule in Italian).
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


def _merge_pair_tokens(tok1: str, insert: str, tok2: str) -> str:
    """SAMPA merge of a pair: geminate/d in ONSET of W2.

    'tSi.tta' + 'b' + 'bE.lla' → 'tSi.tta.bbE.lla': the geminate
    lands in the onset of the following syllable (cluster_onset
    convention of the Italian g2p — 'bE.lla' — respected by simple
    concatenation)."""
    return f'{tok1}.{insert}{tok2}'


# ===========================================================================
# 5. PRE mode — orthographic rewriting (before the g2p)
# ===========================================================================

def _pre_double_spelling(w2: str) -> Optional[str]:
    """W2 → spelling with doubled initial readable by the rule
    table: « casa » → « ccasa », « che » → « cche » (the h keeps
    the /k/), « scuola » → « sscuola ». None if the encoding is
    hopeless: initial « q » (the isolated q is absent from the rule
    table → no fallback possible, « a quando » not linked in pre
    mode)."""
    if not w2:
        return None
    low = w2.lower()
    if low[0] == 'q':
        return None
    if low[:2] in ('ch', 'gh'):
        return w2[0] + w2[:2] + w2[2:]     # che → cche, ghe → gghe
    return w2[0] + w2                       # casa → ccasa


#: Documented rules-vs-lexicon shifts tolerated for the round-trip
#: of the pre mode (the pseudo-word goes through the RULES, the
#: right word through the LEXICON): mid-open E/O rendered mid-close
#: e/o by the table (« bella »: lexicon ``bE`` / rules ``be``),
#: voiced Tuscan intervocalic s in the rules where the lexicon kept
#: the voiceless variant (« casa »: lexicon ``sa`` / rules ``za``).
_PRE_TOLERANCE = frozenset({('E', 'e'), ('O', 'o'), ('s', 'z')})

_TOKEN_PAIRS = ('tS', 'dZ')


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


def _keys_match(got: List[str], want: List[str]) -> bool:
    if len(got) != len(want):
        return False
    return all(g == w or (w, g) in _PRE_TOLERANCE
               for g, w in zip(got, want))


def _pre_rs_entry(w2: str, gem: str, tok2: str,
                  g2p: G2PCallable) -> Optional[str]:
    """RS entry of the pre mode: doubled spelling CHECKED by
    round-trip (the keys of the g2p on the rewritten word must be
    exactly [geminate] + keys of the right word, up to the
    tolerances). None → the pair stays without sandhi in pre mode
    (never a wrong form)."""
    respell = _pre_double_spelling(w2)
    if respell is None:
        return None
    got = (g2p(respell, warnings=None) or '').strip()
    if not got:
        return None
    if _keys_match(_token_keys(got), [gem] + _token_keys(tok2)):
        return respell
    return None


def apply_liaison_pre(text: str, g2p: G2PCallable,
                      warnings: Optional[list] = None,
                      level: str = None) -> str:
    """``pre`` mode: rewrites the TEXT so that the unmodified g2p
    produces the sandhi.

    * d eufonico: W1 (« e », « a », « o ») replaced by its real
      spelling « ed/ad/od », controlled at runtime against the
      (measured) expected token. W2 stays a separate word.
    * raddoppiamento: W2 replaced by its doubled-initial spelling
      (« casa » → « ccasa »), controlled by round-trip. The edit
      bears on the span of W2 (the geminate is phonetically the
      onset of W2): chained pairs stay possible (« così come va »
      → « così ccome vva »).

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
    edits: List[Tuple[int, int, str]] = []
    for k in range(len(spans) - 1):
        s1, e1, w1 = spans[k]
        s2, e2, w2 = spans[k + 1]
        gap = text[e1:s2]
        if _GAP_SENT.search(gap) or _GAP_COMMA.search(gap):
            continue                      # sentence pause / comma
        tok1 = liaison_oracle(w1, g2p, cache)
        tok2 = liaison_oracle(w2, g2p, cache)
        decision = _decide_level(w1, w2, tok1, tok2, level)
        if not decision:
            continue
        kind, ins = decision
        if kind == 'd':
            entry = _EUPHONIC_RESPELL.get(w1.lower())
            if not entry:
                continue
            respell, expected = entry
            got = (g2p(respell, warnings=None) or '').strip()
            if got != expected:
                warnings.append(
                    f"liaison-it pre: repli {respell!r} pour {w1!r} "
                    f"dérivé ({got!r} != {expected!r}) — ignoré")
                continue
            edits.append((s1, e1, respell))          # W1 rewritten alone
        else:
            respell = _pre_rs_entry(w2, ins, tok2, g2p)
            if not respell:
                warnings.append(
                    f"liaison-it pre: pas d'orthographe doublée pour "
                    f"{w2!r} après {w1!r} ({ins!r}) — paire non liée "
                    f"en mode pre (utiliser le mode g2p ou post)")
                continue
            edits.append((s2, e2, respell))          # W2 rewritten alone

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
    internal dots of the token (syllable boundaries, e.g.
    'ka.sa') are part of the token and do not create false
    slots."""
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
    token_view : ``'base'`` — the SAMPA comes from the base g2p
        (``post`` mode); ``'oracle'`` — it comes from the patch
        oracle (``g2p`` expressive mode). Only affects alignment.
    replace_tokens : False = insertion only (``post`` mode: the g2p
        tokens stay intact); True = the pair is rewritten with the
        oracle tokens (``g2p`` mode: geminate in onset + oracle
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
        warnings.append('liaison-it: structure SAMPA inattendue — no-op')
        return sampa

    out_sentences: List[str] = []
    for sent, parts in zip(sentences, planned):
        # sentence → list of words + pairs; the last slot of each
        # part is None: a comma never links
        words: List[str] = []
        pairs: List[Optional[_Pair]] = []
        for p_words, p_pairs in parts:
            words.extend(p_words)
            pairs.extend(p_pairs)
        merged, ok = _merge_sentence(
            sent, words, pairs, g2p, token_view, replace_tokens)
        if not ok:
            warnings.append('liaison-it: alignement SAMPA échoué — '
                            'phrase laissée inchangée')
        out_sentences.append(merged)
    return ' | '.join(out_sentences)


def _merge_sentence(sent: str, words: List[str],
                    pairs: List[Optional[_Pair]],
                    g2p: G2PCallable, token_view: str,
                    replace_tokens: bool) -> Tuple[str, bool]:
    """Align the tokens of the sentence then insert the geminates."""
    cache: Dict[str, str] = {}

    def view(w: str) -> str:
        # oracle == per-word of the g2p (identity): the two views
        # coincide in Italian, the symmetry is preserved
        return liaison_oracle(w, g2p, cache)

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

    # 2. insertions (right to left to keep the offsets) — the
    #    chained pairs (« così come va ») compose: each insertion
    #    is at/after the slot of the right word, the offsets of the
    #    previous pairs stay valid.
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
            repl = _merge_pair_tokens(pair.tok1, pair.insert, pair.tok2)
            out = out[:s1[0]] + repl + out[s2[1]:]
        else:
            # insertion only: '.' + geminate/d before the right token
            out = out[:s1[1]] + '.' + pair.insert + out[s2[0]:]
    return out, True


def liaison_g2p(text: str, g2p: G2PCallable,
                warnings: Optional[list] = None,
                level: str = None) -> str:
    """``g2p`` mode: sandhi-aware Italian gateway.

    The base g2p first produces the SAMPA (bit-identical without a
    pair), then the pairs are merged with the oracle tokens
    (``replace_tokens=True``) — the Italian oracle being the
    identity, the merge amounts to the insertion, but the
    architectural path stays that of the French patch."""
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
    RS: the geminate/key is carried by the RIGHT slot, in onset:
    ``('a', 'ka.sa')`` → ``('a', 'kka.sa')``; d eufonico:
    ``('e', 'i.o')`` → ``('e', 'di.o')``.
    """
    decision = _decide_level(w1, w2, tok1, tok2, level)
    if not decision:
        return None
    kind, ins = decision
    if kind == 'd':
        return (tok1, 'd' + tok2)
    return (tok1, ins + tok2)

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
