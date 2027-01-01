"""Splitting text into clauses and clauses into words, the way espeak does.

:func:`read_clauses` ports ReadClause (readclause.c): it finds where a clause ends and what kind
of clause it is. :func:`split_words` ports the first half of TranslateClause (translate.c): it
writes the clause to one buffer of space-separated words and records the flags of each word. The
buffer stays whole, because the rules and the multi-word dictionary entries read the words around
the one they translate.

Reference: espeak-ng 1.52.0.
"""
from dataclasses import dataclass, field
from typing import Dict, Iterator, List, Optional, Tuple

from espyak import constants as K

# clause types (translate.h)
PERIOD = "."
COMMA = ","
QUESTION = "?"
EXCLAMATION = "!"
COLON = ":"
SEMICOLON = ";"
PARAGRAPH = "\n"
EOF = ""

_SENTENCE_TYPES = (PERIOD, QUESTION, EXCLAMATION, PARAGRAPH, EOF)

# clause_type_from_codepoint: character -> (clause type, "a space after it is optional")
_TERMINATORS: Dict[str, Tuple[str, bool]] = {}
for _chars, _type, _optional in (
        (".\u06d4\uff61", PERIOD, False), ("\u0589\u3002\uff0e\u0964", PERIOD, True),
        ("?\u061f\u037e\u2047\u2753\u2754", QUESTION, False), ("\uff1f", QUESTION, True),
        ("!\u203c\u2755\u2757\u2762\u2763", EXCLAMATION, False), ("\uff01", EXCLAMATION, True),
        (",\u060c", COMMA, False), ("\u3001\uff0c", COMMA, True),
        (":", COLON, False), ("\uff1a", COLON, True),
        (";\u061b\u0387\u2013\u2014\u2e3a\u2e3b", SEMICOLON, False),
        ("\uff1b\u2026\u22ee\u22ef\u22f0\u22f1\u00bf\u00a1", SEMICOLON, True)):
    for _c in _chars:
        _TERMINATORS[_c] = (_type, _optional)

_BRACKETS = frozenset("()[]{}<>\"'`«»《》")
_APOSTROPHES = frozenset("\u0092\u00b4\u2019\u2032")
_NO_BREAK_SPACES = frozenset("\u00a0\u2007\u202f")
_DEFAULT_IGNORE = {0xAD: None, 0x200C: None}


def is_space(c: str) -> bool:
    """IsSpace: white space, except the no-break spaces."""
    return (c.isspace() and c not in _NO_BREAK_SPACES and c not in "\x1c\x1d\x1e\x1f"
            or 0x2500 <= ord(c) < 0x25a0)


def is_bracket(c: str) -> bool:
    """IsBracket: brackets and quotation marks."""
    return "\u2014" <= c <= "\u201f" or c in _BRACKETS


def is_alpha(c: str) -> bool:
    """IsAlpha: a letter, or a mark that is part of a word (accents, vowel signs)."""
    if c.isalpha():
        return True
    o = ord(c)
    if o < 0x300:
        return False
    if 0x901 <= o <= 0xdf7:
        return (o & 0x7f) < 0x64 or o in (0xa70, 0xa71) or 0xd7a <= o <= 0xd7f
    return (o <= 0x36f or 0x5b0 <= o <= 0x5c2 or o == 0x605 or o == 0x670 or 0x64b <= o <= 0x65e
            or 0xf40 <= o <= 0xfbc or 0x1100 <= o <= 0x11ff or 0x2800 <= o <= 0x28ff
            or 0x3040 < o <= 0xa700)


def is_digit(c: str) -> bool:
    """IsDigit09."""
    return "0" <= c <= "9"


@dataclass
class ClauseText:
    """One clause of the source text."""

    text: str
    kind: str                       # one of the clause types above
    dot_after_last_word: bool = False
    upper_count: int = 0            # letters by case, to recognise an abbreviation in capitals
    lower_count: int = 0

    @property
    def is_sentence(self) -> bool:
        """CLAUSE_TYPE_SENTENCE: the clause ends a sentence."""
        return self.kind in _SENTENCE_TYPES


@dataclass
class Word:
    """WORD_TAB: one word of the clause buffer."""

    start: int
    flags: int = 0
    pre_pause: int = 0


@dataclass
class TextOptions:
    """The language options the reader and the tokeniser use (langopts)."""

    translator: str = ""                # two-letter code: "en", "nl"
    punct_within_word: str = "'"
    thousands_sep: str = ","
    decimal_sep: str = "."
    lowercase_sentence: bool = False    # a sentence may start with a lower case letter
    ordinal_dot: bool = False           # NUM_ORDINAL_DOT
    tone_numbers: bool = False
    caps_in_word: bool = False          # LOPT_CAPS_IN_WORD
    apostrophe: int = 0                 # LOPT_APOSTROPHE: 1 = at word start, 2 = at word end
    char_plus_apostrophe: str = ""
    letter_bits_offset: int = 0
    chars_ignore: Dict[int, Optional[str]] = field(default_factory=lambda: dict(_DEFAULT_IGNORE))
    replacements: Dict[str, str] = field(default_factory=dict)  # `.replace` of the rules file


def read_clauses(text: str, options: TextOptions, phoneme_input: bool = True) -> Iterator[ClauseText]:
    """Port of ReadClause: yield the clauses of `text`."""
    # three or more dots are one ellipsis
    n = len(text)
    i = 0
    out: List[str] = []
    upper = lower = 0
    any_alnum = False
    phoneme_mode = 0
    prev = " "

    def finish(kind: str, dot: bool = False) -> ClauseText:
        """Close the clause that was read and start the next one."""
        nonlocal out, upper, lower, any_alnum, prev
        clause = ClauseText("".join(out) + " ", kind, dot, upper, lower)
        out, upper, lower, any_alnum, prev = [], 0, 0, False, " "
        return clause

    while i < n:
        before = prev
        c = text[i]
        prev = c
        i += 1
        if ord(c) in options.chars_ignore:
            c = options.chars_ignore[ord(c)] or ""
            if not c:
                continue
        following = text[i] if i < n else " "
        if c.isalnum():
            any_alnum = True
        if c.isupper():
            upper += 1
        elif c.isalpha():
            lower += 1
        if phoneme_input:
            if phoneme_mode > 0:
                phoneme_mode -= 1
            elif c == "[" and following == "[":
                phoneme_mode = -1
            elif c == "]" and following == "]":
                phoneme_mode = 2

        if c == "\n":
            k = i
            while k < n and is_space(text[k]):
                k += 1
            newlines = text.count("\n", i, k)
            i = k
            if newlines:
                yield finish(PARAGRAPH)
                continue
            following = text[i] if i < n else " "

        if phoneme_mode == 0:
            if c == "." and following == ".":
                k = i
                while k < n and text[k] == ".":
                    k += 1
                if k - i >= 2:
                    c = "…"
                    i = k
                    following = text[i] if i < n else " "
            kind, optional = _TERMINATORS.get(c, (None, False))
            if kind is not None:
                if kind in (QUESTION, EXCLAMATION):
                    while _TERMINATORS.get(following, ("",))[0] in (QUESTION, EXCLAMATION):
                        i += 1
                        following = text[i] if i < n else " "
                if i >= n or is_space(following) or optional or is_bracket(following) or following == "?":
                    k = i
                    while k < n and is_space(text[k]):
                        k += 1
                    after = text[k] if k < n else "\0"
                    newlines = text.count("\n", i, k)
                    ends = True
                    if newlines == 0:
                        if c == "." and after == "'" and text[k + 1:k + 2] == "s":
                            ends = False    # an acronym and its genitive: u.s.a.'s
                        if c == "." and options.ordinal_dot and is_digit(before) \
                                and (after.islower() or after == "-"):
                            ends = False
                        if c == "." and after.islower() and not options.lowercase_sentence:
                            ends = False    # probably the dot of an abbreviation
                        if not any_alnum:
                            ends = False
                            if c == ".":
                                c = " "
                    if ends:
                        dot = c == "." and newlines < 2
                        if is_digit(before) and not is_alpha(after):
                            dot = False
                        i = k
                        yield finish(PARAGRAPH if newlines > 1 and kind not in (QUESTION, EXCLAMATION)
                                     else kind, dot)
                        continue
                    if i < k:
                        i = k - 1       # keep one of the spaces
                        if text[i] == "\n":
                            text = text[:i] + " " + text[i + 1:]
        out.append(c)
    if out:
        yield finish(EOF)


def _replace_char(replacements: Dict[str, str], c: str, text: str, i: int) -> Tuple[str, int]:
    """Port of SubstituteChar: the `.replace` rules. Returns the new text for `c` (its case kept)
    and how many of the characters at text[i:] the rule used."""
    low = c.lower()
    for old, new in replacements.items():
        if old[:1] != low or old[1:] != text[i:i + len(old) - 1].lower():
            continue
        if low != c:
            nxt = text[i:i + 1]
            new = new[:1].upper() + (new[1:].upper() if nxt.isupper() else new[1:])
        return new, len(old) - 1
    return c, 0


def split_words(clause: ClauseText, options: TextOptions,
                phoneme_input: bool = True) -> Tuple[List[str], List[Word], int]:
    """Port of the tokeniser in TranslateClause (translate.c:1020-1490).

    Returns the word buffer (a list of characters, words separated by a space), the words, and
    the buffer position where the clause ends."""
    source = clause.text
    end = len(source)
    buf: List[str] = ["\0", " ", " "]
    words = [Word(3)]
    pww = options.punct_within_word
    index = 0
    prev_in = " "
    prev_in_save = ""
    prev_out = " "
    inserted = ""
    word_flags = next_word_flags = 0
    all_upper = K.FLAG_ALL_UPPER
    alpha_count = letter_count = 0
    pre_pause = pause_add = 0
    space_inserted = False
    single_quoted = phoneme_mode = decimal_sep_seen = syllable_marked = False
    finished = False

    while not finished:
        prev_out2 = prev_out
        prev_out = buf[-1]
        if options.tone_numbers and is_digit(prev_out) and is_alpha(prev_out2):
            prev_out = "a"
        if prev_in_save:
            prev_in, prev_in_save = prev_in_save, ""
        elif index > 0:
            prev_in = source[index - 1]
        prev_index = index

        if inserted:
            c, inserted = inserted, ""
            raw = c
        elif index >= end:
            finished = True
            c = raw = " "
        else:
            c = raw = source[index]
            index += 1
        next_in = source[index] if index < end else " "

        if phoneme_mode:
            all_upper = K.FLAG_PHONEMES
            if c == "]" and next_in == "]":
                phoneme_mode = False
                index += 1
                c = " "
        else:
            if c in _APOSTROPHES:
                c = "'"
            if c in "\u2018?" and is_alpha(prev_out) and is_alpha(next_in):
                c = "'"
            if options.replacements and not finished:
                new, used = _replace_char(options.replacements, c, source, index)
                if new != c or used:
                    index += used
                    word_flags |= K.FLAG_CHAR_REPLACED
                    if not new:
                        continue
                    c, inserted = new[0], new[1:]
                    if inserted:
                        next_in = inserted[0]

            if not is_alpha(c) and not is_space(c) and c not in pww and is_alpha(prev_out):
                if not (options.tone_numbers and is_digit(c) and not is_digit(next_in)):
                    c = " "
                    space_inserted = True
            if is_digit(prev_out):
                if not is_digit(c) and c not in "., ":
                    c = " "
                    space_inserted = True
            elif prev_in == ",":
                if c == ",":
                    c = " "
            else:
                decimal_sep_seen = False

            if c == "[" and next_in == "[" and phoneme_input:
                phoneme_mode = True
                index += 1
                continue

            if is_alpha(c):
                alpha_count += 1
                if not is_alpha(prev_out):
                    if prev_out not in pww:
                        letter_count = 0
                    if prev_out != " " and prev_out not in pww:
                        c = " "
                        space_inserted = True
                        if not is_bracket(prev_out):
                            next_word_flags |= K.FLAG_NOSPACE
                    else:
                        if c.isupper():
                            word_flags |= K.FLAG_FIRST_UPPER
                        if prev_out == " " and is_digit(buf[-2]) and not is_digit(prev_in):
                            buf.append(" ")     # "2 a" is not "2a"
                            words[-1].start += 1
                if c != " ":
                    letter_count += 1
                    offset = options.letter_bits_offset
                    if offset and is_alpha(prev_out) and (
                            ord(c) < 0x250 and ord(prev_out) >= offset
                            or ord(c) >= offset and letter_count > 1 and ord(prev_out) < 0x250):
                        # native and Latin letters are not mixed in a word
                        c = " "
                        space_inserted = True
                        word_flags |= K.FLAG_HYPHEN_AFTER
                        next_word_flags |= K.FLAG_HYPHEN
                if c.isupper():
                    c = c.lower()[:1]
                    if options.caps_in_word:
                        if not syllable_marked:
                            inserted = c + inserted
                            c = "\u02c8"
                            syllable_marked = True
                    elif prev_in.islower():
                        if prev_out != " ":
                            c = " "             # CamelCase starts a new word
                            space_inserted = True
                            prev_in_save = c
                    elif prev_in.isupper() and next_in.islower():
                        after = source[index + 1] if index + 1 < end else " "
                        if options.translator == "nl" and letter_count == 2 and c == "j" \
                                and prev_in == "I":
                            pass                # Dutch IJ
                        elif prev_out != " " and is_alpha(after):
                            c = " "             # new word at the last capital: XMLFile
                            space_inserted = True
                            prev_in_save = c
                            next_word_flags |= K.FLAG_NOSPACE
                elif all_upper and letter_count > 2 and options.translator == "en" \
                        and c == "s" and next_in == " ":
                    c = " "                     # the plural of an abbreviation: CDs, CD's
                    all_upper |= K.FLAG_HAS_PLURAL
                    if buf[-1] == "'":
                        buf[-1] = " "
                else:
                    all_upper = 0
            elif c == "-":
                if not is_space(prev_in) and is_alpha(next_in):
                    if prev_out != " ":
                        c = " "                 # the word before is not ended yet
                        space_inserted = True
                    else:
                        word_flags |= K.FLAG_HYPHEN
                        if len(words) > 1:
                            words[-2].flags |= K.FLAG_HYPHEN_AFTER
                        c = " "
                elif prev_in == " " and next_in == " ":
                    c = " "
                    pause_add = 4
                elif next_in == "-":
                    index += 1
                    c = " "
                    pause_add = 4
                elif prev_out == " " and is_alpha(prev_out2) and not is_alpha(prev_in):
                    buf.append(" ")             # "a -2" is not "a-2"
                    words[-1].start += 1
            elif c == ".":
                if prev_out == ".":
                    c = " "
                    space_inserted = True
                elif len(words) > 1 and not words[-2].flags & K.FLAG_NOSPACE and is_alpha(prev_in):
                    words[-2].flags |= K.FLAG_HAS_DOT
                    if is_space(next_in) or next_in == "-":
                        c = " "                 # the dot of an abbreviation is not spoken
            elif c == "'":
                if (prev_in == "." and next_in == "s" or prev_in.isalnum()) and is_alpha(next_in):
                    single_quoted = False
                elif options.apostrophe & 1 and is_alpha(next_in):
                    single_quoted = False
                elif options.apostrophe & 2 and is_alpha(prev_in):
                    single_quoted = False
                elif prev_in in options.char_plus_apostrophe and prev_out2 == " ":
                    single_quoted = False
                    if next_in == " ":
                        index += 1
                elif prev_out == "s" and not single_quoted:
                    c = " "                     # the apostrophe after a plural s
                else:
                    single_quoted = is_space(prev_out)
                    pause_add = 4
                    c = " "
            elif c == "_":
                c = " "
            elif is_digit(c):
                if options.tone_numbers and is_alpha(prev_out) and not is_digit(next_in):
                    pass
                elif prev_out != " " and not is_digit(prev_out):
                    if prev_out != options.decimal_sep or decimal_sep_seen and options.decimal_sep == ",":
                        c = " "
                        space_inserted = True
                    else:
                        decimal_sep_seen = True
                elif prev_out == " " and is_alpha(prev_out2) and not is_alpha(prev_in):
                    buf.append(" ")             # "a 2" is not "a2"
                    words[-1].start += 1

        if is_space(c):
            if prev_out == " ":
                word_flags |= K.FLAG_MULTIPLE_SPACES
                continue
            if raw in "\t\n":
                next_word_flags |= K.FLAG_MULTIPLE_SPACES
            buf.append(" ")
            word = words[-1]
            if len(buf) > word.start:
                if alpha_count == 0:
                    all_upper &= ~K.FLAG_ALL_UPPER
                word.pre_pause = pre_pause
                word.flags |= all_upper | word_flags
                if pre_pause > 0:
                    # keep the rules from seeing the previous word across the pause
                    buf.insert(word.start, " ")
                    word.start += 1
                words.append(Word(len(buf)))
                word_flags, next_word_flags = next_word_flags, 0
                pre_pause = 0
                all_upper = K.FLAG_ALL_UPPER
                alpha_count = 0
                syllable_marked = False
            if space_inserted:
                index = prev_index              # read the character again, in the next word
                inserted = ""
                space_inserted = False
        else:
            buf.append(c)
        pre_pause = max(pre_pause, pause_add)
        pause_add = 0

    words.pop()
    clause_end = len(buf) - 1
    buf.append("\0")
    if words:
        words[0].pre_pause = 0
        ix = len(words) - 1
        # C looks at one byte here, so a quotation mark like » is not a bracket
        while ix > 0 and buf[words[ix].start] < "\x80" and is_bracket(buf[words[ix].start]):
            ix -= 1
        words[ix].flags |= K.FLAG_LAST_WORD
        if clause.dot_after_last_word and not words[-1].flags & K.FLAG_NOSPACE:
            words[-1].flags |= K.FLAG_HAS_DOT
        words[0].flags |= K.FLAG_FIRST_WORD
    return buf, words, clause_end

