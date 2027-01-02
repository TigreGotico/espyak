"""Translation of a whole clause, the way espeak does it.

espeak does not translate words one at a time. TranslateClause writes the clause to one buffer
and goes through it with a state that lasts until the clause ends:

* a dictionary entry can announce what follows (``$verbf``, ``$nounf``, ``$pastf``), and the next
  words choose their pronunciation from it (``$verb``, ``$noun``, ``$past``);
* a dictionary entry can cover several words, or depend on the position in the clause
  (``$atend``, ``$atstart``);
* the rules can look at the words on both sides;
* all the phonemes go to one list before the phoneme programs run (:mod:`espyak.phoneme_list`),
  which is what makes French liaison, the English linking r and ``to`` before a consonant.

:class:`ClauseTranslator` is that translation, built on the same dictionary, rules, stress and
number code as the word-level one in :mod:`espyak.api`. A language uses it when its configuration
sets ``clause_phoneme_list``.

Reference: espeak-ng 1.52.0 translate.c (TranslateClause, TranslateWord, TranslateWord2),
translateword.c (TranslateWord3) and dictionary.c (LookupDictList).
"""
import re
import unicodedata
from typing import TYPE_CHECKING, List, Mapping, Optional, Pattern, Tuple

from espyak import constants as K
from espyak import language_data
from espyak.clause_text import (
    ClauseText, TextOptions, Word, is_alpha, is_bracket, is_digit, read_clauses, split_words,
)
from espyak.dictionary import (
    LookupContext, _join_is_spurious, _unpronounceable, change_word_stress, remove_ending,
    set_word_stress, translate_rules,
)
from espyak.numbers import (
    parse_roman, roman_number_phonemes, translate_number, translate_ordinal, _translate_fraction,
)
from espyak.phoneme_list import (
    CLAUSE_TONE_NONE, SFLAG_DICTIONARY, SFLAG_LENGTHEN, SFLAG_PROMOTE_STRESS, SFLAG_SYLLABLE,
    ClausePhonemes, ListPhoneme, is_stress_mark,
)
from espyak.phoneme_tab import phPAUSE, phSTRESS, phVOWEL, Phoneme, PhonemeTable

if TYPE_CHECKING:
    from espyak.api import G2P

SWITCH = "_^_"                      # phonSWITCH + language: translate the word in that language
_TABLE_OPEN, _TABLE_CLOSE = "\ue010", "\ue011"  # a phoneme table switch inside a phoneme string
# espeak reads thousands groups to the end of its clause buffer (N_TR_SOURCE); longer than that is
# not a number, and int() refuses more than 4300 digits
_MAX_GROUPED_DIGITS = 800
_TABLE_RE = re.compile("%s([^%s]*)%s" % (_TABLE_OPEN, _TABLE_CLOSE, _TABLE_CLOSE))
_PRIMARY_RE = re.compile(r"(?<!')'(?!['!])")
_CONTEXT = 60                       # characters of the clause the rules can see on each side
_NOT_IN_CLAUSE = 1 << 30            # "distance to the clause end" of text outside the clause

_NO_WORD = Word(0)


class _Buffer:
    """A clause buffer, or a copy of one word of it (``number_buf``, ``word_replaced``)."""

    __slots__ = ("chars", "clause_end")

    def __init__(self, chars: List[str], clause_end: Optional[int] = None) -> None:
        self.chars = chars
        self.clause_end = clause_end

    def end_of_word(self, pos: int) -> int:
        """Position of the space after the word at `pos`."""
        chars = self.chars
        while pos < len(chars) and chars[pos] not in " \0":
            pos += 1
        return pos

    def word(self, pos: int) -> str:
        """The word at `pos`."""
        return "".join(self.chars[pos:self.end_of_word(pos)])

    def at(self, pos: int) -> str:
        """The character at `pos`, or a NUL past the end."""
        return self.chars[pos] if 0 <= pos < len(self.chars) else "\0"

    def context(self, pos: int) -> Tuple[str, str]:
        """The text before and after the word at `pos`, for the rules."""
        end = self.end_of_word(pos)
        before = "".join(self.chars[max(0, pos - _CONTEXT):pos])
        after = "".join(self.chars[end:end + _CONTEXT])
        return before, after + " \0"


def _digit_re(chars_ignore: Mapping[int, Optional[str]]) -> Pattern[str]:
    """Match phoneme input, or decimal digits. A character that the clause reader drops (a soft
    hyphen) can stand between the two brackets: the word splitter does not see it."""
    dropped = "".join(re.escape(chr(c)) for c, new in chars_ignore.items() if not new)
    gap = "[%s]*" % dropped if dropped else ""
    return re.compile(r"\[%s\[.*?(?:\]%s\]|\Z)|\d+" % (gap, gap), re.S)


def _ascii_digits(text: str, digit_re: Pattern[str]) -> str:
    """Write the decimal digits of other scripts (Arabic, Devanagari, full width...) as 0-9, so
    that they are read as numbers. espeak-ng drops them. ``[[phoneme input]]`` is not changed."""
    if text.isascii():
        return text
    return digit_re.sub(
        lambda m: m[0] if m[0][0] == "[" or m[0].isascii()
        else "".join(str(unicodedata.decimal(c)) for c in m[0]), text)


class ClauseTranslator:
    """Clause-level translation for one :class:`espyak.api.G2P`."""

    def __init__(self, g2p: "G2P") -> None:
        self.g2p = g2p
        self.tr = g2p._tr
        self.dict = g2p._dict
        self.mnem = g2p._mnem
        self.config = config = g2p._config
        self.table: PhonemeTable = g2p.phoneme_table
        self.numbers = config.get("numbers", K.NUM_HUNDRED_AND)
        self.max_digits = config.get("max_digits", 14)
        self.vowel_pause = config.get("vowel_pause", 0) & 0x30
        self.english = self.tr.translator_name == K.L("e", "n")
        comma = bool(self.numbers & K.NUM_DECIMAL_COMMA)
        self.options = TextOptions(
            translator=g2p._base_lang[:2],
            punct_within_word="'" + config.get("punct_within_word", ""),
            thousands_sep=config.get("thousands_sep", "." if comma else ","),
            decimal_sep="," if comma else ".",
            ordinal_dot=bool(self.numbers & K.NUM_ORDINAL_DOT),
            tone_numbers=bool(config.get("tone_numbers")),
            char_plus_apostrophe=config.get("char_plus_apostrophe", ""),
            letter_bits_offset=config.get("letter_bits_offset", 0),
            replacements=dict(g2p._rules.replacements or ()),
        )
        self.options.chars_ignore.update(config.get("chars_ignore", {}))
        self._digit_re = _digit_re(self.options.chars_ignore)
        self.phonemes = ClausePhonemes(g2p._phsource, self.table, config,
                                       g2p._voice_cfg.replaces)
        self.voice = self               # the voice's own translator (C: `translator`)
        self._foreign: List["ClauseTranslator"] = []    # other languages used in this text
        self._token_len = max(len(m) for m in self.table.phonemes)
        self._reset()

    # -- the clause ---------------------------------------------------------------------------

    def _reset(self) -> None:
        """The state TranslateClause clears at the start of a clause."""
        tr = self.tr
        tr.expect_verb = 0
        self.expect_verb_s = self.expect_noun = self.expect_past = 0
        self.prev_flags = 0             # tr->prev_dict_flags
        self.prepause_timeout = 0
        self.pre_pause = 0              # global pre_pause: a pause asked for by a bracket
        self.skipwords = 0              # dictionary_skipwords
        self.word_phonemes = ""         # word_phonemes
        self.repeated, self.repeat_count = "", 0
        self.plist: List[ListPhoneme] = []
        self.is_sentence = True
        self.upper_count = self.lower_count = 0
        self.switched = False           # this is the second translator of another language

    def phonemize(self, text: str, ipa: bool = True, tie: Optional[str] = None,
                  separator: Optional[str] = None) -> str:
        """Translate text, clause by clause. The clauses are joined with a space."""
        out = []
        self._foreign = []
        if not self.g2p.force_compat:
            text = _ascii_digits(text, self._digit_re)
        for clause in read_clauses(text, self.options):
            rendered = self._translate_clause(clause, ipa, tie, separator)
            if rendered:
                out.append(rendered)
        return " ".join(out)

    def _translate_clause(self, clause: ClauseText, ipa: bool, tie: Optional[str],
                          separator: Optional[str]) -> str:
        """Port of TranslateClause, from the word loop on (translate.c:1492)."""
        chars, words, clause_end = split_words(clause, self.options)
        if not words:
            return ""
        buf = _Buffer(chars, clause_end)
        self._reset()
        self.is_sentence = clause.is_sentence
        self.upper_count, self.lower_count = clause.upper_count, clause.lower_count
        self.plist = [ListPhoneme(self.table.get("_"), self.table)]
        tone = 0
        saved = self._enter()
        try:
            for ix, word in enumerate(words):
                self.pre_pause = 0
                flags = self._add_word(buf, word.start, words, ix, word.pre_pause)
                if self.pre_pause and ix + 1 < len(words):
                    words[ix + 1].pre_pause = max(words[ix + 1].pre_pause, self.pre_pause)
                if flags & K.FLAG_SPELLWORD:
                    for c in buf.word(word.start):
                        letter = _Buffer(["\0", " ", c] + [" "] * 6 + ["\0"])
                        self._add_word(letter, 2, words, ix, 0)
                if (flags & (K.FLAG_ALLOW_DOT | K.FLAG_NEEDS_DOT) and clause.dot_after_last_word
                        and ix == len(words) - 1 - self.skipwords):
                    tone = CLAUSE_TONE_NONE     # the dot of an abbreviation, not of a sentence
                if flags & K.FLAG_SKIPWORDS:
                    for k in range(ix + 1, min(ix + 1 + self.skipwords, len(words))):
                        words[k].flags |= K.FLAG_DELETE_WORD
        finally:
            self._leave(saved)
            self.tr.expect_verb = 0
        for _ in range(2):
            self.plist.append(ListPhoneme(self.table.get("_:"), self.table, sourceix=True))
        plist = self.phonemes.make_list(self.plist)
        self.phonemes.set_tonic(plist, tone)
        return self.phonemes.to_text(plist, ipa=ipa, tie=tie, separator=separator)

    # -- one word: TranslateWord2 -------------------------------------------------------------

    def _add_word(self, buf: _Buffer, pos: int, words: List[Word], ix: int, pre_pause: int) -> int:
        """Port of TranslateWord2 (translate.c:290): translate a word and add its phonemes to the
        clause list. Returns the dictionary flags."""
        word = words[ix]
        wflags = word.flags
        if buf.at(pos) == " ":
            pos += 1                    # a dot that was removed: what follows it is the word
        if wflags & K.FLAG_DELETE_WORD or buf.at(pos) in " \0":
            return 0
        self.prepause_timeout = max(0, self.prepause_timeout - 1)
        source = self
        switch_to: Optional[PhonemeTable] = None

        if wflags & K.FLAG_PHONEMES:
            # the private characters that mark a change of table are not phoneme input
            ph = buf.word(pos).replace(_TABLE_OPEN, "").replace(_TABLE_CLOSE, "")
            flags = K.FLAG_FOUND
        else:
            original = list(buf.word(pos))
            flags, ph, replaced = self._translate(buf, pos, words, ix, True)
            if flags & K.FLAG_SPELLWORD:
                buf.chars[pos:pos + len(original)] = original
                return flags
            if (flags & K.FLAG_COMBINE and ix + 1 < len(words)
                    and not words[ix + 1].flags & K.FLAG_PHONEMES):
                flags, ph = self._combine(buf, pos, words, ix, flags, ph)
            for _attempt in range(2):
                if not ph.startswith(SWITCH):
                    break
                buf.chars[pos:pos + len(original)] = original
                other = self.g2p._switch_g2p(ph[len(SWITCH):].strip().lower() or "en")
                if other is None:
                    ph = "@@"
                    break
                source = other.clause_translator()
                switch_to = source.table
                word.flags |= K.FLAG_TRANSLATOR2
                flags, ph, replaced = self._translate_foreign(source, buf, pos, words, ix, replaced)
            if ph.startswith(SWITCH):
                return K.FLAG_SPELLWORD
            if not wflags & K.FLAG_HYPHEN:
                if flags & K.FLAG_PAUSE1:
                    pre_pause = max(pre_pause, 1)
                if (flags & K.FLAG_PREPAUSE and not wflags & (K.FLAG_LAST_WORD | K.FLAG_FIRST_WORD)
                        and not words[ix - 1].flags & K.FLAG_FIRST_WORD
                        and self.prepause_timeout == 0):
                    pre_pause = max(pre_pause, 4)
                    self.prepause_timeout = 3

        plist = self.plist
        while pre_pause > 0:
            plist.append(ListPhoneme(self.table.get("_:" if pre_pause > 1 else "_!"), self.table))
            pre_pause -= 2
            self.prev_flags = 0
        first = len(plist)
        if switch_to is not None:
            if plist[-1].is_switch:
                plist.pop()
                first -= 1
            plist.append(ListPhoneme.switch(switch_to))
        flags = self._add_phonemes(ph, source, flags, wflags)
        if not wflags & K.FLAG_HYPHEN and len(plist) > first:
            plist[first].sourceix = True
        if switch_to is not None:
            plist.append(ListPhoneme.switch(self.table))
        self.prev_flags = flags
        return flags

    def _combine(self, buf: _Buffer, pos: int, words: List[Word], ix: int, flags: int, ph: str
                 ) -> Tuple[int, str]:
        """Port of CombineFlag (translate.c:1699): a preposition marked with $combine makes one
        word with the next one (cs `na stole`, pl `nie ma`). Returns the flags and phonemes."""
        limit = self.config.get("combine_words", 0)
        end = buf.end_of_word(pos)
        if not is_alpha(buf.at(end + 1)):
            return flags, ph
        skipwords = self.skipwords
        next_flags, next_ph, _ = self._translate(buf, end + 1, words, ix + 1, False)
        if (next_flags & K.FLAG_WAS_UNPRONOUNCABLE or next_ph.startswith(SWITCH)
                or limit & 0x100 and not next_flags & K.FLAG_ALT_TRANS
                or limit & 0x200 and words[ix + 1].flags & K.FLAG_LAST_WORD):
            self.skipwords = skipwords
            return flags, ph
        buf.chars[end] = "-"
        words[ix].flags &= ~K.FLAG_ALL_UPPER
        flags, ph, _ = self._translate(buf, pos, words, ix, False)
        if limit and sum(1 for _m, p in self._tokens(ph)
                         if p is not None and p.type == phVOWEL) > limit & 0x1f:
            buf.chars[end] = " "
            flags, ph, _ = self._translate(buf, pos, words, ix, False)
        else:
            flags = (flags or next_flags) | K.FLAG_SKIPWORDS
            self.skipwords = 1
        return flags, ph

    def _add_phonemes(self, ph: str, source: "ClauseTranslator", flags: int, wflags: int) -> int:
        """The last part of TranslateWord2: phoneme codes -> entries with stress levels. Returns
        the flags, with FLAG_DOUBLING when a phoneme asks for it (`_X1`)."""
        plist = self.plist
        table = source.table
        given = SFLAG_DICTIONARY if flags & K.FLAG_FOUND and not flags & K.FLAG_TEXTMODE else 0
        stress, next_stress = 0, 1
        prev_vowel = -1
        next_tone = None
        strongest: Optional[ListPhoneme] = None
        first_phoneme = True
        new_word = False
        skip_pause = bool(wflags & K.FLAG_HYPHEN)
        for mnem, phoneme in source._tokens(ph):
            if phoneme is None:
                if mnem == "||":
                    new_word = True
                else:
                    table = self.g2p._phsource.table(mnem) or table
                    plist.append(ListPhoneme.switch(table))
                skip_pause = False
                continue
            if skip_pause and phoneme.type == phPAUSE:
                skip_pause = False      # no pause at the start of a word after a hyphen
                continue
            skip_pause = False
            if phoneme.type == phSTRESS:
                if is_stress_mark(phoneme):
                    next_stress = phoneme.stress_type
                elif prev_vowel >= 0:
                    plist[prev_vowel].tone_ph = phoneme
                else:
                    next_tone = phoneme
                continue
            if mnem == "-":
                prev_vowel = len(plist) - 1
                plist[prev_vowel].synthflags |= SFLAG_SYLLABLE
                plist[prev_vowel].stresslevel = next_stress
                continue
            if mnem == ":":
                if plist[-1].ph.type != phPAUSE:    # a longer pause is not written
                    plist[-1].synthflags |= SFLAG_LENGTHEN
                continue
            if mnem == "_X1":
                flags |= K.FLAG_DOUBLING
                continue
            entry = ListPhoneme(phoneme, table, synthflags=given, sourceix=new_word)
            new_word = False
            if phoneme.type == phVOWEL:
                stress, next_stress = next_stress, 1
                if prev_vowel >= 0 and len(plist) - 1 != prev_vowel:
                    plist[-1].stresslevel = stress      # the consonant before belongs to it
                entry.synthflags |= SFLAG_SYLLABLE
                prev_vowel = len(plist)
                if strongest is None or stress > strongest.stresslevel:
                    strongest = entry
                entry.tone_ph, next_tone = next_tone, None
            elif first_phoneme and self.prev_flags & K.FLAG_DOUBLING:
                entry.synthflags |= SFLAG_LENGTHEN
            entry.stresslevel = stress
            plist.append(entry)
            first_phoneme = False
        if flags & K.FLAG_STRESS_END2 and strongest is not None:
            strongest.synthflags |= SFLAG_PROMOTE_STRESS
        return flags

    def _tokens(self, ph: str) -> List[Tuple[str, Optional[Phoneme]]]:
        """Split a phoneme string: (mnemonic, phoneme), ("||", None) for a word break and
        (table name, None) for a change of phoneme table."""
        out: List[Tuple[str, Optional[Phoneme]]] = []
        phonemes = self.table.phonemes
        longest = self._token_len
        i, n = 0, len(ph)
        while i < n:
            c = ph[i]
            if c == _TABLE_OPEN:
                close = ph.index(_TABLE_CLOSE, i)
                name = ph[i + 1:close]
                out.append((name, None))
                table = self.g2p._phsource.table(name)
                if table is not None:
                    phonemes = table.phonemes
                i = close + 1
                continue
            if ph.startswith("||", i):
                out.append(("||", None))
                i += 2
                continue
            if c in " \t|":
                i += 1
                continue
            limit = ph.find("||", i)
            limit = min(longest, (n if limit < 0 else limit) - i)
            for length in range(limit, 0, -1):
                phoneme = phonemes.get(ph[i:i + length])
                if phoneme is not None:
                    out.append((ph[i:i + length], phoneme))
                    i += length
                    break
            else:
                i += 1
        return out

    # -- one word: TranslateWord ----------------------------------------------------------------

    def _enter(self) -> tuple:
        """Set the shared rules translator up for a clause. Returns what _leave() puts back."""
        saved = getattr(self.tr, "unmatched", None), self.tr.priority_stress_demote
        self.tr.unmatched = self._unmatched
        self.tr.priority_stress_demote = True   # GetVowelStress, dictionary.c:889
        return saved

    def _leave(self, saved: tuple) -> None:
        """Give the rules translator back to the word-level code."""
        self.tr.unmatched, self.tr.priority_stress_demote = saved

    def _translate_foreign(self, other: "ClauseTranslator", buf: _Buffer, pos: int,
                           words: List[Word], ix: int, replaced: Optional[str]
                           ) -> Tuple[int, str, Optional[str]]:
        """Translate a word with the translator of another language. What it expects of the next
        word lasts until the end of the text, over the end of a clause, as in espeak."""
        if not any(other is t for t in self.voice._foreign):
            other._reset()              # the translator is shared: forget the texts before this one
            self.voice._foreign.append(other)
        other.is_sentence = self.is_sentence
        other.upper_count, other.lower_count = self.upper_count, self.lower_count
        other.switched = True
        other.voice = self.voice
        other.pre_pause = self.pre_pause
        saved = other._enter()
        try:
            if replaced is not None:
                buf, pos = _Buffer(list("\0 " + replaced + " \0")), 2
            result = other._translate(buf, pos, words, ix, replaced is None)
        finally:
            other._leave(saved)
            other.switched = False
            other.voice = other
        self.skipwords = other.skipwords
        self.pre_pause = other.pre_pause
        return result

    def _translate(self, buf: _Buffer, pos: int, words: List[Word], ix: int, allow_text: bool
                   ) -> Tuple[int, str, Optional[str]]:
        """Port of TranslateWord (translate.c:145): translate a word, or the text that replaces
        it. Returns (dictionary flags, phonemes, replacement text)."""
        flags, text = self._translate_word(buf, pos, words, ix)
        if not (flags & K.FLAG_TEXTMODE and text is not None and allow_text):
            return flags, self.word_phonemes, None
        word = words[ix]
        copy = _Buffer(list("\0 " + text + " \0"))
        parts = []
        p = 2
        while copy.at(p) != "\0":
            if copy.chars[p].isupper():
                word.flags |= K.FLAG_FIRST_UPPER
                copy.chars[p] = copy.chars[p].lower()[:1]
            else:
                word.flags &= ~K.FLAG_FIRST_UPPER
            skipwords = self.skipwords
            self._translate_word(copy, p, words, ix)
            parts.append(self.word_phonemes)
            for _ in range(self.skipwords + 1):
                p = copy.end_of_word(p)
                while copy.at(p) == " ":
                    p += 1
            self.skipwords = skipwords
        if parts:
            self.word_phonemes = "||".join(parts)
        return flags, self.word_phonemes, text

    def _join(self, *parts: str) -> str:
        """Join phoneme strings and keep the phonemes on both sides apart."""
        out = ""
        for part in parts:
            if out and part and not out.endswith("|") and not part.startswith("|") \
                    and _join_is_spurious(out, part.lstrip("%'=,"), self.mnem):
                out += "|"
            out += part
        return out

    def _rules(self, buf: _Buffer, pos: int, wflags: int, dict_flags: List[int],
               endings: bool) -> Tuple[str, int, str]:
        """TranslateRules on the word at `pos`: (phonemes, type of the ending, its phonemes)."""
        self.tr._spell_word = False
        ph, end_type, end_ph = translate_rules(
            self.tr, buf.word(pos), self.mnem, word_flags=wflags, want_endings=endings,
            dict_flags=dict_flags[0], pre_substituted=True, context=buf.context(pos))
        if self.tr._spell_word:
            dict_flags[0] |= K.FLAG_SPELLWORD
        return ph, end_type, end_ph

    def _translate_word(self, buf: _Buffer, pos: int, words: List[Word], ix: int
                        ) -> Tuple[int, Optional[str]]:
        """Port of TranslateWord3 (translateword.c:57). Leaves the phonemes in `word_phonemes`
        and returns the dictionary flags and the text that replaces the word."""
        tr = self.tr
        chars = buf.chars
        word = words[ix]
        wflags = word.flags
        flags = [0, 0]
        flags2 = [0, 0]
        self.skipwords = 0
        if chars[pos] == " ":
            pos += 1
        end = buf.end_of_word(pos)
        length = end - pos
        if length == 0:
            self.word_phonemes = ""
            return 0, None
        first_char, last_char = chars[pos], chars[end - 1]
        original = chars[pos:end]

        spell = False
        if length == 1 and wflags & K.FLAG_TRANSLATOR2:
            nxt = buf.at(end + 1)
            spell = (not is_alpha(nxt)
                     or language_data.alphabet_from_char(ord(last_char))
                     != language_data.alphabet_from_char(ord(nxt)))

        found, ph, text = self._lookup(buf, pos, flags, K.FLAG_ALLOW_TEXTMODE, wflags)
        if flags[0] & (K.FLAG_ALLOW_DOT | K.FLAG_NEEDS_DOT) and buf.at(end + 1) == ".":
            chars[end + 1] = " "
        if flags[0] & K.FLAG_TEXTMODE:
            return flags[0], text
        if not found and flags[0] & K.FLAG_SKIPWORDS and not flags[0] & K.FLAG_ABBREV:
            # words that belong together but have no phonemes: join them with hyphens
            p = pos
            for _ in range(self.skipwords):
                p = buf.end_of_word(p)
                chars[p] = "-"
        if length == 1 and self.skipwords == 0 and self._dotted_abbreviation(buf, pos):
            flags[:] = [K.FLAG_SKIPWORDS if self.skipwords else 0, 0]
            spell = True
        if ph.startswith(SWITCH):
            self.word_phonemes = ph
            return 0, None
        if not found and flags[0] & K.FLAG_ABBREV:
            spell = True

        is_number = False
        if not found and is_digit(first_char):
            switch = self._symbol("_0lang")
            if switch.startswith(SWITCH):
                self.word_phonemes = switch
                return 0, None
            number = self._number(buf, pos, words, ix, flags)
            if number is not None:
                found, is_number, ph = True, True, number
        if not found and wflags & (K.FLAG_ALL_UPPER | K.FLAG_FIRST_UPPER) != K.FLAG_FIRST_UPPER:
            if (self.numbers & K.NUM_ROMAN
                    or self.numbers & K.NUM_ROMAN_CAPITALS and wflags & K.FLAG_ALL_UPPER):
                nxt = words[ix + 1] if ix + 1 < len(words) else _NO_WORD
                if wflags & K.FLAG_LAST_WORD or not nxt.flags & K.FLAG_NOSPACE:
                    number = self._roman(buf, pos, wflags)
                    if number is not None:
                        found, is_number, ph = True, True, number
                        flags[0] |= K.FLAG_ABBREV
        if (wflags & K.FLAG_ALL_UPPER and 1 < length < 4 and first_char.isalpha() and not found
                and not flags[0] & K.FLAG_SKIPWORDS and self.lower_count > 3
                and self.upper_count <= self.lower_count):
            spell = True    # a short word in capitals, in a clause that is not

        if spell:
            letters = self._spell_letters(buf.word(pos))
            if letters.startswith(SWITCH):
                self.word_phonemes = letters
                return (K.FLAG_SPELLWORD if length > 1 else 0), None
            self.word_phonemes = letters
            if wflags & K.FLAG_TRANSLATOR2:
                return 0, None
            if wflags & K.FLAG_HAS_PLURAL:
                suffix = "ss" if last_char == "f" else "iz" if last_char in "hsx" else "zz"
                self.word_phonemes += translate_rules(tr, suffix, self.mnem, pre_substituted=True)[0]
            return flags[0] & K.FLAG_SKIPWORDS, None

        unpron = prefix_ph = end_ph = ""
        prefix_flags = False
        prefix_type = end_type = end_type1 = 0
        was_unpronounceable = 0

        if not found:
            # letters that cannot be pronounced are spoken one by one, until the rest can be
            wordx = pos
            peeled: List[str] = []
            rest = 999
            while 0 < rest < 3 or length > 1 and _unpronounceable(
                    tr, buf.word(wordx), len(peeled), (" ", buf.context(wordx)[1])):
                was_unpronounceable = K.FLAG_WAS_UNPRONOUNCABLE
                if chars[wordx] == "'":
                    break
                letter = self._letter(chars[wordx], buf.at(wordx + 1), bool(peeled))
                if letter.startswith(SWITCH):
                    self.word_phonemes = letter
                    return (K.FLAG_SPELLWORD if letter[len(SWITCH):].lower() == "en" else 0), None
                peeled.append(letter)
                wordx += 1
                rest = buf.end_of_word(wordx) - wordx
            unpron = self._spelling_stress(peeled)

            if chars[wordx] != " ":
                if unpron and chars[wordx] != "'":
                    chars[wordx - 1] = " "
                tr._compat_accent_s = False
                ph, end_type, end_ph = self._rules(buf, wordx, wflags, flags, True)
                if ph.startswith(SWITCH):
                    self.word_phonemes = ph
                    return 0, None
                if self.g2p.force_compat and tr._compat_accent_s and length > 2:
                    # pt pròs: espeak translates the stem alone, see docs/divergences.md
                    tr._compat_accent_s = False
                    stem = _Buffer(["\0", " "] + chars[wordx:end - 1] + [" ", "\0"])
                    ph = self._join(self._rules(stem, 2, wflags, flags, True)[0],
                                    self.g2p._compat_final_s_suffix(buf.word(wordx)))
                    end_type, end_ph = 0, ""
                if not ph and not end_ph and length == 1 and (
                        is_alpha(chars[wordx]) or chars[wordx] in language_data.DERIVED_LETTERS):
                    letters = self._spell_letters(chars[wordx])
                    self.word_phonemes = letters
                    return 0, None
                c_temp = chars[wordx - 1]

                found = False
                confirm_prefix = True
                for _loop in range(50):
                    if not end_type & K.SUFX_P:
                        break
                    if confirm_prefix and not end_type & K.SUFX_B:
                        # is the prefix still one, once the suffix is removed?
                        ph2, end2, end_ph2 = self._rules(
                            buf, wordx, wflags | K.FLAG_NO_PREFIX, flags, True)
                        if end2:
                            saved = self._remove_ending(buf, wordx, end2)[1]
                            ph, end_type, end_ph = self._rules(buf, wordx, wflags, flags, True)
                            chars[wordx:wordx + len(saved)] = saved
                            if not end_type & K.SUFX_P:
                                ph, end_type, end_ph = ph2, end2, end_ph2
                            confirm_prefix = False
                            continue
                    prefix_type = end_type
                    if prefix_type & K.SUFX_V:
                        tr.expect_verb = 1
                    chars[wordx - 1] = c_temp
                    prefix_start = wordx
                    if prefix_type & K.SUFX_B:
                        wordx += prefix_type & 0x3f
                    else:
                        wordx += prefix_type & 0xf
                    c_temp = chars[wordx - 1]
                    chars[wordx - 1] = " "
                    confirm_prefix = True
                    wflags |= K.FLAG_PREFIX_REMOVED
                    if prefix_type & K.SUFX_B:
                        prefix = _Buffer(["\0", " "] + chars[prefix_start:wordx - 1] + [" ", "\0"])
                        prefix_ph = ph
                        found, ph, _ = self._lookup(prefix, 2, flags, 0, wflags)
                        if found:
                            prefix_ph = ph
                        if flags[0] & K.FLAG_ABBREV:
                            prefix_ph = self._spell_letters(prefix.word(2))
                    else:
                        prefix_ph = self._join(prefix_ph, end_ph)
                    end_ph = ""
                    end_type = 0
                    found, ph, _ = self._lookup(buf, wordx, flags2, K.SUFX_P, wflags)
                    if flags[0] == 0:
                        flags[:] = flags2
                    else:
                        prefix_flags = True
                    if not found:
                        ph, end_type, end_ph = self._rules(
                            buf, wordx, wflags & (K.FLAG_HYPHEN_AFTER | K.FLAG_PREFIX_REMOVED),
                            flags, True)
                        if ph.startswith(SWITCH):
                            chars[wordx - 1] = c_temp
                            self.word_phonemes = ph
                            return 0, None

                if end_type and not end_type & K.SUFX_P:
                    end_type1 = end_type
                    ph2 = ph
                    end_flags, saved = self._remove_ending(buf, wordx, end_type)
                    more = True
                    while more:
                        more = False
                        ph = ""
                        if prefix_ph:
                            # the stem with its prefix, then without
                            chars[wordx - 1] = c_temp
                            found, ph, _ = self._lookup(buf, pos, flags2, end_flags, wflags)
                            chars[wordx - 1] = " "
                            if ph.startswith(SWITCH):
                                self.word_phonemes = ph
                                return 0, None
                            if flags[0] == 0:
                                flags[:] = flags2
                            if found:
                                prefix_ph = ""
                            elif flags2[0]:
                                prefix_flags = True
                        if not found:
                            found, ph, _ = self._lookup(buf, wordx, flags2, end_flags, wflags)
                            if ph.startswith(SWITCH):
                                self.word_phonemes = ph
                                return 0, None
                            if flags[0] == 0:
                                flags[:] = flags2
                        if not found:
                            if end_type & K.SUFX_Q:
                                ph = ph2
                            else:
                                if end_flags & K.FLAG_SUFX:
                                    wflags |= K.FLAG_SUFFIX_REMOVED
                                if end_type & K.SUFX_A:
                                    wflags |= K.FLAG_SUFFIX_VOWEL
                                if end_type & K.SUFX_M:
                                    end_ph2 = end_ph
                                    ph, end_type, end_ph = self._rules(buf, wordx, wflags, flags,
                                                                       True)
                                    if (end_type & K.SUFX_P and not ph.strip()
                                            and not self.g2p.force_compat):
                                        # espeak loses the stem here (nl nadelige), see
                                        # docs/divergences.md: keep it
                                        ph = self._rules(buf, wordx, wflags, flags, False)[0]
                                        end_type, end_ph = 0, ""
                                    end_ph = self._join(end_ph, end_ph2)
                                    if end_type and not end_type & K.SUFX_P:
                                        end_flags = self._remove_ending(buf, wordx, end_type)[0]
                                        more = True
                                else:
                                    ph = self._rules(buf, wordx, wflags, flags, False)[0]
                                    end_type = 0
                                if ph.startswith(SWITCH):
                                    self.word_phonemes = ph
                                    return 0, None
                    if not end_type1 & K.SUFX_T:
                        ph = self._join(ph, end_ph)
                        end_ph = ""
                    chars[wordx:wordx + len(saved)] = saved
                chars[wordx - 1] = c_temp

        # the stress of the word
        dflags = flags[0]
        if prefix_flags or _PRIMARY_RE.search(prefix_ph) or "''" in prefix_ph:
            if self.config.get("lopt_prefixes") or prefix_type & K.SUFX_T:
                ph = self._stress(ph, dflags, tonic=3)
                head = _PRIMARY_RE.search(prefix_ph)
                if head:
                    prefix_ph = (prefix_ph[:head.end()]
                                 + _PRIMARY_RE.sub(",,", prefix_ph[head.end():]))
            ph = self._stress(self._join(unpron, prefix_ph, ph), dflags)
        else:
            if is_number:
                ph = self.g2p._stress_number_words(ph, tonic=-1)
                ph = ph.replace("||_!", "_!||")     # the pause ends the group before
            else:
                ph = self._stress(ph, dflags, control=2 if end_ph else 0)
            ph = self._join(unpron, prefix_ph, ph)
        ph = self._join(ph, end_ph)

        if wflags & K.FLAG_LAST_WORD:
            flags[0] &= ~K.FLAG_PAUSE1
        last = words[ix + self.skipwords] if ix + self.skipwords < len(words) else _NO_WORD
        if wflags & K.FLAG_HYPHEN and tr.stress_flags & K.S_HYPEN_UNSTRESS:
            ph = change_word_stress(tr, ph, self.mnem, 3)
        elif last.flags & K.FLAG_LAST_WORD:
            if flags[0] & (K.FLAG_STRESS_END | K.FLAG_STRESS_END2):
                ph = change_word_stress(tr, ph, self.mnem, 4)
            elif flags[0] & K.FLAG_UNSTRESS_END:
                ph = change_word_stress(tr, ph, self.mnem, 3)

        self._expect(end_type1, flags[1])
        if length == 1 and self.english and first_char.isalpha() and first_char != "i":
            flags[0] |= K.FLAG_ALLOW_DOT    # a single letter before a dot is an abbreviation
        ph = self.g2p._apply_alt_attribute(ph, flags[0])
        chars[pos:pos + len(original)] = original
        self.word_phonemes = ph
        return flags[0] | was_unpronounceable, None

    def _stress(self, ph: str, dflags: int, tonic: int = -1, control: int = 0) -> str:
        """SetWordStress for a word. In a language with vowel_pause 0x10 or 0x20 a word that
        starts with a vowel gets a break before it (dictionary.c:1366)."""
        ph = set_word_stress(self.tr, ph, self.mnem, dflags, tonic=tonic, control=control)
        if self.vowel_pause:
            tokens = [(m, p) for m, p in self._tokens(ph) if p is not None]
            first = next((i for i, (_m, p) in enumerate(tokens) if p.type != phSTRESS), None)
            if first is not None and tokens[first][1].type == phVOWEL:
                stressed = any(p.stress_type >= 4 for _m, p in tokens[:first])
                ph = ("_!" if self.vowel_pause & 0x20 and stressed else "_|") + " " + ph
        return ph

    def _expect(self, end_type: int, flags2: int) -> None:
        """What the flags of this word say about the next ones ($verbf, $nounf, $pastf...)."""
        tr = self.tr
        if end_type & K.SUFX_F:
            tr.expect_verb = self.expect_verb_s = 2
        if flags2 & K.FLAG_PASTF:
            self.expect_past = 3
            tr.expect_verb = self.expect_noun = 0
        elif flags2 & K.FLAG_VERBF:
            tr.expect_verb = 2
            self.expect_verb_s = self.expect_noun = 0
        elif flags2 & K.FLAG_VERBSF:
            self.expect_verb_s = 2
            tr.expect_verb = self.expect_past = self.expect_noun = 0
        elif flags2 & K.FLAG_NOUNF:
            self.expect_noun = 2
            tr.expect_verb = self.expect_verb_s = self.expect_past = 0
        if not flags2 & K.FLAG_VERB_EXT:
            tr.expect_verb = max(0, tr.expect_verb - 1)
            self.expect_verb_s = max(0, self.expect_verb_s - 1)
            self.expect_noun = max(0, self.expect_noun - 1)
            self.expect_past = max(0, self.expect_past - 1)

    def _remove_ending(self, buf: _Buffer, pos: int, end_type: int) -> Tuple[int, List[str]]:
        """RemoveEnding, in the buffer: the suffix becomes spaces. Returns the flags of the ending
        and the characters that were there."""
        end = buf.end_of_word(pos)
        size = end_type & 0x3f
        stem, end_flags = remove_ending(self.tr, buf.word(pos), end_type)
        if size and buf.at(end - size) == "'":
            end_flags &= ~K.FLAG_SUFX   # 's is not counted as a suffix
        saved = buf.chars[pos:max(end, pos + len(stem))]
        buf.chars[pos:pos + len(saved)] = list(stem.ljust(len(saved)))
        return end_flags, saved

    # -- dictionary ---------------------------------------------------------------------------

    def _lookup(self, buf: _Buffer, pos: int, flags: List[int], end_flags: int, wflags: int
                ) -> Tuple[bool, str, Optional[str]]:
        """Port of LookupDictList (dictionary.c:2640). Updates `flags` when an entry matches.
        Returns (phonemes were found, phonemes, replacement text)."""
        # an abbreviation with dots, a.b.c, is one word in the dictionary
        dotted = ""
        p = pos
        while buf.at(p + 1) == " " and buf.at(p + 2) == "." and buf.at(p) not in " \0":
            dotted += buf.at(p) + "."
            p += 4
        if dotted:
            if p < len(buf.chars):
                tail = buf.word(p)
                ph = self._lookup_entry(dotted + tail, buf, p, flags, end_flags, wflags)
                if ph:
                    flags[0] |= K.FLAG_SKIPWORDS
                    self.skipwords = len(dotted)
                    return True, ph, None

        word = buf.word(pos)
        dot = next((i for i in range(1, len(word)) if word[i] == "." and is_digit(word[i - 1])), 0)
        if dot:
            word = word[:dot]
        after = pos + len(word) + 1
        ph = self._lookup_entry(word, buf, after, flags, end_flags, wflags)
        if ph and len(word) == 1 and not is_alpha(word):
            # a symbol repeated more than three times is not spoken again
            self.repeat_count = self.repeat_count + 1 if ph == self.repeated else 1
            self.repeated = ph
            if self.repeat_count > 3:
                ph = ""
                return False, ph, None
        else:
            self.repeat_count = 0
        if not ph and flags[1] & K.FLAG_ACCENT:
            ph = self.g2p._spell_accented_letter(word.lstrip("_")[:1], stress=False) or ""
        if not ph and len(word) >= 2:
            # the stem without the 'e' that remove_ending() added, or with a single consonant
            if (end_flags & K.FLAG_SUFX_E_ADDED and word[-1] == "e"
                    or not end_flags & K.FLAG_SUFX_E_ADDED and end_flags & K.SUFX_D
                    and word[-1] == word[-2]):
                ph = self._lookup_entry(word[:-1], buf, after, flags, end_flags, wflags)
        if ph and flags[0] & K.FLAG_TEXTMODE:
            return False, "", ph if end_flags & K.FLAG_ALLOW_TEXTMODE else None
        return bool(ph), ph, None

    def _lookup_entry(self, word: str, buf: _Buffer, after: int, flags: List[int], end_flags: int,
                      wflags: int) -> str:
        """LookupDict2: the phonemes of the entry that fits this word in this place."""
        suffix = bool(end_flags & K.FLAG_SUFX)
        ctx = LookupContext(
            first_upper=bool(wflags & K.FLAG_FIRST_UPPER), all_upper=bool(wflags & K.FLAG_ALL_UPPER),
            has_dot=bool(wflags & K.FLAG_HAS_DOT), first_word=bool(wflags & K.FLAG_FIRST_WORD),
            sentence=self.is_sentence, dict_condition=self.tr.dict_condition,
            expect_verb=self.tr.expect_verb, expect_verb_s=self.expect_verb_s,
            expect_noun=self.expect_noun, expect_past=self.expect_past, suffix_removed=suffix,
            prefix_removed=bool(end_flags & K.SUFX_P),
            suffix_is_s=bool(end_flags & K.FLAG_SUFX_S), suffix_v=bool(end_flags & K.SUFX_V),
            after_to=self.english and bool(self.prev_flags & K.FLAG_ALT7_TRANS),
            switched=self.switched, text="".join(buf.chars[after:after + 100]),
            to_end=_NOT_IN_CLAUSE if buf.clause_end is None else buf.clause_end - after)
        entry = self.dict.lookup_entry(word, ctx)
        if ctx.skipwords:
            self.skipwords = ctx.skipwords
        if entry is None:
            return ""
        ph, flags[0], flags[1] = entry[0] or "", entry[1] | K.FLAG_FOUND_ATTRIBUTES, entry[2]
        ph = ph.replace("_||", "_| ")   # in a dictionary this is the pause `_|`, not a word break
        if ph:
            flags[0] |= K.FLAG_FOUND
        return ph

    def _symbol(self, name: str, switched: bool = False) -> str:
        """The phonemes of a dictionary entry, without the context of a clause (_symbol_entry)."""
        return self._symbol_entry(name, switched)[1]

    def _symbol_entry(self, name: str, switched: bool = False) -> Tuple[int, str]:
        """Port of Lookup (dictionary.c:2845): (dictionary flags, phonemes) of an entry, without the
        context of a clause. The flags of an entry that gives a replacement text are those of the
        first word of that text, and they are 0 when that word is not in the dictionary.
        `switched` says that another language asks, which leaves $native entries out."""
        ctx = LookupContext(dict_condition=self.tr.dict_condition, first_word=False,
                            expect_verb=self.tr.expect_verb, expect_verb_s=self.expect_verb_s,
                            expect_noun=self.expect_noun, expect_past=self.expect_past,
                            sentence=self.is_sentence, switched=switched or self.switched)
        entry = self.dict.lookup_entry(name, ctx) if self.dict.has_exact(name) else None
        if entry is None or not entry[0]:
            return 0, ""
        if entry[1] & K.FLAG_TEXTMODE:
            text = _Buffer(list("\0  " + entry[0] + " \0"))
            saved = self.word_phonemes, self.skipwords
            flags = self._translate(text, 3, [Word(3)], 0, True)[0]
            ph = self.word_phonemes
            self.word_phonemes, self.skipwords = saved
            return flags, ph
        return entry[1] | K.FLAG_FOUND, entry[0]

    # -- letters ------------------------------------------------------------------------------

    def _unmatched(self, c: str, no_group: bool = False) -> str:
        """What the rules say for a character none of them knows (dictionary.c:2215 and
        LookupLetter with next_byte -1): a digit or the name of a symbol. `no_group` says that
        the rules have no group for the character, which makes a bracket a pause."""
        if is_digit(c):
            return self._symbol("_" + c)
        if no_group and is_bracket(c):
            self.pre_pause = max(self.pre_pause, 4)
        flags, name = self._symbol_entry(c)
        if flags or self.english or self._symbol_entry("_" + c)[0]:
            return name
        # English says the name only when its entry has flags: "not sign" for ¬, nothing for ≤, because
        # "less" is not in the English dictionary
        english = self.g2p._switch_g2p("en")
        if english is not None and english.clause_translator()._symbol_entry(c, switched=True)[0]:
            return SWITCH
        return name

    def _dotted_abbreviation(self, buf: _Buffer, pos: int) -> bool:
        """Port of CheckDottedAbbrev: join single letters separated by dots (`a . b . c`)."""
        letters: List[str] = []
        p = pos
        while buf.at(p + 1) == " " and is_alpha(buf.at(p)):
            if buf.at(p + 2) == ".":
                if buf.at(p + 3) == " ":
                    letters.append(buf.at(p))
                    p += 4
                    continue
                if buf.at(p + 3) == "'" and buf.at(p + 4) == "s":
                    letters.append(buf.at(p))
                    p += 3
                    break
            if letters:
                letters.append(buf.at(p))
                p += 1
            break
        if len(letters) > 1:
            size = max(p - pos, len(letters))
            buf.chars[pos:pos + size] = list("".join(letters).ljust(size))
            self.skipwords = (len(letters) - 1) * 2
        return bool(letters)

    def _spell_letters(self, word: str) -> str:
        """Port of SpeakIndividualLetters."""
        names = []
        for i, c in enumerate(word):
            name = self._letter(c, word[i + 1] if i + 1 < len(word) else " ", i > 0)
            if name.startswith(SWITCH):
                return name
            names.append(name)
        return self._spelling_stress(names)

    def _spelling_stress(self, names: List[str]) -> str:
        """Port of SetSpellingStress: only some of the letters keep their primary stress."""
        text = "".join(names)
        if len(names) < 2:
            return text
        marks = list(_PRIMARY_RE.finditer(text))
        out = []
        last = 0
        for count, mark in enumerate(marks, 1):
            if self.config.get("spelling_stress"):
                reduce = count > 1
            else:
                reduce = count != len(marks) and (count % 3 != 0 or count == len(marks) - 1)
            out.append(text[last:mark.start()] + (",," if reduce else "'"))
            last = mark.end()
        return "".join(out) + text[last:]

    def _letter(self, c: str, following: str, non_initial: bool) -> str:
        """Port of TranslateLetter: the name of a letter, in this or in another language."""
        c = c.lower()[:1]
        name = self._letter_name(c, following, non_initial)
        if not name and c in language_data.DERIVED_LETTERS:
            c = language_data.DERIVED_LETTERS[c]
            name = self._letter_name(c, following, non_initial)
        if c.isspace() or name.startswith(SWITCH):
            return name
        alphabet = language_data.alphabet_from_char(ord(c))
        script = self._alphabet_name(alphabet)
        if name:
            return script + name
        lang = "en"
        if alphabet is not None and alphabet[3] and not alphabet[4] & language_data.AL_NOT_LETTERS:
            lang = alphabet[3]
        other = self.g2p._switch_g2p(lang)
        if other is not None and (other._base_lang != self.g2p._base_lang or lang == "ko"):
            source = other.clause_translator()
            if 0xac00 <= ord(c) <= 0xd7af:
                return self._in_table(source, source._hangul_syllable(c))
            else:
                name = source._letter_name(c, following, non_initial)
            if name and not name.startswith(SWITCH):
                return script + self._in_table(source, name)
        return script + self._unknown_letter(c, alphabet[4] if alphabet is not None else 0)

    def _unknown_letter(self, c: str, script_flags: int) -> str:
        """A character without a name: "letter" and, for most scripts, its hexadecimal code."""
        voice = self.voice
        ph = ""
        if not script_flags & language_data.AL_NO_SYMBOL:
            ph = (voice._symbol("_?A") if c.isalpha() else "") or voice._symbol("_??") or "l'et@"
        if script_flags & language_data.AL_NOT_CODE:
            return ph
        if script_flags & language_data.AL_NO_SYMBOL and 0x2800 <= ord(c) <= 0x28ff:
            code = "".join(str(i + 1) for i in range(8) if ord(c) >> i & 1)     # braille dots
        else:
            code = "%x" % ord(c)
        for digit in code:
            name = voice._letter_name(digit, " ", True)
            if digit >= "a" and (not name or name.startswith(SWITCH)):
                name = language_data.HEX_LETTERS[digit]
            ph += "_|" + name
        return ph + "_:"

    def _hangul_syllable(self, c: str) -> str:
        """A Korean syllable, broken into two or three jamo for the rules."""
        code = ord(c) - 0xac00
        initial = code // 28 // 21
        jamo = "" if initial == 11 else chr(0x1100 + initial)
        jamo += chr(0x1161 + code // 28 % 21) + chr(0x11a7 + code % 28)
        ph = translate_rules(self.tr, jamo, self.mnem, pre_substituted=True)[0]
        return set_word_stress(self.tr, ph, self.mnem)

    def _in_table(self, source: "ClauseTranslator", phonemes: str) -> str:
        """Phonemes of another language, between a switch to its table and the switch back."""
        return "_:%s%s%s%s%s%s%s" % (_TABLE_OPEN, source.table.name, _TABLE_CLOSE, phonemes,
                                     _TABLE_OPEN, self.table.name, _TABLE_CLOSE)

    def _alphabet_name(self, alphabet: Optional[Tuple[int, int, str, Optional[str], int]]) -> str:
        """The name of a foreign script ("Cyrillic"), said before each of its letters: in the
        language of the voice when its dictionary has one, else in English."""
        voice = self.voice
        if (alphabet is None or alphabet[4] & language_data.AL_DONT_NAME
                or alphabet[0] <= voice.tr.letter_bits_offset <= alphabet[1]
                or voice.config.get("our_alphabet") == alphabet[2]):
            return ""
        source, name = voice, voice._symbol(alphabet[2])
        if not name:
            english = self.g2p._switch_g2p("en")
            if english is None:
                return ""
            source = english.clause_translator()
            name = source._symbol(alphabet[2])
        if not name or source is self:
            return name
        return self._in_table(source, name)

    def _letter_name(self, c: str, following: str, non_initial: bool) -> str:
        """Port of LookupLetter (numbers.c:480) for a letter that is spelled."""
        ph = self._symbol("_" + c) or self._symbol(c)
        if not ph:
            tr = self.tr
            tr._spelling = following != " "
            saved, tr.unmatched = getattr(tr, "unmatched", None), None
            try:
                ph = translate_rules(tr, c, self.mnem, pre_substituted=True)[0]
            finally:
                tr._spelling = False
                tr.unmatched = saved
        if not ph:
            ph = self.g2p._spell_accented_letter(c, stress=False) or ""
        if not ph or ph.startswith(SWITCH):
            return ph
        return set_word_stress(self.tr, ph, self.mnem, control=int(non_initial))

    # -- numbers ------------------------------------------------------------------------------

    def _number(self, buf: _Buffer, pos: int, words: List[Word], ix: int, flags: List[int]
                ) -> Optional[str]:
        """Port of TranslateNumber for the digits at `pos` and the groups of thousands after them.
        None when the digits have to be spoken one by one."""
        end = pos
        while is_digit(buf.at(end)):
            end += 1
        digits = "".join(buf.chars[pos:end])
        thousands, decimal = self.options.thousands_sep, self.options.decimal_sep
        if len(digits) > self.max_digits or len(digits) > 4 and digits[0] == "0" or not self.numbers:
            return None
        if digits[0] == "0" and len(digits) > 3 and buf.at(end) != decimal:
            return None

        groups = 0
        while True:
            step = 0
            if buf.at(end) == thousands and buf.at(end + 1) == " ":
                step = 2
            elif self.numbers & K.NUM_ALLOW_SPACE and buf.at(end) == " ":
                step = 1
            nxt = words[ix + groups + 1] if ix + groups + 1 < len(words) else None
            if not step or nxt is None or nxt.flags & K.FLAG_MULTIPLE_SPACES:
                break
            group = buf.chars[end + step:end + step + 3]
            if (len(group) < 3 or len(digits) > _MAX_GROUPED_DIGITS
                    or not all(is_digit(c) for c in group)
                    or is_digit(buf.at(end + step + 3))):
                break
            digits += "".join(group)
            end += step + 3
            groups += 1

        ordinal = "" if digits[0] == "0" else self._dot_ordinal(buf, pos, end, words, ix + groups)
        kwargs = dict(flags2=self.config.get("numbers2", 0),
                      break_numbers=self.config.get("break_numbers", K.BREAK_THOUSANDS))
        fraction = ""
        if buf.at(end) == decimal and is_digit(buf.at(end + 1)):
            ctx = LookupContext(dict_condition=self.tr.dict_condition)
            while buf.at(end) == decimal and is_digit(buf.at(end + 1)):
                start = end = end + 1
                while is_digit(buf.at(end)):
                    end += 1
                fraction += ("||" + self._symbol("_dpt") + _translate_fraction(
                    self.dict, "".join(buf.chars[start:end]), ctx, self.numbers))
            fraction = fraction.replace("_||", "||_")
        elif buf.at(end) == "." and not is_digit(buf.at(end + 1)):
            after = words[ix + groups + 1] if ix + groups + 1 < len(words) else _NO_WORD
            point = is_digit(buf.at(end + 2)) or after.flags & K.FLAG_NOSPACE
            buf.chars[end] = " "
            if point:       # a dot between numbers which is not the decimal point: fr 3.14
                fraction = "||" + self._symbol("_.")

        ph = None
        skip = groups
        year = not groups and len(digits) == 4
        endings = "", ""
        hyphen = bool(words[ix].flags & K.FLAG_HYPHEN_AFTER)    # hu 21-én
        suffix = buf.word(end + 1 + hyphen)
        if (not fraction and buf.at(end) == " " and suffix
                and (not ordinal or self.options.translator == "hu")):
            suffix = "-" * hyphen + suffix
            if suffix == self.config.get("ordinal_indicator"):
                ordinal = "o"
            elif not is_digit(suffix[0]) and self._symbol("_#" + suffix):
                ordinal = "o"
                endings = self._symbol("_#" + suffix), self._symbol("_x#" + suffix)
                skip += 1
        if ordinal:
            ph = translate_ordinal(self.dict, digits, "", flags=self.numbers, year=year,
                                   flags2=self.config.get("numbers2", 0), endings=endings,
                                   ord_type=ordinal)
        if not ph:
            # numbers.c:1585: the hour of a time such as 02:30 is read without its leading zero
            is_time = (len(digits) == 2 and buf.at(pos + 3) == ":" and is_digit(buf.at(pos + 5))
                       and buf.at(pos + 7).isspace())
            ph = translate_number(self.dict, digits, flags=self.numbers, decimal_sep=decimal,
                                  leading_zeros=not is_time, year=year, grouped=groups > 0,
                                  **kwargs)
        if not ph:
            return None
        flags[:] = [K.FLAG_FOUND, 0]
        if skip:
            flags[0] |= K.FLAG_SKIPWORDS
            self.skipwords = skip
        return ph + fraction

    def _dot_ordinal(self, buf: _Buffer, pos: int, end: int, words: List[Word], ix: int) -> str:
        """Port of CheckDotOrdinal: a dot after the number at `pos` makes it an ordinal, unless
        the next word starts with a capital. Returns the kind of ordinal: "o", "q" or ""."""
        after = words[ix + 1] if ix + 1 < len(words) else _NO_WORD
        dot = buf.at(end) == "."
        if (not self.numbers & K.NUM_ORDINAL_DOT
                or not dot and not words[ix].flags & K.FLAG_HAS_DOT
                or after.flags & (K.FLAG_NOSPACE | K.FLAG_FIRST_UPPER)):
            return ""
        following = buf.at(end + 2) if dot else buf.at(end)
        if "\0" in (buf.at(end), buf.at(end + 1)) or following != "\0" and not is_alpha(following):
            return ""
        if dot:
            buf.chars[end] = " "
        if self.options.translator != "hu":
            return "o"
        # hu: not before the name of a month ($alt)
        saved = self.skipwords, self.word_phonemes, self.tr.expect_verb
        flags = 0
        if is_alpha(following):
            word = _Buffer(["\0", " "] + list(buf.word(end + 2)) + [" ", "\0"])
            flags = self._translate_word(word, 2, [Word(2)], 0)[0]
            self.skipwords, self.word_phonemes, self.tr.expect_verb = saved
        months = K.FLAG_ALT_TRANS | K.FLAG_ALT3_TRANS
        if (flags & K.FLAG_ALT_TRANS
                or self.prev_flags & K.FLAG_ALT_TRANS and following == "\0"):
            return ""
        if flags & K.FLAG_ALT3_TRANS:
            if self.prev_flags & months:
                return "q"
            if buf.at(pos - 2) == "-":
                return ""
        return "o"

    def _roman(self, buf: _Buffer, pos: int, wflags: int) -> Optional[str]:
        """Port of TranslateRoman (numbers.c:756)."""
        numbers = self.numbers
        word = buf.word(pos)
        if (numbers & K.NUM_ROMAN_CAPITALS and not wflags & K.FLAG_ALL_UPPER
                or is_digit(buf.at(pos - 2))):
            return None
        if len(word) == 1 and not (
                numbers & (K.NUM_ROMAN_CAPITALS | K.NUM_ROMAN_ORDINAL | K.NUM_ORDINAL_DOT)
                and wflags & K.FLAG_HAS_DOT):
            return None
        value = parse_roman(word)
        end = pos + len(word)
        if value is None or is_digit(buf.at(end + 1)) or buf.at(end + 1) == ".":
            return None
        if not self.config.get("min_roman", 2) <= value <= self.config.get("max_roman", 49):
            return None
        ordinal = bool(numbers & K.NUM_ROMAN_ORDINAL)
        if ordinal and self.tr.translator_name == K.L("h", "u"):
            return None
        suffix = self.config.get("roman_suffix", "")
        ph = roman_number_phonemes(
            self.dict, value, LookupContext(dict_condition=self.tr.dict_condition), numbers,
            self.config.get("numbers2", 0), ordinal,
            self._symbol("_#" + suffix) if suffix else "",
            self._symbol("_x#" + suffix) if suffix else "",
            break_numbers=self.config.get("break_numbers", K.BREAK_THOUSANDS))
        if not ph:
            return None
        roman = self._symbol("_roman")
        if numbers & K.NUM_ROMAN_AFTER:
            return ph + ("||" + roman if roman else "")
        # the number begins with a word break; the pause that ends "_roman" stays after it
        return roman.rstrip("_") + ("||" if roman else "") + ("_" if roman.endswith("_") else "") + ph
