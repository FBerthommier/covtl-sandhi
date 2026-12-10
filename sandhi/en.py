# SPDX-FileCopyrightText: 2026 covtl-sandhi contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# -*- coding: utf-8 -*-
"""
liaison_en.py
=============
English sandhi module — **a→an** + **onset linking** (including
linking-r as a special case), three optional modes (``off`` by
default), covtl-sandhi levels (``off/minimal/standard/careful``).

The English sandhi is the exact mirror of two Romance phenomena of
the package:

* **a→an** (functional mirror of the French latent consonant): the
  indefinite article « a » takes an /n/ before a vowel-initial word
  — « a apple » → [əˈnæpl̩] → ``@.na.p@l``. The rule is categorical
  AND phonetic: the test bears on the TOKEN of the right word
  (« an hour », « an honest man »: mute h → vowel → n; « a one
  way », « a university »: initial [w]/[j] → NO n — measured on a
  clone, the CMUdict gateway yields ``a.w@R``, ``a.n@st``, ``w@n``,
  ``ju``…). MINIMAL level.
* **onset linking** (mirror of the Spanish enlace / of the French
  liaison): the final consonant of W1, coda of its last syllable in
  isolation, becomes the **onset** of the first syllable of the
  vowel-initial W2 — « far away » → /fəˈɹə.weɪ/ → ``fa.R@.we``
  (linking-r: the final /ɹ/ of the token ``faR`` migrates), « turn
  off » → ``t@R.nOf``, « her own car » → ``h@.Ron.kaR``, « car
  engine » → ``ka.REn.dZ@n``. The non-prevocalic British r being
  ALREADY in the CMUdict token (``faR``), linking-r is not a
  separate rule: it is onset linking on a token ending in R.
  STANDARD level. Never after a final vowel (no enlace without a
  consonant), no displaced glide, never across a pause.

Not handled (documented): **synalepha**/smoothing (merger of
adjacent vowels, « go away » → [gə.weɪ]) — it WOULD DELETE a
syllabic nucleus and misalign the F0 plans of the prosody patch
(the framework invariant: a linking key is never a nucleus);
dynamic accent (CMUdict yields flat tokens, moving the onset does
NOT move the written accent of the word — « far away » keeps the
accent on « way » ✓).

Patch constraints (same as the five other modules):

  * **no modification of the synthesis engine** — the module lives
    in the utils layer (text/g2p), like the prosody and fr/it/es/
    pt/de liaison patches; the engine receives an ordinary SAMPA
    whose CV onsets of the linked words (``fa.R@.we``) are exactly
    the convention of its own English g2p;
  * **compatible with all languages** — the tables only apply to
    English word pairs; for any other profile the module is
    inactive;
  * **compatible with the prosody patch** (``--expressive``): the
    inserted/moved key is a CONSONANT (never a nucleus), so the
    nucleus indices of the F0 plans stay aligned; never an
    insertion across a pause (« % », « | », comma);
  * **independent of the g2p commits** — no import from
    ``vtl_synth.utils.g2p``: the active g2p (CMUdict gateway of the
    pipeline's default ``en`` profile) is only called through its
    public interface ``(text, warnings) -> str``, word by word.

The three modes (historical option ``--liaison`` / covtl-sandhi
``--sandhi-mode``)
----------------------------------------------------------------------
1. ``pre``  — **before the g2p**: rewriting of the orthographic
   TEXT. a→an becomes its real spelling (« a apple » → « an
   apple », the unmodified g2p already knows « an »), controlled by
   round-trip. Onset linking has NO spelling (the r of « far » is
   written, the displacement is phonetic) → per-pair warning,
   mirror of the German module; use g2p/post.
2. ``g2p`` — **inside the g2p layer** (RECOMMENDED): sandhi-aware
   English gateway — the base g2p is queried word by word (oracle =
   identity, the CMUdict per-word is measured exact on a clone:
   « a » → ``@``, « an » → ``an``, « far » → ``faR``, « away » →
   ``@.we``), the pairs are merged at the SAMPA level: « a apple »
   → ``@.na.p@l``, « far away » → ``fa.R@.we``. Without a pair,
   output bit-identical to the g2p.
3. ``post`` — **after the g2p**: pure SAMPA post-processor. The g2p
   stays fully intact; the module aligns the tokens word by word
   onto the produced SAMPA (including the breathed SAMPA « % » of
   the expressive plan) and inserts/moves at word-word boundaries.
   The oracle being the identity, g2p and post produce identical
   outputs — the difference is architectural (mirror of es/it).

Invariants
----------
* ``sandhi=off`` → outputs bit-identical to the pipeline without
  the patch;
* a mode never modifies a sentence without a sandhi pair;
* a→an only if W1 is the article « a » AND W2 vowel-initial
  (token); onset linking only if W1 ends in a single movable
  consonant and W2 begins with a vowel; never across a pause.

covtl-sandhi levels
-------------------
* ``minimal``: a→an alone (categorical, exceptionless);
* ``standard``: + onset linking / linking-r (productive);
* ``careful``: = standard — the English of the CMUdict gateway has
  no reliable register-dependent rule at token level (documented
  honestly, never silently).

Phonological references: J. Wells, « Longman Pronunciation
Dictionary » (3rd ed., 2008) — linking-r, a/an article; P. Roach,
« English Phonetics and Phonology » (CUP, 4th ed. 2009), liaison
chapter; CMUdict 0.7b (SAMPA conventions of the repository). TTS
usage: the linked key is the onset of the following syllable,
mirror of the convention of the repository's Spanish/Portuguese
g2p.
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
    """Effective rank: ``None`` = standard (full coverage of the
    two rules — English did not exist in v3, everything is new)."""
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

#: Supported languages (the sandhi handled here is that of English).
LIAISON_LANGS: FrozenSet[str] = frozenset({'en'})

G2PCallable = Callable[..., str]


# ===========================================================================
# 1. Fresh phonological tables (measured on a clone: CMUdict
#    gateway of the 'en' profile — 'a'→'@', 'an'→'an', 'far'→'faR',
#    'away'→'@.we', 'apple'→'a.p@l', 'hour'→'a.w@R', 'one'→'w@n')
# ===========================================================================

#: Vowels of the engine SAMPA (test "vocalic token onset").
_TOK_VOWELS = frozenset('aeiouyEO269@2')

#: Multi-character SAMPA keys (onset linking moves a WHOLE key:
#: never split tS/dZ).
_TOKEN_PAIRS = ('tS', 'dZ')

#: a→an: (real spelling, measured expected token). The base g2p
#: already knows « an » — the round-trip of the pre mode checks it.
_AN_RESPELL: Dict[str, Tuple[str, str]] = {
    'a': ('an', 'an'),
}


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

    'faR' → ('fa', 'R'); 't@Rn' → ('t@R', 'n'); 'klin' → ('kli',
    'n'). None if the token ends in a vowel (nothing to move), a
    glide (j/w), or if the amputation would leave a syllable
    without a nucleus."""
    if not tok1:
        return None
    last = tok1.split('.')[-1]
    keys = _token_keys(last)
    if len(keys) < 2:
        return None                        # one-key syllable: keep
    c = keys[-1]
    if len(c) != 1 or c in ('j', 'w', 'ɥ'):
        return None                        # glide / double key: keep
    if c in _TOK_VOWELS:
        return None                        # ends in a vowel
    rest_last = ''.join(keys[:-1])
    if not any(k in _TOK_VOWELS for k in keys[:-1]):
        return None                        # amputation = empty syllable
    head = tok1.rsplit('.', 1)[0] if '.' in tok1 else ''
    rest = f'{head}.{rest_last}' if head else rest_last
    return rest, c


def _starts_with_vowel(tok2: str) -> bool:
    """W2 begins with a SAMPA vowel (vocalic onset).

    The test is PHONETIC, not orthographic: « hour » → ``a.w@R``
    (vowel → an), « one » → ``w@n`` (consonant → a), « university »
    → glide [j] → a. This is the strength of the English module:
    the mute h and the vocalic digraphs are already resolved by the
    CMUdict."""
    if not tok2:
        return False
    first = _token_keys(tok2.split('.')[0])
    return bool(first) and first[0] in _TOK_VOWELS


# ===========================================================================
# 2. Text splitting (mirror of the conventions of the 'en' g2p:
#    sentence [.!?;:]+ → '|', comma → ' ', words [A-Za-z']+ —
#    the apostrophe is part of the word: « it's », « don't »)
# ===========================================================================

_SENT_SPLIT = re.compile(r'[.!?;:]+\s*')
_COMMA_SPLIT = re.compile(r'\s*[,–—]\s*')
_WORD_SPLIT = re.compile(r"[A-Za-z']+")
_GAP_SENT = re.compile(r'[.!?;:]')
_GAP_COMMA = re.compile(r'[,–—]')


def _norm(text: str) -> str:
    """NFC, typographic apostrophes, strip (minimal mirror)."""
    text = unicodedata.normalize('NFC', text or '')
    return text.replace('’', "'").strip()


# ===========================================================================
# 3. Oracle: per-word of the active g2p (identity — CMUdict gateway)
# ===========================================================================

def liaison_oracle(word: str, g2p: G2PCallable,
                   _cache: Optional[Dict[str, str]] = None) -> str:
    """SAMPA token of a word: per-word of the active g2p (CMUdict
    lexicon → rules), measured exact on a clone (« a » → ``@``,
    « an » → ``an``, « far » → ``faR``, « apple » → ``a.p@l``): the
    oracle is the identity. The function exists for the symmetry of
    the architecture (and for the day a correction is needed)."""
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
# 4. Decision shared by the three modes + covtl-sandhi levels
# ===========================================================================

class _Pair:
    __slots__ = ('i', 'w1', 'w2', 'kind', 'insert', 'tok1', 'tok2')

    def __init__(self, i: int, w1: str, w2: str, kind: str,
                 insert: str, tok1: str, tok2: str):
        self.i = i
        self.w1, self.w2 = w1, w2
        self.kind = kind          # 'an' (article) | 'link' (onset)
        self.insert = insert      # 'n' | moved consonant
        self.tok1, self.tok2 = tok1, tok2


def _decide(w1: str, w2: str, tok1: str,
            tok2: str) -> Optional[Tuple[str, str]]:
    """(kind, insert) if the pair (W1, W2) carries a sandhi, else
    None.

    * W1 = article « a » AND W2 vowel-initial (token) →
      ('an', 'n') — the categorical alternation;
    * else W2 vowel-initial AND last syllable of W1 with a simple
      consonantal final → ('link', consonant) — onset linking
      (linking-r included: the consonant is 'R').
    """
    if not tok1 or not tok2:
        return None
    if w1.lower() == 'a' and _starts_with_vowel(tok2):
        return ('an', 'n')
    if _starts_with_vowel(tok2):
        split = _split_final_consonant(tok1)
        if split:
            return ('link', split[1])
    return None


def _pair_level(decision: Tuple[str, str]) -> int:
    """Minimal level of application of the rule that fired."""
    if decision[0] == 'an':
        return LEVEL_MINIMAL               # a→an: categorical
    return LEVEL_STANDARD                  # onset linking: productive


def _decide_level(w1: str, w2: str, tok1: str, tok2: str,
                  level: str = None) -> Optional[Tuple[str, str]]:
    """Decision FILTERED by the covtl-sandhi coverage level."""
    rank = _rank(level)
    decision = _decide(w1, w2, tok1, tok2)
    if decision and _pair_level(decision) <= rank:
        return decision
    return None


def plan_pairs(text: str, g2p: G2PCallable, level: str = None
               ) -> List[Tuple[List[str], List[Optional[_Pair]]]]:
    """Plan of the pairs, SENTENCE by SENTENCE (mirror of the ' | '
    of the SAMPA).

    Returns a list of sentences; each sentence is a list of parts
    (commas); each part is (words, pairs_by_index) — ``pairs[k]``
    describes the pair (word k, word k+1) if sandhi, else None.
    Words with an empty token stay in the list (they align with the
    SAMPA that skips them) but never form a pair; the last slot of
    each part is None (a comma never links).

    ``level`` (covtl-sandhi): monotone COVERAGE filter —
    ``None``/``'standard'`` = both rules, ``'minimal'`` = a→an
    alone, ``'careful'`` = standard (no register-dependent rule at
    token level in English: documented).
    """
    rank = _rank(level)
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


def _merge_pair_tokens(kind: str, tok1: str, insert: str,
                       tok2: str) -> Optional[str]:
    """SAMPA merge of a pair: the key is carried by the RIGHT slot,
    in onset.

    * ``'an'``: ``('@', 'n', 'a.p@l')`` → ``'@.na.p@l'`` (exact
      mirror of the French latent);
    * ``'link'``: the left slot is AMPUTATED of its final
      consonant, which becomes the onset of the right one —
      ``('faR', 'R', '@.we')`` → ``'fa.R@.we'`` (mirror of the
      Spanish enlace).
    """
    if kind == 'link':
        split = _split_final_consonant(tok1)
        if not split:
            return None
        return f'{split[0]}.{insert}{tok2}'
    return f'{tok1}.{insert}{tok2}'


# ===========================================================================
# 5. PRE mode — orthographic rewriting (before the g2p)
# ===========================================================================

def apply_liaison_pre(text: str, g2p: G2PCallable,
                      warnings: Optional[list] = None,
                      level: str = None) -> str:
    """``pre`` mode: rewrites the TEXT so that the unmodified g2p
    produces the sandhi.

    * a→an: W1 (« a ») replaced by « an », controlled at runtime
      against the (measured) expected token;
    * onset linking: NO spelling encodes the displacement (the r of
      « far » is written, the linking is phonetic) → per-pair
      warning, mirror of the German module; use the g2p or post
      modes.

    Returns the rewritten text (identical when no pair finds its
    encoding)."""
    own = warnings is None
    if own:
        warnings = []
    rank = _rank(level)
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
        if kind == 'an':
            entry = _AN_RESPELL.get(w1.lower())
            if not entry:
                continue
            respell, expected = entry
            got = (g2p(respell, warnings=None) or '').strip()
            if got != expected:
                warnings.append(
                    f"liaison-en pre: repli {respell!r} pour {w1!r} "
                    f"dérivé ({got!r} != {expected!r}) — ignoré")
                continue
            edits.append((s1, e1, respell))          # W1 rewritten alone
        else:
            warnings.append(
                f"liaison-en pre: aucun encodage orthographique de "
                f"l'onset linking devant {w2!r} — utiliser les modes "
                f"g2p ou post")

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
    'a.p@l') are part of the token and do not create false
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
    token_view / replace_tokens: architectural symmetry with the
        other modules — the English oracle being the identity, the
        two views coincide and the slot replacement (onset linking
        is a DISPLACEMENT) does not depend on the flag: the g2p and
        post modes produce identical outputs.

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
        warnings.append('liaison-en: structure SAMPA inattendue — no-op')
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
            warnings.append('liaison-en: alignement SAMPA échoué — '
                            'phrase laissée inchangée')
        out_sentences.append(merged)
    return ' | '.join(out_sentences)


def _merge_sentence(sent: str, words: List[str],
                    pairs: List[Optional[_Pair]],
                    g2p: G2PCallable) -> Tuple[str, bool]:
    """Align the tokens of the sentence then insert/move."""
    cache: Dict[str, str] = {}

    def view(w: str) -> str:
        # oracle == per-word of the g2p (identity): the two views
        # coincide in English, the symmetry is preserved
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

    # 2. merges (right to left to keep the offsets): the pair
    #    (W1, W2) is rewritten by the merged slot — '@'+'a.p@l' →
    #    '@.na.p@l' (an), 'faR'+'@.we' → 'fa.R@.we' (link).
    #    Chained pairs stay possible.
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
        repl = _merge_pair_tokens(pair.kind, pair.tok1, pair.insert,
                                  pair.tok2)
        if not repl:
            continue
        out = out[:s1[0]] + repl + out[s2[1]:]
    return out, True


def liaison_g2p(text: str, g2p: G2PCallable,
                warnings: Optional[list] = None,
                level: str = None) -> str:
    """``g2p`` mode: sandhi-aware English gateway.

    The base g2p first produces the SAMPA (bit-identical without a
    pair), then the pairs are merged with the oracle tokens
    (``replace_tokens=True``) — the English oracle being the
    identity, the merge amounts to the insertion/displacement, but
    the architectural path stays that of the French patch."""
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
    a→an: the /n/ is carried by the RIGHT slot, in onset —
    ``('a', 'apple', '@', 'a.p@l')`` → ``('@', 'na.p@l')``; onset
    linking: displacement — ``('far', 'away', 'faR', '@.we')`` →
    ``('fa', 'R@.we')``.
    """
    decision = _decide_level(w1, w2, tok1, tok2, level)
    if not decision:
        return None
    kind, ins = decision
    if kind == 'an':
        return (tok1, ins + tok2)
    split = _split_final_consonant(tok1)
    if not split:
        return None
    return (split[0], ins + tok2)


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
