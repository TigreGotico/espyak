"""Clause-level phoneme list: the port of espeak's MakePhonemeList and its output pass.

espeak collects the phonemes of a whole clause in one list before it runs the phoneme programs,
so a program can see the first phoneme of the NEXT word (``nextPh``) and the end of the previous
one (``prevPh``). French liaison lives there: the dictionary and the rules end ``les`` with the
linking phoneme ``z2``, whose program is ``IF nextPh(isNotVowel) THEN ChangePhoneme(NULL)``.
Rendering one word at a time always shows ``z2`` a pause and drops it.

The interpreter here follows synthdata.c (InterpretPhoneme, InterpretCondition, StressCondition)
on that list. It is separate from :mod:`espyak.phoneme_program`, which works on a single word.

Reference: espeak-ng 1.52.0 phonemelist.c, synthdata.c, intonation.c (CalcPitches) and
dictionary.c (GetTranslatedPhonemeString).
"""
from copy import copy
from typing import Dict, List, Optional, Tuple

from espyak.phoneme_program import _If, _paren_arg, parse_program
from espyak.phoneme_tab import (
    phVOWEL, phPAUSE, phSTRESS, phLIQUID, phNASAL, phSTOP, phVSTOP, phFRICATIVE, phVFRICATIVE,
    Phoneme, PhonemeSource, PhonemeTable, _decode_ipa,
)
from espyak.render import mnemonic_text

# synthflags (synthesize.h)
SFLAG_SYLLABLE = 0x04
SFLAG_LENGTHEN = 0x08
SFLAG_DICTIONARY = 0x10
SFLAG_SWITCHED_LANG = 0x20
SFLAG_PROMOTE_STRESS = 0x80

STRESS_IS_PRIMARY = 4
STRESS_IS_PRIORITY = 5
PRIMARY_LAST = 7   # intonation.c: the tonic syllable of the clause

CLAUSE_TONE_NONE = 4  # an abbreviation's dot: CalcPitches gives the clause no tonic syllable

SWITCH_MNEM = "_^_"
_DOUBLED_TYPES = (phFRICATIVE, phVFRICATIVE, phNASAL, phLIQUID)

_NULL = Phoneme("NULL")
_SWITCH = Phoneme(SWITCH_MNEM)
_SWITCH.type = phPAUSE


class ListPhoneme:
    """One PHONEME_LIST entry (synthesize.h)."""

    __slots__ = ("ph", "table", "type", "sourceix", "stresslevel", "wordstress", "synthflags",
                 "tone_ph")

    def __init__(self, ph: Phoneme, table: Optional[PhonemeTable], stresslevel: int = 0,
                 synthflags: int = 0, sourceix: bool = False) -> None:
        self.ph = ph
        self.table = table          # the phoneme table `ph` belongs to (target table of a switch)
        self.type = ph.type         # type before the programs ran (plist->type)
        self.sourceix = sourceix    # true on the first phoneme of a word
        self.stresslevel = stresslevel
        self.wordstress = 0
        self.synthflags = synthflags
        self.tone_ph = None         # tone phoneme of a syllable, for tone languages

    @classmethod
    def switch(cls, table: PhonemeTable) -> "ListPhoneme":
        """A phonSWITCH entry: the phonemes after it belong to `table`."""
        return cls(_SWITCH, table)

    @property
    def is_switch(self) -> bool:
        """True for a phonSWITCH entry."""
        return self.ph is _SWITCH

    def __repr__(self) -> str:
        return "%s%s%d" % ("|" if self.sourceix else "", self.ph.mnemonic, self.stresslevel)


class _PhonemeData:
    """The part of PHONEME_DATA the text output depends on."""

    __slots__ = ("change", "insert", "append", "change_next", "ipa")

    def __init__(self) -> None:
        self.change: Optional[str] = None
        self.insert: Optional[str] = None
        self.append: Optional[str] = None
        self.change_next: Optional[str] = None
        self.ipa: Optional[str] = None


def _parse_condition(text: str) -> List[Tuple[bool, str, str, str]]:
    """``IF`` condition text -> [(negated, function, argument, operator to the next term)]."""
    tokens = text.replace("(", " ( ").replace(")", " ) ").split()
    terms: List[Tuple[bool, str, str, str]] = []
    negated = False
    j = 0
    while j < len(tokens):
        tok = tokens[j]
        if tok == "NOT":
            negated = not negated
            j += 1
        elif tok in ("AND", "OR"):
            if terms:
                terms[-1] = terms[-1][:3] + (tok,)
            j += 1
        elif j + 3 < len(tokens) and tokens[j + 1] == "(":
            terms.append((negated, tok, tokens[j + 2], ""))
            negated = False
            j += 4
        else:
            terms.append((negated, tok, "", ""))
            negated = False
            j += 1
    return terms


def _compile(block: list) -> list:
    """Turn a parse_program() tree into tuples the interpreter can run without re-parsing."""
    out = []
    for stmt in block:
        if isinstance(stmt, _If):
            out.append(("IF", [(_parse_condition(c), _compile(b)) for c, b in stmt.branches],
                        _compile(stmt.else_block)))
            continue
        head = stmt.split()[0].split("(")[0]
        if head == "CALL":
            out.append((head, stmt.split()[1]))
        elif head == "ipa":
            out.append((head, _decode_ipa(stmt[len("ipa"):].strip())))
        else:
            out.append((head, _paren_arg(stmt)))
    return out


def _parse(lines: List[str]) -> list:
    """Parse the lines of a phoneme program."""
    return _compile(parse_program([
        "ELIF" + line[6:] if line.startswith("ELSEIF") else line for line in lines]))


_TYPE_CONDITIONS = {
    "isPause": phPAUSE, "isVowel": phVOWEL, "isNasal": phNASAL, "isLiquid": phLIQUID,
    "isUStop": phSTOP, "isVStop": phVSTOP, "isVFricative": phVFRICATIVE, "isUFricative": phFRICATIVE,
}
_FLAG_CONDITIONS = {
    "isRhotic": "rhotic", "isPalatal": "palatal", "isLong": "long",
    "isFlag1": "flag1", "isFlag2": "flag2", "isFlag3": "flag3", "isFlag4": "flag4",
}
_STRESS_CONDITIONS = {
    # name -> (compare "below"?, level): synthdata.c condition_level[]
    "isDiminished": (True, 1), "isUnstressed": (True, 2), "isNotStressed": (True, 4),
    "isStressed": (False, 3), "isMaxStress": (None, 0),
}
_CHANGE_IF = {"ChangeIfDiminished": "isDiminished", "ChangeIfUnstressed": "isUnstressed",
              "ChangeIfNotStressed": "isNotStressed", "ChangeIfStressed": "isStressed"}


class ClausePhonemes:
    """Turns the phonemes of one clause into the list espeak speaks, and into text."""

    def __init__(self, source: PhonemeSource, table: PhonemeTable, config: dict,
                 replaces: Optional[list] = None) -> None:
        self.source = source
        self.table = table
        self.replaces = replaces or []
        self.stress_flags = config.get("stress_flags", 0)
        self.no_dim = bool(self.stress_flags & 0x02)
        self.regression = config.get("regression", 0)
        self.vowel_pause = config.get("vowel_pause", 0)
        self.word_gap = config.get("word_gap", 0) & 0x7
        # LOPT_REDUCE: 1 = reduce dictionary vowels too, 2 = a word's strongest syllable is stressed
        self.reduce_dict = bool(config.get("reduce_dict_vowels"))
        self.reduce_max = bool(config.get("reduce_max_stress"))
        self._programs: Dict[int, list] = {}
        self._procedures: Dict[str, list] = {}
        # state of the current interpretation
        self._list: List[ListPhoneme] = []
        self._prev_vowel: Optional[ListPhoneme] = None
        self._change_pass = True

    # -- MakePhonemeList ----------------------------------------------------------------------

    def make_list(self, plist: List[ListPhoneme]) -> List[ListPhoneme]:
        """Port of MakePhonemeList (phonemelist.c:109).

        `plist` is the clause's first-stage list; it starts with a pause and ends with two. The
        result has the same leading pause and two closing ones."""
        self._promote_stress(plist)
        plist = self._drop_switches(plist)
        if self.regression:
            self._regressive_voicing(plist)
        plist = self._substitute(plist)
        self._set_word_stress(plist)

        out: List[ListPhoneme] = []
        self._list = plist
        self._change_pass = True
        self._prev_vowel = None
        table = self.table
        plist[0].ph = self.table.get("_:") or plist[0].ph
        insert: Optional[str] = None
        unstress_count = 0
        j = 0
        while insert is not None or j < len(plist) - 2:
            inserted = insert is not None
            if inserted:
                new = ListPhoneme(table.get(insert), table)
                new.type = 0    # memset() leaves plist->type clear, so it is never a prevVowel
                plist.insert(j, new)
                insert = None
            entry = plist[j]
            if entry.is_switch:
                table = entry.table
            following = plist[j + 1]
            data = self._interpret(j, self._change_pass)

            if data.change_next and table.get(data.change_next):
                following.ph = table.get(data.change_next)
                following.type = following.ph.type

            if data.insert and not inserted and table.get(data.insert):
                # the inserted phoneme takes this slot, with its word start and its stress; the
                # original is queued behind it as a new, unstressed entry
                insert = entry.ph.mnemonic
                data = self._reinterpret(j, table.get(data.insert), table)

            deleted = False
            if data.change is not None:
                if data.change == "NULL":
                    entry.ph = _NULL
                    deleted = True
                elif table.get(data.change):
                    data = self._reinterpret(j, table.get(data.change), table)

            if entry.ph.type == phVOWEL and not deleted:
                if entry.stresslevel <= 1:
                    unstress_count += 1
                    if self.stress_flags & 0x08:
                        self._diminish_pair(j)
                    elif unstress_count > 1 and not unstress_count & 1:
                        # every second unstressed syllable is reduced to 'diminished', but not the
                        # last phoneme of a stressed word. (word_stress is the value left by the
                        # word stress loop: that of the clause's last word.)
                        if self.no_dim or (self._last_word_stress > 3 and following.sourceix):
                            unstress_count = 1
                        else:
                            entry.stresslevel = 0
                else:
                    unstress_count = 0

            if following.synthflags & SFLAG_LENGTHEN and j > 0 and following.ph.type in _DOUBLED_TYPES:
                insert = following.ph.mnemonic
                following.synthflags ^= SFLAG_LENGTHEN

            if following.sourceix:
                insert = self._word_boundary_pause(entry, following, insert, inserted, bool(out))

            if insert is None and data.append and table.get(data.append):
                insert = data.append

            if not deleted:
                new = copy(entry)
                new.type = entry.ph.type
                out.append(new)
            j += 1
        self._list = []
        return out + plist[-2:]

    @staticmethod
    def _promote_stress(plist: List[ListPhoneme]) -> None:
        """An unstressed last word passes the clause accent back to a `$strend2` word."""
        max_stress = 0
        j = len(plist) - 3
        while j >= 0:
            max_stress = max(max_stress, plist[j].stresslevel)
            if plist[j].sourceix:
                break
            j -= 1
        if max_stress >= 4:
            return
        for entry in reversed(plist[:max(j, 0)]):
            if entry.synthflags & SFLAG_PROMOTE_STRESS:
                entry.stresslevel = 4
                return
            if entry.stresslevel >= 4:
                return

    def _drop_switches(self, plist: List[ListPhoneme]) -> List[ListPhoneme]:
        """Remove the phonSWITCH entries that change nothing and mark the foreign phonemes."""
        out: List[ListPhoneme] = []
        current = self.table
        word_start = False
        for j, entry in enumerate(plist):
            if current is not self.table:
                entry.synthflags |= SFLAG_SWITCHED_LANG
            if entry.is_switch:
                nxt = plist[j + 1:j + 3]
                if (entry.table is current or (nxt and nxt[0].is_switch)
                        or (len(nxt) > 1 and nxt[0].ph.mnemonic == "_:" and nxt[1].is_switch)):
                    word_start = word_start or entry.sourceix
                    continue
                current = entry.table
            if word_start:
                entry.sourceix = True
                word_start = False
            out.append(entry)
        return out

    def _regressive_voicing(self, plist: List[ListPhoneme]) -> None:
        """Port of SetRegressiveVoicing (phonemelist.c:470) over the whole clause."""
        regression = self.regression
        voicing = 0
        for j in range(len(plist) - 1, -1, -1):
            entry = plist[j]
            ph = entry.ph
            if entry.synthflags & SFLAG_SWITCHED_LANG:
                voicing = 1 if regression & 0x100 else 0
                continue
            stop = False
            if regression & 0x2 and ph.mnemonic[:1] in ("v", "R"):
                stop = True
                if regression & 0x10:
                    voicing = 0
            if ph.type in (phSTOP, phFRICATIVE, phVSTOP, phVFRICATIVE):
                own = 1 if ph.type in (phSTOP, phFRICATIVE) else 2
                if voicing == 0 and regression & 0xf:
                    voicing = own
                elif voicing == 3 - own and ph.voicing_switch and self.table.get(ph.voicing_switch):
                    entry.ph = self.table.get(ph.voicing_switch)
            elif not regression & 0x8 or ph.type in (phPAUSE, phVOWEL):
                voicing = 0
            if stop:
                voicing = 0
            if entry.sourceix:
                if regression & 0x04:
                    voicing = 0
                if regression & 0x100 and voicing == 0:
                    voicing = 1

    def _substitute(self, plist: List[ListPhoneme]) -> List[ListPhoneme]:
        """Port of SubstitutePhonemes (phonemelist.c:53): the voice file's `replace` lines."""
        out: List[ListPhoneme] = []
        word_start = False
        for ix, entry in enumerate(plist):
            if word_start:
                entry.sourceix = True
                word_start = False
            if not entry.synthflags & SFLAG_SWITCHED_LANG and self.replaces:
                word_end = (ix == len(plist) - 1 or plist[ix + 1].sourceix
                            or plist[ix + 1].ph.type == phPAUSE)
                deleted = False
                for flags, old, new in self.replaces:
                    if entry.ph.mnemonic != old or (flags & 1 and not word_end) \
                            or (flags & 2 and (entry.stresslevel & 7) > 3) \
                            or (flags & 4 and not entry.sourceix):
                        continue
                    if new is None:
                        deleted = True
                    elif self.table.get(new):
                        entry.ph = self.table.get(new)
                        if entry.stresslevel > 1 and "unstressed" in entry.ph.flags:
                            entry.stresslevel = 0
                    break
                if deleted:
                    word_start = entry.sourceix
                    continue
            entry.type = entry.ph.type
            out.append(entry)
        return out

    def _set_word_stress(self, plist: List[ListPhoneme]) -> None:
        """Give each phoneme the highest stress level of its word."""
        self._last_word_stress = 0
        end = len(plist) - 2
        j = 0
        while j < end:
            if not plist[j].sourceix:
                j += 1
                continue
            k = j + 1
            while k < end and not plist[k].sourceix:
                k += 1
            level = max(e.stresslevel for e in plist[j:k])
            for entry in plist[j:k]:
                entry.wordstress = level
            self._last_word_stress = level
            j = k

    def _diminish_pair(self, j: int) -> None:
        """stress_flags 0x08: two unstressed syllables in a row are diminished, when their words
        carry no stress."""
        entry = self._list[j]
        for other in self._list[j + 1:]:
            if other.type == phPAUSE:
                return
            if other.type == phVOWEL:
                if other.stresslevel <= 1:
                    if entry.wordstress < 4:
                        entry.stresslevel = 0
                    if other.wordstress < 4:
                        other.stresslevel = 0
                return

    def _word_boundary_pause(self, entry: ListPhoneme, following: ListPhoneme,
                             insert: Optional[str], inserted: bool, started: bool) -> Optional[str]:
        """The pause a language puts between two words (langopts.vowel_pause, word_gap)."""
        vp = self.vowel_pause
        if vp and entry.ph.type != phPAUSE:
            if entry.ph.type != phVOWEL and vp & 0x200:
                insert = "_!"
            if following.ph.type == phVOWEL:
                if vp & 0x0c:
                    insert = "_!" if vp & 0x0c == 0x0c else "_|"
                if entry.ph.type == phVOWEL and vp & 0x03:
                    insert = "_" if vp & 0x03 == 2 else "_|"
                if following.stresslevel >= 4 and vp & 0x100:
                    insert = "_"
        if not inserted and started and self.word_gap:
            if self.word_gap > 1 or insert not in ("_", "_!"):
                insert = (None, "_|", "_", "_:", "_::", "?", "_::", "_::")[self.word_gap]
        return insert

    def _reinterpret(self, j: int, ph: Phoneme, table: PhonemeTable) -> _PhonemeData:
        """Port of ReInterpretPhoneme: run the program of the phoneme that replaced entry `j`."""
        entry = self._list[j]
        if ph.type == phVOWEL:
            entry.synthflags |= SFLAG_SYLLABLE
            if entry.ph.type != phVOWEL:
                entry.stresslevel = 0
        else:
            entry.synthflags &= ~SFLAG_SYLLABLE
        entry.ph = ph
        entry.table = table
        return self._interpret(j, True)

    # -- InterpretPhoneme ---------------------------------------------------------------------

    def _program(self, ph: Phoneme) -> list:
        """The parsed program of a phoneme, from the cache."""
        prog = self._programs.get(id(ph))
        if prog is None:
            prog = self._programs[id(ph)] = _parse(ph.program) if ph.program else []
        return prog

    def _callee(self, ref: str, table: Optional[PhonemeTable]) -> list:
        """The program a CALL runs: `table/phoneme`, a procedure, or a phoneme of this table."""
        if "/" in ref:
            tname, _, mnem = ref.partition("/")
            other = self.source.table(tname)
            if other is not None and other.get(mnem) is not None:
                return self._program(other.get(mnem))
        if ref in self.source.procedures:
            if ref not in self._procedures:
                self._procedures[ref] = _parse(self.source.procedures[ref])
            return self._procedures[ref]
        ph = table.get(ref) if table is not None else None
        return self._program(ph) if ph is not None else []

    def _interpret(self, j: int, change_pass: bool) -> _PhonemeData:
        """Port of InterpretPhoneme (synthdata.c:751) for list entry `j`."""
        entry = self._list[j]
        self._change_pass = change_pass
        if change_pass and entry.sourceix:
            self._prev_vowel = None
        data = _PhonemeData()
        if entry.ph.program:
            self._run(self._program(entry.ph), j, data, 0)
        if change_pass and entry.type == phVOWEL:
            self._prev_vowel = copy(entry)
        return data

    def _run(self, block: list, j: int, data: _PhonemeData, depth: int) -> bool:
        """Run a program block. True when the program (or the called one) has ended."""
        for stmt in block:
            op = stmt[0]
            if op == "IF":
                chosen = stmt[2]
                for cond, inner in stmt[1]:
                    if self._condition(cond, j):
                        chosen = inner
                        break
                if self._run(chosen, j, data, depth):
                    return True
            elif op == "CALL":
                if depth < 10:
                    # the end of the called program returns here
                    self._run(self._callee(stmt[1], self._list[j].table), j, data, depth + 1)
            elif op == "ipa":
                data.ipa = stmt[1]
            elif op in ("RETURN", "FMT", "WAV"):
                return True
            elif not self._change_pass and op != "ChangePhoneme":
                continue
            elif op == "ChangePhoneme":
                data.change = stmt[1]
                if self._change_pass:
                    return True
            elif op in _CHANGE_IF:
                if self._stress(self._list[j], j, _CHANGE_IF[op], True):
                    data.change = stmt[1]
                    return True
            elif op == "InsertPhoneme":
                data.insert = stmt[1]
            elif op == "AppendPhoneme":
                data.append = stmt[1]
            elif op == "ChangeNextPhoneme":
                data.change_next = stmt[1]
            elif op == "IfNextVowelAppend":
                if self._list[j + 1].ph.type == phVOWEL:
                    data.append = stmt[1]
        return False

    def _condition(self, terms: List[Tuple[bool, str, str, str]], j: int) -> bool:
        """Evaluate the terms of an IF line, joined by AND and OR from left to right."""
        truth = True
        use_or = False
        for negated, func, arg, op in terms:
            if use_or and truth or not use_or and not truth:
                pass    # conditions have no side effects: the result is already known
            else:
                truth = self._test(func, arg, j) != negated
            use_or = op == "OR"
        return truth

    def _starts(self, j: int) -> bool:
        """plist[j].sourceix: the entry is the first phoneme of a word."""
        return 0 <= j < len(self._list) and self._list[j].sourceix

    def _test(self, func: str, arg: str, j: int) -> bool:
        """Port of InterpretCondition (synthdata.c:470)."""
        plist = self._list
        entry: Optional[ListPhoneme] = None
        k = j
        use_end = False
        if func in ("prevPh", "prevPhW"):
            if func == "prevPhW" and self._starts(j):
                return False
            k = j - 1
            use_end = True
            if k >= 0 and plist[k].ph is _NULL:
                k -= 1  # a deleted phoneme: look at the one before it
        elif func == "nextPh":
            k = j + 1
        elif func == "nextPhW":
            if self._starts(j + 1):
                return False
            k = j + 1
        elif func == "next2Ph":
            k = j + 2
        elif func == "next2PhW":
            if self._starts(j + 1) or self._starts(j + 2):
                return False
            k = j + 2
        elif func == "next3PhW":
            if any(self._starts(j + n) for n in (1, 2, 3)):
                return False
            k = j + 3
        elif func == "prev2PhW":
            if self._starts(j) or self._starts(j - 1):
                return False
            k = j - 2
            use_end = True
        elif func == "nextVowel":
            k = j + 1
            while True:
                if k >= len(plist) or plist[k].sourceix:
                    return False
                if plist[k].ph.type == phVOWEL:
                    break
                k += 1
        elif func == "prevVowel":
            if not self._change_pass or self._prev_vowel is None:
                return False
            entry = self._prev_vowel
            use_end = True
        elif func != "thisPh":
            return False    # PreVoicing(), KlattSynth(), MbrolaSynth(): not for the text output
        if entry is None:
            if k < 0 or k >= len(plist):
                return arg in ("isPause", "isPause2", "isNotVowel")
            entry = plist[k]
        ph = entry.ph

        if arg == "isNotVowel":
            return ph.type != phVOWEL
        if arg in _TYPE_CONDITIONS:
            return ph.type == _TYPE_CONDITIONS[arg]
        if arg == "isPause2":
            return ph.type == phPAUSE
        if arg in _FLAG_CONDITIONS:
            return _FLAG_CONDITIONS[arg] in ph.flags
        if arg == "isSibilant":
            return "sibilant" in ph.flags or "sib" in ph.flags
        if arg == "isVelar":
            return ph.place == "vel"
        if arg == "isVoiced":
            return ph.type in (phVOWEL, phLIQUID) or "vcd" in ph.flags
        if arg in _STRESS_CONDITIONS:
            return self._stress(entry, k, arg, False)
        if arg == "isWordStart":
            return bool(entry.sourceix)
        if arg == "isTranslationGiven":
            return bool(entry.synthflags & SFLAG_DICTIONARY)
        if arg == "isWordEnd":
            return k + 1 >= len(plist) or plist[k + 1].sourceix or plist[k + 1].ph.type == phPAUSE
        if arg == "isAfterStress":
            if entry.sourceix:
                return False
            for n in range(k - 1, -1, -1):
                if plist[n].stresslevel & 0xf >= 4:
                    return True
                if plist[n].sourceix:
                    break
            return False
        if arg == "isFinalVowel":
            for other in plist[k + 1:]:
                if other.sourceix:
                    return True
                if other.ph.type == phVOWEL:
                    return False
            return True
        if arg in ("isFirstVowel", "isSecondVowel"):
            count = 0
            for n in range(k, -1, -1):
                if plist[n].ph.type == phVOWEL:
                    count += 1
                if plist[n].sourceix:
                    break
            return count == (1 if arg == "isFirstVowel" else 2)
        # a phoneme name, or a vowel group (#i): the end of the previous vowel or the start of
        # this or the next phoneme
        if ph.mnemonic == arg:
            return True
        if use_end and ph.type == phVOWEL:
            return ph.endtype == arg
        return ph.starttype == arg

    def _stress(self, entry: ListPhoneme, k: int, condition: str, is_change: bool) -> bool:
        """Port of StressCondition (synthdata.c:410)."""
        if entry.ph.type == phVOWEL:
            vowel = entry
        elif 0 <= k + 1 < len(self._list) and self._list[k + 1].ph.type == phVOWEL:
            vowel = self._list[k + 1]
        else:
            return False    # no stress level for this consonant
        level = vowel.stresslevel & 0xf
        if self._change_pass:
            if is_change and entry.synthflags & SFLAG_DICTIONARY and not self.reduce_dict:
                return False    # phonemes given by the dictionary keep their quality
            if self.reduce_max and level >= vowel.wordstress:
                level = STRESS_IS_PRIMARY
        below, limit = _STRESS_CONDITIONS[condition]
        if below is None:
            return level >= vowel.wordstress
        return level < limit if below else level > limit

    # -- CalcPitches and GetTranslatedPhonemeString -------------------------------------------

    @staticmethod
    def set_tonic(plist: List[ListPhoneme], clause_tone: int = 0) -> None:
        """The stress levels CalcPitches (intonation.c) leaves in the list: the clause accent goes
        to the last stressed syllable, or to the last one of the strongest if none is stressed."""
        syllables = [e for e in plist[1:-2] if e.synthflags & SFLAG_SYLLABLE]
        if not syllables:
            return
        if clause_tone != CLAUSE_TONE_NONE:
            level = max(e.stresslevel for e in syllables)
            strongest = [e for e in syllables if e.stresslevel >= min(level, 4)]
            strongest[-1].stresslevel = PRIMARY_LAST
        level = 0
        for entry in reversed(plist[1:-2]):
            if entry.synthflags & SFLAG_SYLLABLE:
                level = entry.stresslevel
            entry.stresslevel = level

    def to_text(self, plist: List[ListPhoneme], ipa: bool = True, tie: Optional[str] = None,
                separator: Optional[str] = None) -> str:
        """Port of GetTranslatedPhonemeString (dictionary.c:560)."""
        self._list = plist
        separator = None if tie else separator
        out: List[str] = []
        started = False
        for j in range(1, len(plist) - 2):
            entry = plist[j]
            if entry.is_switch:
                body = "(%s)" % entry.table.name
            else:
                body = self._name(entry.ph, j, ipa)
            if entry.sourceix and started:
                out.append(" ")
            started = started or entry.sourceix
            if separator and j > 1 and (not entry.sourceix or separator == " "):
                # a phoneme without text takes a separator too
                if not (body and 0x2b0 <= ord(body[0]) <= 0x36f):
                    out.append(separator)
            if entry.synthflags & SFLAG_SYLLABLE and entry.stresslevel > 1:
                level = min(entry.stresslevel, STRESS_IS_PRIORITY)
                out.append(("ˈ" if level > 3 else "ˌ") if ipa else "==,,''"[level])
            for n, ch in enumerate(body):
                if tie and n > 0 and not 0x2b0 <= ord(ch) <= 0x36f and ch.isalpha():
                    out.append(tie)
                out.append(ch)
            if entry.is_switch:
                continue
            if entry.synthflags & SFLAG_LENGTHEN:
                out.append(self._name(self.table.get(":"), j, ipa))
            if entry.synthflags & SFLAG_SYLLABLE and entry.ph.type != phVOWEL:
                out.append(self._name(self.table.get("-"), j, ipa))
            if entry.tone_ph is not None:
                out.append(self._name(entry.tone_ph, j, ipa))
        self._list = []
        return "".join(out)

    def _name(self, ph: Phoneme, j: int, ipa: bool) -> str:
        """Port of WritePhMnemonic (dictionary.c:441) for phoneme `ph` at list position `j`.

        espeak runs the program of the ENTRY's phoneme also when it writes the length, syllabic
        or tone mark of that entry, so an `ipa` line of the phoneme is written again there."""
        if ipa:
            text = self._interpret(j, False).ipa
            if text is not None:
                return "" if text[:1] == " " else text.replace("|", "")
        return mnemonic_text(ph, ipa)


def is_stress_mark(ph: Phoneme) -> bool:
    """A stress phoneme that sets the level of the next vowel (a tone has a digit name)."""
    return ph.type == phSTRESS and not ph.mnemonic.isdigit()
