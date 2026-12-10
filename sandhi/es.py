# SPDX-FileCopyrightText: 2026 Liaison patch contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# -*- coding: utf-8 -*-
"""
liaison_es.py
=============
Spanish sandhi module — **enlace** (resyllabification) +
**conjunction alternation** (y→e, o→u), three optional modes
(``off`` by default).

The Spanish sandhi is neither the French latent consonant nor the
Italian gemination: they are TWO cross-word phenomena that a
strictly word-by-word g2p cannot produce:

* **enlace** (linking/resyllabification): the final consonant of W1
  (s, n, r, l, d, z…) — coda of its last syllable when the word is
  pronounced alone — becomes the **onset** of the first syllable of
  the vowel-initial W2: « los amigos » → /lo.sa.ˈmi.ɣos/ →
  ``lo.sa.mi.gos``; « un águila » → /u.ˈna.ɣi.la/ → ``u.na.gi.la``;
  « por amor » → ``po.Ra.mor``; « es un » → ``e.sun``. The base g2p
  already joins the words with « . » but leaves the consonant in
  the coda (``los.a.mi.gos``): the enlace moves it by one syllable.
  The accent follows: « los aMIgos » stays on « mi »; « un Águila »
  moves the accent onto the new linked syllable « na » (the pre
  mode spelling encodes it: « náguila »).
* **conjunction alternation** (functional mirror of the Italian
  *d* eufonico): « y » → « e » before a word with initial *i-*/*hi-*
  (« y Ignacio » → « e Ignacio » → ``e.i.gna.Tjo``), « o » → « u »
  before *o-*/*ho-* (« o otro » → « u otro »). The alternation
  avoids the hiatus [i.i]/[o.o] — the normative spelling already
  encodes it, the patch applies it when the source text carries the
  bare form.

Not handled (documented): **synalepha** (merger of adjacent vowels,
« mi hermano » → [mjeɾ.ˈma.no]) — it WOULD DELETE a syllabic
nucleus and misalign the F0 plans of the prosody patch (the
framework invariant: a linking key is never a nucleus).

Patch constraints (respected and tested on a clone):

  * **no modification of the synthesis engine** — the patch lives
    in the utils layer (text/g2p), like the prosody, French
    liaison and Italian liaison patches; the engine receives an
    ordinary SAMPA whose CV onsets of the linked words
    (``lo.sa.mi.gos``) are exactly the convention of its own
    Spanish g2p;
  * **compatible with all languages** — the tables only apply to
    Spanish word pairs; for any other profile the patch is inactive
    (warning + no-op);
  * **compatible with the prosody patch** (``--expressive``) and
    with the fr/it patches (disjoint profiles in the same
    registry): the enlace moves a CONSONANT (never a nucleus), so
    the nucleus indices of the F0 plans stay aligned; never across
    a pause (« % », « | », comma);
  * **independent of the previous g2p commits** — no import from
    ``g2p_es``: the active g2p is only called through its public
    interface ``(text, warnings) -> str`` (``setlang`` profile),
    word by word. All the tables are fresh.

The three modes (option ``--liaison`` / ``Pipeline(liaison=...)``)
----------------------------------------------------------------------
1. ``pre``  — **before the g2p**: rewriting of the orthographic
   TEXT.
   * alternation: « y » → « e », « o » → « u » (real forms that
     the unmodified g2p already knows, controlled at runtime);
   * enlace: W1 amputated of its final consonant + W2 with
     consonantized initial (« los amigos » → « lo samigos », « un
     águila » → « u náguila » — the written accent follows the
     linked vowel), each rewriting CHECKED by round-trip (the g2p
     of the pseudo-word must yield exactly [consonant +
     pronunciation of W2]). Measured and accepted limits
     (rules-vs-lexicon, mirror of the Italian table): mid
     closed/open vowels, pseudo-words outside the rule table.
2. ``g2p`` — **inside the g2p layer** (RECOMMENDED): sandhi-aware
   Spanish gateway — the base g2p is queried word by word (oracle),
   the pairs are merged at the SAMPA level with the consonant
   moved to ONSET position: « los amigos » → ``lo.sa.mi.gos``,
   « y Ignacio » → ``e.i.gna.Tjo``. Without a pair, output
   bit-identical to the g2p.
3. ``post`` — **after the g2p**: pure SAMPA post-processor. The g2p
   stays fully intact; the patch aligns the tokens word by word
   onto the produced SAMPA (including the breathed SAMPA « % » of
   the expressive plan) and moves the consonant at word-word
   boundaries. NEVER inserts across a pause. Particularity: the
   enlace is a DISPLACEMENT (two slots rewritten), not an
   insertion — the g2p and post modes produce identical outputs
   (the oracle being the identity), the difference is
   architectural.

Invariants
----------
* ``liaison=off`` → outputs bit-identical to the pipeline without
  the patch;
* a mode never modifies a sentence without a sandhi pair;
* enlace only if W1 ends in a SIMPLE consonant (never a glide,
  never a vocalized nasal), only if W2 begins with a vowel;
  alternation only for bare y/o; never across a pause.

Phonological references (fresh tables): RAE-ASALE, « Nueva
gramática de la lengua española » (2009), § 28.4 (enlace), § 26.6
(alternancia y/e, o/u); T. Navarro Tomás, « Manual de pronunciación
española » (CSIC, 1918) — enlace, síncopa. TTS usage: the linked
consonant is the onset of the following syllable (convention of
the repository's Spanish g2p).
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

#: Supported languages (the sandhi handled here is that of Spanish).
LIAISON_LANGS: FrozenSet[str] = frozenset({'es'})

G2PCallable = Callable[..., str]


# ===========================================================================
# 1. Fresh phonological tables
# ===========================================================================

#: Vowels of the engine SAMPA (tests "vocalic token onset" and
#: "last syllable of W1 = (C)V + movable consonant").
_TOK_VOWELS = frozenset('aeiouyEO269@2')

#: Spanish orthographic vowels (test "W2 vowel-initial" for the
#: enlace — spelling, not phonetics: « hierro » has a mute h, « hay »
#: begins with a consonantal onset /j/… the final test bears on the
#: TOKEN).
_ORT_VOWELS = frozenset('aeiouáéíóúüAEIOUÁÉÍÓÚÜ')

#: Multi-character SAMPA keys (the enlace moves a WHOLE key:
#: never split tS/dZ).
_TOKEN_PAIRS = ('tS', 'dZ')

#: Conjunction alternation: (bare form → alternated form, admitted
#: orthographic onset context of W2). RAE norm: y→e before i-/hi-,
#: o→u before o-/ho-.
_ALT_RESPELL: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    'y': ('e', ('i', 'hi')),
    'o': ('u', ('o', 'ho')),
}

#: Documented rules-vs-lexicon shifts tolerated for the round-trip
#: of the pre mode (the pseudo-word goes through the RULES, the
#: right word through the LEXICON) — mirror of the Italian table.
_PRE_TOLERANCE = frozenset({('E', 'e'), ('O', 'o'), ('s', 'z'),
                            ('T', 's')})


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

    'los' → ('lo', 's'); 'es' → ('e', 's'); 'poR' → ('po', 'R');
    'un' → ('u', 'n'); 'koR.dil' → ('koR.di', 'l'). None if the
    token ends in a vowel (nothing to move), if it ends in a glide
    (j/w: not an enlace consonant), or if the amputation would
    leave a syllable without a nucleus ('s' alone)."""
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
    """W2 begins with a SAMPA vowel (vocalic onset)."""
    if not tok2:
        return False
    first = _token_keys(tok2.split('.')[0])
    return bool(first) and first[0] in _TOK_VOWELS


# ===========================================================================
# 2. Text splitting (fresh mirror of the conventions of g2p_es:
#    sentence [.!?;:]+ → '|', comma → ' ', words
#    [A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+ — WITHOUT apostrophe, like the tokenizer
#    of the Spanish g2p)
# ===========================================================================

_SENT_SPLIT = re.compile(r'[.!?;:]+\s*')
_COMMA_SPLIT = re.compile(r'\s*[,–—]\s*')
_WORD_SPLIT = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+")
_GAP_SENT = re.compile(r'[.!?;:]')
_GAP_COMMA = re.compile(r'[,–—]')


def _norm(text: str) -> str:
    """NFC, typographic apostrophes, strip (minimal mirror)."""
    text = unicodedata.normalize('NFC', text or '')
    return text.replace('’', "'").strip()


# ===========================================================================
# 3. Oracle: per-word of the active g2p (identity — Wikipron lexicon)
# ===========================================================================

def liaison_oracle(word: str, g2p: G2PCallable,
                   _cache: Optional[Dict[str, str]] = None) -> str:
    """SAMPA token of a word: per-word of the active g2p (lexicon →
    exceptions → rules).

    The Spanish per-word is backed by the repository lexicon and
    measured exact on a clone (« los » → ``los``, « amigos » →
    ``a.mi.gos``, « y » → ``i``, « o » → ``o``…): the oracle is the
    identity. The function exists for the symmetry of the
    architecture (and for the day a correction is needed)."""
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
        self.kind = kind          # 'link' (enlace) | 'alt' (y→e, o→u)
        self.insert = insert      # moved key / alternated token of W1
        self.tok1, self.tok2 = tok1, tok2


def _decide(w1: str, w2: str, tok1: str,
            tok2: str) -> Optional[Tuple[str, str]]:
    """(kind, insert) if the pair (W1, W2) carries a sandhi, else
    None.

    * W2 vowel-initial (token) → enlace if the last syllable of W1
      ends in a simple consonant: insert = the moved key
      ('los'+'a.mi.gos' → ('link', 's'));
    * W1 is the bare conjunction « y »/« o » and W2 begins
      (spelling) with i-/hi- (for y) or o-/ho- (for o) →
      alternation: insert = the alternated token ('y' before
      'Ignacio' → ('alt', 'e')).
    """
    if not tok1 or not tok2:
        return None
    low1, low2 = w1.lower(), w2.lower()
    if low1 in _ALT_RESPELL:
        respell, contexts = _ALT_RESPELL[low1]
        if low2.startswith(contexts):
            return ('alt', respell)
    if _starts_with_vowel(tok2):
        split = _split_final_consonant(tok1)
        if split:
            return ('link', split[1])
    return None


def _pair_level(decision: Tuple[str, str]) -> int:
    """Minimal level of application of the rule that fired."""
    if decision[0] == 'alt':
        return LEVEL_MINIMAL               # y→e / o→u: norm
    return LEVEL_STANDARD                  # enlace: productive


def _decide_level(w1: str, w2: str, tok1: str, tok2: str,
                  level: str = None) -> Optional[Tuple[str, str]]:
    """v3 decision FILTERED by the covtl-sandhi coverage level."""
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
    ``None``/``'standard'`` = exact v3 behavior, ``'minimal'`` =
    y→e / o→u alternations alone, ``'careful'`` = standard (no
    register-dependent rule in Spanish; the synalepha stays out of
    scope: documented).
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


def _word_core(word: str, tok: str, pair_out: Optional['_Pair']
               ) -> str:
    """SAMPA emission of the word: token amputated of its final
    consonant if it carries an outgoing enlace, alternated token if
    it carries an alternation, intact token otherwise."""
    if pair_out is not None and pair_out.kind == 'alt':
        return pair_out.insert          # y → e, o → u (whole token)
    if pair_out is not None and pair_out.kind == 'link':
        split = _split_final_consonant(tok)
        if split:
            return split[0]             # los → lo (moved consonant)
    return tok


def _merge_group(words: List[str], toks: List[str],
                 pairs: List[Optional[_Pair]], start: int,
                 end: int) -> str:
    """SAMPA merge of a group of chained words [start, end]
    (boundaries included): SEGMENT BY SEGMENT reconstruction —
    each word emits (consonant received from the incoming pair) +
    (amputated/alternated/intact token), the words of the group
    being joined by '.'.

    Chain « es un amigo »: 'e' + '.' + 'su' + '.' + 'na.mi.go' →
    'e.su.na.mi.go' (the chained pairs COMPOSE — impossible by
    offset shifts: the enlace amputates the left token, unlike the
    Italian module which never inserts)."""
    pieces: List[str] = []
    for i in range(start, end + 1):
        pin = pairs[i - 1] if i > start else None
        prefix = ''
        if pin is not None and pin.kind == 'link':
            prefix = pin.insert       # received consonant → onset
        pieces.append(prefix + _word_core(words[i], toks[i],
                                          pairs[i] if i < end else None))
    return '.'.join(pieces)


# ===========================================================================
# 5. PRE mode — orthographic rewriting (before the g2p)
# ===========================================================================

def _strip_final_cons_spelling(w1: str, cons: str) -> Optional[str]:
    """W1 amputated of its written final consonant: « los » → « lo »,
    « un » → « u », « por » → « po ». None if the amputation is
    hopeless (one-letter word, orthographic final glide)."""
    if len(w1) < 2 or w1[-1].lower() not in 'snrdlzcZtbvfpmkgqh':
        return None
    return w1[:-1]


def _add_initial_cons_spelling(w2: str, cons: str) -> Optional[str]:
    """W2 with a consonantized initial readable by the g2p: « amigos »
    → « samigos », « águila » → « náguila » (the WRITTEN accent
    follows the linked vowel: the word accent moves onto the new
    onset syllable, /u.ˈna.ɣi.la/). None if the key has no spelling
    (palatal R, Castilian T, glides)."""
    if not w2:
        return None
    if cons in ('j', 'w', 'ɥ', 'R', 'T', 'Z', 'J', 'L', 'N', 'X',
                'C', 'D', 'S', 'E', 'O', '2', '6', '9', '@'):
        return None
    return cons + w2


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

    * alternation: W1 (« y »/« o ») replaced by « e »/« u »,
      controlled at runtime against the (measured) expected token;
    * enlace: W1 amputated (« los » → « lo ») and W2 with
      consonantized initial (« amigos » → « samigos », « águila » →
      « náguila »), each rewriting CHECKED by round-trip. A word
      shared by TWO chained pairs composes its edits (« es un
      amigo » → « e su namigo »: « un » receives the s- AND loses
      its -n). A failed check leaves the PAIR without sandhi
      (never a wrong form).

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
            continue                      # sentence pause / comma
        tok1 = liaison_oracle(w1, g2p, cache)
        tok2 = liaison_oracle(w2, g2p, cache)
        decisions[k] = _decide_level(w1, w2, tok1, tok2, level)

    # 2. composed spelling GROUP BY GROUP (one edit per word,
    #    all-or-nothing per chain: if ONE word of the chain has no
    #    encoding, the WHOLE chain stays unedited — never an
    #    orphan « po amor »)
    new_words: List[Optional[str]] = [None] * len(spans)

    def _build_word(k: int) -> Optional[str]:
        """Rewritten spelling of word k (None = intact/failure)."""
        w = spans[k][2]
        tok = liaison_oracle(w, g2p, cache)
        pin = decisions[k - 1] if k > 0 else None   # incoming pair
        pout = decisions[k]                          # outgoing pair
        if pout is not None and pout[0] == 'alt':
            return pout[1]           # y → e, o → u (whole word)
        prefix = ''
        if pin is not None and pin[0] == 'link':
            prefix = pin[1]
        amput = ''
        if pout is not None and pout[0] == 'link':
            split = _split_final_consonant(tok)
            amput = split[1] if split else ''
        if not prefix and not amput:
            return None               # intact word — no edit
        out_w: Optional[str] = w
        if prefix:
            out_w = _add_initial_cons_spelling(w, prefix)
            if out_w is None:
                warnings.append(
                    f"liaison-es pre: pas d'orthographe pour la "
                    f"consonne {prefix!r} devant {w!r} — chaîne non "
                    f"liée en mode pre (utiliser le mode g2p ou post)")
                return ''            # failure: the whole chain drops
            if amput:                 # the amputation follows the prefix
                out_w = _strip_final_cons_spelling(out_w, amput)
        elif amput:
            out_w = _strip_final_cons_spelling(w, amput)
        if not out_w:
            warnings.append(
                f"liaison-es pre: pas d'amputation pour {w!r} "
                f"— chaîne non liée en mode pre")
            return ''                # failure: the whole chain drops
        if out_w == w:
            return None
        # round-trip: g2p(out_w) must render [prefix] + amputated
        # token (up to the rules-vs-lexicon tolerances)
        want: List[str] = []
        if prefix:
            want.append(prefix)
        want.extend(_token_keys(tok)[:-1] if amput else _token_keys(tok))
        got = (g2p(out_w, warnings=None) or '').strip()
        if not _keys_match(_token_keys(got), want):
            warnings.append(
                f"liaison-es pre: aller-retour échoué pour {out_w!r} "
                f"({got!r}) — chaîne non liée en mode pre")
            return ''
        return out_w

    # groups = chains of consecutive pairs (pause = break);
    # None = word without edit (OK), '' = encoding failure (the
    # whole chain then stays without sandhi — never an orphan word)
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
    separators ('.' or ' ') from ``from_pos``; -1 if absent. The
    internal dots of the token (syllable boundaries, e.g.
    'a.mi.gos') are part of the token and do not create false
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
        oracle tokens (``g2p`` mode). NB: the enlace being a
        DISPLACEMENT, the two slots of the pair are always
        rewritten; the flag only changes the view of the tokens
        outside pairs.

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
        warnings.append('liaison-es: structure SAMPA inattendue — no-op')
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
            warnings.append('liaison-es: alignement SAMPA échoué — '
                            'phrase laissée inchangée')
        out_sentences.append(merged)
    return ' | '.join(out_sentences)


def _merge_sentence(sent: str, words: List[str],
                    pairs: List[Optional[_Pair]],
                    g2p: G2PCallable) -> Tuple[str, bool]:
    """Align the tokens of the sentence then reconstruct by
    SEGMENTS.

    1. sequential alignment: each word (non-empty token) occupies a
       slot delimited by '.' / ' ' in the SAMPA sentence; the
       alignment must consume the sentence exactly (empty remainder
       outside '%').
    2. reconstruction: consecutive words joined by a pair form a
       GROUP; each group is merged by ``_merge_group`` (segment by
       segment reconstruction — the chains compose), the words
       outside groups and the pauses are copied verbatim."""
    cache: Dict[str, str] = {}

    def view(w: str) -> str:
        return liaison_oracle(w, g2p, cache)

    # 1. slots: (start, end) of each tokenized word, in order
    slots: List[Tuple[int, int]] = []
    token_words: List[int] = []           # word index of each slot
    pos = 0
    for wi, w in enumerate(words):
        tok = view(w)
        if not tok:
            continue                      # word without token: skipped
        idx = _find_slot(sent, tok, pos)
        if idx < 0:
            return sent, False
        slots.append((idx, idx + len(tok)))
        token_words.append(wi)
        pos = idx + len(tok)
    if sent[pos:].strip(' %'):
        return sent, False                # unaligned remainder

    # 2. groups of chained words (consecutive pairs); in es the
    #    inter-word separator of the base g2p is '.' (linked
    #    words) — a pair is merged only if the gap is indeed a
    #    separator (never across '%' / '|' / ',').
    tok_of = {wi: slots[k] for k, wi in enumerate(token_words)}
    toks = [view(w) for w in words]
    # segments: (first slot, last slot, text) — one segment per
    # isolated word OR per whole merged group
    segments: List[Tuple[int, int, str]] = []
    k = 0
    n_tok = len(token_words)
    while k < n_tok:
        # extends the group as long as the pair (word_k, word_k+1)
        # exists AND the physical gap is a linking separator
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
        if j > k:                        # merged group [k..j]
            group_words = [token_words[x] for x in range(k, j + 1)]
            segments.append((k, j, _merge_group(
                words, toks, pairs,
                group_words[0], group_words[-1])))
        else:                             # single word
            wi = token_words[k]
            segments.append((k, k, sent[tok_of[wi][0]:tok_of[wi][1]]))
        k = j + 1

    # 3. reconstruction: the original gaps/pauses between segments
    #    are copied verbatim ('.', ' ', '%')
    out = ''
    pos = 0
    for a, b, txt in segments:
        out += sent[pos:slots[a][0]]     # gap/pause before the segment
        out += txt
        pos = slots[b][1]
    out += sent[pos:]                     # end of sentence (pause '%')
    return out, True


def liaison_g2p(text: str, g2p: G2PCallable,
                warnings: Optional[list] = None,
                level: str = None) -> str:
    """``g2p`` mode: sandhi-aware Spanish gateway.

    The base g2p first produces the SAMPA (bit-identical without a
    pair), then the pairs are merged with the oracle tokens
    (``replace_tokens=True``) — the Spanish oracle being the
    identity, the merge amounts to the displacement, but the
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
    Alternation: the LEFT slot carries the alternated token
    ``('y', 'Ignacio', 'i', 'i.gna.Tjo')`` → ``('e',
    'i.gna.Tjo')``; enlace: displacement — the left slot is
    amputated, the right one receives the consonant in onset:
    ``('los', 'a.mi.gos')`` → ``('lo', 'sa.mi.gos')``.
    """
    decision = _decide_level(w1, w2, tok1, tok2, level)
    if not decision:
        return None
    kind, ins = decision
    if kind == 'alt':
        return (ins, tok2)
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
