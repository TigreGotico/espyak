"""Clause-level translation: a word is read with the words around it (espyak.clause).

espeak-ng writes a whole clause to one phoneme list before it runs the phoneme programs, so a
phoneme can test the phoneme of the next word (French liaison), and the flags of a word
(`$verbf`, `$pastf`...) choose the reading of the words that follow.

Every expected value was taken from espeak-ng 1.52.0 and is checked again against the oracle.
"""
import pytest

from espyak import language_data
from espyak.api import G2P
from espyak.clause_text import read_clauses

_G2P = {}


def g2p(lang: str) -> G2P:
    """One engine for each language, shared by the tests."""
    if lang not in _G2P:
        _G2P[lang] = G2P(lang)
    return _G2P[lang]


def spoken(text: str) -> str:
    """The phonemes without the line breaks and double spaces of the program."""
    return " ".join(text.split())


# A word-final consonant is spoken before a vowel: the linking phoneme (`z#`, `t#`, `n#`...) looks at
# the next word.
FRENCH_LIAISON = [
    ("fr", "les enfants", "le-z ɑ̃fˈɑ̃"),
    ("fr", "Il est arrivé.", "il ɛt aʁivˈe"),
    ("fr", "un ami", "œ̃n amˈi"),
    ("fr", "premier étage", "pʁəmjˈeʁ etˈaʒ"),
    ("fr", "dix heures", "dˈiz ˈœʁ"),
    ("fr", "neuf heures", "nˈœv ˈœʁ"),
    ("fr", "Nous avons un petit enfant.", "nuz avˈɔ̃z œ̃ pətˈit ɑ̃fˈɑ̃"),
    ("fr", "Zoé Bérubé est allée aux États-Unis.", "zɔˈe beʁybˈe ɛt alˈe oz etˈazynˈi"),
    ("fr", "deux oiseaux", "dˈøz wazˈo"),
    ("fr", "quand il vient", "kɑ̃t il vjˈɛ̃"),
]

# The same consonant is silent before another one, and `h aspiré` allows no liaison.
FRENCH_BEFORE_CONSONANT = [
    ("fr", "six mois", "sˈi mwˈa"),
    ("fr", "dix mille", "dˈi mˈil"),
    ("fr", "huit jours", "yˈi ʒˈuʁ"),
    ("fr", "vingt-deux", "vˈɛ̃tdˈø"),
    ("fr", "les héros", "le- eʁˈo"),
    ("fr", "les enfants, les amis", "le-z ɑ̃fˈɑ̃ le-z amˈi"),
    ("fr", "un petit chat", "œ̃ pətˈi ʃˈa"),
]

# Inside a hyphenated group, with the entries of several words.
FRENCH_HYPHENS = [
    ("fr", "Ont-ils mangé ?", "ˈɔ̃til mɑ̃ʒˈe"),
    ("fr", "Prenez-en.", "pʁənˈezˈɑ̃"),
    ("fr", "Parle-t-il ?", "pˈaʁltˈil"),
    ("fr", "A-t-elle fini ?", "atɛl finˈi"),
    ("fr", "c'est-à-dire", "sɛtadˈiʁ"),
    ("fr", "vingt-et-un", "vˈɛ̃teˈœ̃"),
    ("fr", "pot-au-feu", "pˈotofˈø"),
    ("fr", "Est-ce que tu viens ?", "ɛs kə ty vjˈɛ̃"),
    ("fr", "puis-je", "pyˈiʒ"),
    ("fr", "tous les jours", "tu le- ʒˈuʁ"),
]

# $verb, $noun, $atend and the flags that announce a verb or a noun.
FRENCH_CONTEXT = [
    ("fr", "Ils content une histoire.", "il kˈɔ̃tt yn istwˈaʁ"),
    ("fr", "Il est content.", "il ɛ kɔ̃tˈɑ̃"),
    ("fr", "nous portions des portions", "nu pɔʁtjˈɔ̃ de- pɔʁsjˈɔ̃"),
    ("fr", "le fils et les fils", "lə- fˈis e le- fˈil"),
    ("fr", "On a dit que j'ai raison.", "ɔ̃n a dˈi kə ʒe ʁɛzˈɔ̃"),
    ("fr", "Ils le président.", "il lə- pʁezˈid"),
    ("fr", "le président", "lə- pʁezidˈɑ̃"),
    ("fr", "Prends-le.", "pʁˈɑ̃lˈə-"),
    ("fr", "J'en ai plus.", "ʒɑ̃n e plˈy"),
]

# $verbf, $nounf and $pastf carry over to the next words.
ENGLISH_CONTEXT = [
    ("en-us", "to close the door", "tə klˈoʊz ðə dˈɔːɹ"),
    ("en-us", "They present it.", "ðeɪ pɹɪzˈɛnt ɪt"),
    ("en-us", "a present", "ɐ pɹˈɛzənt"),
    ("en-us", "You use it.", "juː jˈuːz ɪt"),
    ("en-us", "the use", "ðə jˈuːs"),
    ("en-us", "Have you read it?", "hæv juː ɹˈɛd ɪt"),
    ("en-us", "It was read aloud.", "ɪt wʌz ɹˈɛd ɐlˈaʊd"),
    ("en-us", "We separate them.", "wiː sˈɛpɚɹˌeɪt ðˌɛm"),
    ("en-us", "to live here", "tə lˈɪv hˈɪɹ"),
    ("en-us", "to go", "tə ɡˈoʊ"),
    ("en-us", "to eat", "tʊ ˈiːt"),
    ("en-us", "an excuse", "ɐn ɛkskjˈuːs"),
    ("en-us", "Excuse me.", "ɛkskjˈuːs mˌiː"),
]

# Contexts that cross a word boundary in other languages.
OTHER_LANGUAGES = [
    ("es", "un vino bueno", "ˈum bˈino βwˈeno"),
    ("pt", "as aves", "ɐz ˈavɨʃ"),
    ("pt-br", "Os amigos estão aqui.", "ʊz ˌæmˈiɡʊz estˌɐ̃ʊ̃ akˈi"),
    ("it", "C'è un problema.", "tʃe ʊn problˈɛma"),
    ("ca", "els amics", "əlz əmˈiks"),
    ("ca", "M'han dit que no.", "mˈan dˈit kə nˈo"),
    ("pl", "w domu", "w dˈɔmu"),
    ("cs", "s tebou", "s tˈeboʊ"),
    ("ru", "с тобой", "s tʌbˈoj"),
    ("ro", "într-un oraș", "ˈɨntrun oɾˈaʃ"),
    ("de", "Das ist ein Problem.", "das ɪst aɪn pɾoːblˈeːm"),
    ("nl", "Ik heb het niet.", "ɪk hɛp hət nˈit"),
    ("hu", "Ez egy szép nap.", "ˈɛz ˈɛɟ sˈeːp nˌɑp"),
    ("el", "στην πόλη", "stim bˈoli"),
    ("el", "να σ' ακούσω", "na sakˈuso"),
    ("nl", "Hij voegde het toe.", "hɛɪ vˈuɣdə hə tˈu"),
    ("sk", "vulgárnej", "vˈulɡaːrɲej"),
    ("tr", "gitsem iyi olur", "ɟˈɪtsæm ijˈi oɫˈʊr"),
    ("bg", "в града", "vɡrˈadɐ"),
    ("sv", "Jag är här.", "jɑːɡ ɛːr hˈɛːr"),
    ("da", "Jeg har set den.", "jɑj hɑ sˈʔet dɛn"),
]

# Years, times, ordinals, superscripts and Roman numbers in a clause.
NUMBERS = [
    ("en-us", "in 1984", "ɪn nˈaɪntiːnhˈʌndɹɪd ˈeɪɾi fˈɔːɹ"),
    ("en-us", "1,984", "wˈʌn θˈaʊzənd nˈaɪnhˈʌndɹɪd ˈeɪɾi fˈɔːɹ"),
    ("en", "at 02:30 today", "at tˈuː θˈɜːti tədˈeɪ"),
    ("en", "the 101st day", "ðə wˈɒnhˈʌndɹɪdən fˈɜːst dˈeɪ"),
    ("fr", "en 1984", "ɑ̃ mil nœfsɑ̃ katʁəvɛ̃kˈatʁ"),
    ("fr", "le 21e étage", "lə- vɛ̃teˈœ̃ ˈə etˈaʒ"),
    ("fr", "10 000 euros", "di mˈil øʁˈo"),
    ("fr", "Louis XIV", "lwˈi katɔʁz ʁomˈɛ̃"),
    ("de", "09:05 Uhr", "nˈɔøn uːɾ nˈʊl fˈʏnf ˈuːɾ"),
    ("it", "la 1ª volta", "la prˈima vˈɔlta"),
    ("es", "CO₂ y m²", "kˈo ðˈos i ˈɛme ðˈos"),
    ("en", "chapter IX", "tʃˈaptə ɹˌəʊmən nˈaɪn"),
    ("fr", "3.14", "tʁwa pwɛ̃ katˈɔʁz"),
    ("de", "am 12.05.2024", "am tsvˈœlf pʊŋkt nˈʊl fˈʏnf pʊŋkt tsvˈaɪ tˈaʊzənt fˈiːɾ ʊnttsvˈantsɪç"),
    ("da", "den 12. juni", "dɛn tˈʌlfdə jˈʔunʔi"),
    ("nl", "de 3e keer", "də dˈɛrdə ˈeː kˈɪːr"),
    ("hu", "2024. június 21-én", "kˈeːtɛzɛr husonneːɟ jˈuːniuʃ hˈusonɛɟːɛdikeːn"),
    ("es", "el 121º día", "el θɛntˈɛsimˌo βixˌɛsimˌopɾimˈɛɾo ðˈia"),
    ("hr", "27 zemalja", "dvˌadɛsɛtsˈɛdæm zˈɛmæʎæ"),
    ("uk", "0,53", "nˈuʎ pjˈat trˈɪ"),
    ("bg", "398 236", "trˈistɐ dˌeveddesˈetiˈosem çˈilɐdˌi dvˈestɐ trˈidesˌetiʃˈest"),
    ("eu", "1950eko", "mˈiʎa βeðˈeɾats̻ˌieˌunetˌa βerˌoɣeɪtˌaamˈar ˌeko"),
    ("en", "2,345,678", "tˈuː mˈɪliən θɹˈiːhˈʌndɹɪdən fˈɔːti fˈaɪv θˈaʊzənd sˈɪkshˈʌndɹɪdən sˈɛvənti ˈeɪt"),
]

# Runs of symbols, abbreviations and brackets.
SYMBOLS = [
    ("en", "https://example.org", "ˌeɪtʃtˌiːtˈiːpˌiːˈɛs kˈəʊlənslˌaʃslaʃ ɛɡzˈampəl dˈɒt ˈɔːɡ"),
    ("en", "the U.S.A.'s flag", "ðə jˌuːˌɛsˈeɪ z flˈaɡ"),
    ("fr", "« Bonjour »", "bɔ̃ʒˈuʁ"),
    ("fr", "M. Bérubé (Zoé)", "ˈɛm beʁybˈe zɔˈe"),
]

# `[[...]]` holds phonemes, as in the espeak-ng program.
ISSUE_22 = [
    ("ca", "12345", "dˈodzə mˌil tɾˌesˈens kwəɾˌantəsˌiŋk"),
    ("ca", "3.14", "tɾˈɛs puŋ kətˈorzə"),
    ("en", ".5%", "dɒtfˈaɪv pəsˈɛnt"),
    ("en", "5.%", "fˈaɪv"),
    ("en", "a!=b", "ɐ nˈɒtiːkwəlz bˈiː"),
    ("en", "a>=b", "ɐ ɡɹˈeɪtəɹˌɔːɹiːkwəl bˈiː"),
    ("nl", "a|b", "ˈaː pˈɛɪ pˈeː"),
]

LARGE_NUMBERS = [
    ("es", "1.000.000.000", "ˈuno mˈil miʝˈones"),
    ("es", "2000000000", "dˈos mˈil miʝˈones"),
    ("fr", "1 000 000 000 000", "mˈil miljˈaʁ"),
    ("fr", "5000000000000", "sɛ̃k mˈil miljˈaʁ"),
    ("en", "1,000,000,000,000,000,000,000,000,000,000,000", "wˈɒn θˈaʊzənd nɒnˈɪliən"),
]

# A symbol that only English names. espeak-ng switches to English when the first word of the name has
# flags in the English dictionary ("not sign", "plus or minus"), and else says nothing ("less or
# equal to", "times").
ENGLISH_SYMBOLS = [
    ("ca", "a × b", "ə βˈe"),
    ("es", "a × b", "a βˈe"),
    ("it", "a × b", "a bˈi"),
    ("pt", "a ≤ b", "ɐ bˈe"),
    ("fr", "a ≤ b", "a bˈe"),
    ("fr", "a → b", "a bˈe"),
    ("fr", "a № b", "a bˈe"),
    ("fr", "≤", ""),
    ("pl", "a ≤ b", "a bˈɛ"),
    ("sv", "a ≤ b", "ˈɑː bˈeː"),
    ("tr", "a ≤ b", "ˈa bˈe"),
    ("da", "a ≤ b", "ˈa bˈe"),
    ("fi", "a ≤ b", "ˈaː bˈeː"),
    ("ro", "a ≤ b", "a bˈe"),
    ("hr", "a ≤ b", "æ bˈə"),
    ("sk", "a → b", "a bˈeː"),
    ("lt", "a ≤ b", "ˈa bʲˈee"),
    ("eu", "a ≤ b", "a βˈe"),
    ("fo", "a → b", "ˈa bˈɛː"),
    ("el", "a ≤ b", "(en)ˈeɪ bˈiː(el)"),
    ("es", "a ¬ b", "a nˈot βˈe"),
    ("da", "a ± b", "ˈa (en)plˈʌs ɔː mˈaɪnəs(da) bˈe"),
]

# More characters that end a clause, among them the Greek question mark (U+037E).
CLAUSE_MARKS = [
    ("fr", "Vrai \u2757 Oui \u2753 Non", "vʁˈɛ wˈi nˈɔ̃"),
    ("es", "sí \u203c no", "sˈi nˈo"),
    ("el", "τι\u037e όχι", "tˈi ˈoçi"),
]

# The name of an accented letter takes its own word stress (the end of LookupLetter, numbers.c).
LETTER_NAMES = [
    ("hu", "č", "tsˌeːpˈipɑ"),
    ("hu", "ł", "ˌɛllˈaːthuːzaːʃ"),
    ("hu", "œ", "lˌiɡɑtuːrɑoˈɛ"),
    ("en", "ŝ", "ˌɛssˈɜːkəmflˌɛks"),
    ("ca", "ŝ", "ˈesəsirkuɱflˌɛks"),
]

OTHER_SCRIPTS = [
    ("it", "ж", "tʃɪrˈillɪko(ru)ʒˈɛ(it)"),
    ("fr", "ж", "(en)sɪɹˈɪlɪkʒˈɛː(fr)"),
    ("de", "ж", "kyːrˈɪlɪʃ(en)ʒˈɛː(de)"),
    ("fr", "中", "(en)tʃˈaɪniːz(fr)lˈɛtʁ"),
    ("it", "한", "(ko)hˈɐn(it)"),
]

PHONEME_INPUT = [
    ("en-us", "[[kl'oUz]]", "klˈoʊz"),
    ("en-us", "Please [[kl'oUz]] the door.", "plˈiːz klˈoʊz ðə dˈɔːɹ"),
    ("fr", "le [[bOnZ'uR]] du matin", "lə- bɔnʒˈur dy- matˈɛ̃"),
]

CASES = (FRENCH_LIAISON + FRENCH_BEFORE_CONSONANT + FRENCH_HYPHENS
         + FRENCH_CONTEXT + ENGLISH_CONTEXT + OTHER_LANGUAGES
         + NUMBERS + SYMBOLS + ENGLISH_SYMBOLS + CLAUSE_MARKS + LETTER_NAMES + OTHER_SCRIPTS + PHONEME_INPUT)


@pytest.mark.parametrize("lang,text,want", CASES)
def test_reads_the_clause(lang: str, text: str, want: str) -> None:
    assert spoken(g2p(lang).phonemize(text)) == want


@pytest.mark.parametrize("lang,text,want", CASES)
def test_matches_oracle(oracle, lang: str, text: str, want: str) -> None:
    assert spoken(oracle(text, lang)) == want


@pytest.mark.parametrize("lang,text,want", ENGLISH_SYMBOLS)
def test_english_symbols_force_compat(lang: str, text: str, want: str) -> None:
    assert spoken(G2P(lang, force_compat=True).phonemize(text)) == want


@pytest.mark.parametrize("lang,text,want", ISSUE_22)
def test_issue_22_byte_for_byte(oracle, lang: str, text: str, want: str) -> None:
    """These seven inputs are compared as they are, spaces included."""
    assert g2p(lang).phonemize(text) == want
    assert oracle(text, lang) == want


@pytest.mark.parametrize("lang,text,want", LARGE_NUMBERS)
def test_large_numbers(oracle, lang: str, text: str, want: str) -> None:
    """A magnitude without a name of its own is said with two: es "mil millones"."""
    assert spoken(g2p(lang).phonemize(text)) == want
    assert spoken(oracle(text, lang)) == want


@pytest.mark.parametrize("text,want", [
    ("٥", "fˈaɪv"), ("５", "fˈaɪv"), ("१२", "twˈɛlv"), ("a ٥ b", "ɐ fˈaɪv bˈiː"),
    ("[[k٥]] ٥", "k fˈaɪv"),
    # the word splitter does not see a soft hyphen or a U+200C between the brackets
    ("[[k]\u00ad] ٥", "k fˈaɪv"), ("[[k]\u200c] ٥", "k fˈaɪv"), ("[\u00ad[k٥]] ٥", "k fˈaɪv"),
])
def test_digits_of_other_scripts(text: str, want: str) -> None:
    """They are read as numbers, except in phoneme input. See docs/divergences.md."""
    assert g2p("en").phonemize(text) == want


def test_digits_of_other_scripts_force_compat(oracle) -> None:
    """espeak-ng does not say them."""
    engine = G2P("en", force_compat=True)
    for text in ("٥", "５", "१२", "a ٥ b"):
        assert spoken(engine.phonemize(text)) == spoken(oracle(text, "en"))


def test_private_marker_in_phoneme_input() -> None:
    """The characters that mark a change of phoneme table are ignored in phoneme input."""
    assert g2p("en").phonemize("[[\ue010]]") == ""
    assert g2p("en").phonemize("[[\ue010ru\ue011a]]") == g2p("en").phonemize("[[rua]]")


def test_foreign_words_do_not_remember_the_text_before(oracle) -> None:
    """What an English word announces in Russian text ends with the text, not with the clause."""
    engine = g2p("ru")
    for text in ("present", "They", "present", "They, present", "present"):
        assert spoken(engine.phonemize(text)) == spoken(oracle(text, "ru"))


def test_very_long_grouped_number() -> None:
    """The number of digits is limited, so int() accepts them."""
    assert g2p("fr").phonemize("1" + " 000" * 1434)
    assert g2p("fr").phonemize("1" + " 234" * 1434)


def test_no_state_is_left_from_the_text_before() -> None:
    """A flag such as $verbf ends with its clause, and with its call."""
    engine = g2p("en-us")
    alone = engine.phonemize("present")
    engine.phonemize("They")
    assert engine.phonemize("present") == alone
    assert "pɹˈɛzənt" in engine.phonemize("They. Present")


def test_word_methods_are_not_changed_by_a_clause() -> None:
    engine = G2P("fr")
    before = engine.translate_word("enfants")
    engine.phonemize("les enfants")
    assert engine.translate_word("enfants") == before


def test_notations(oracle) -> None:
    engine = g2p("fr")
    assert spoken(engine.phonemize("les enfants", ipa=False)) == spoken(
        oracle("les enfants", "fr", "x"))
    assert engine.phonemize("les amis", separator="_") == "l_e-_z a_m_ˈi"


@pytest.mark.parametrize("lang,text,want", [
    ("fr", "italie en France", "i_t_a_l_ˈi_ ɑ̃ f_ʁ_ˈɑ̃_s"),
    ("en", "the apple tree", "ð_ɪ_ ˈa_p_əl t_ɹ_ˈiː"),
    ("it", "gli amici", "ʎ_ɪ_ a_m_ˈi_tʃ_ɪ"),
    ("it", "Lo ha trovato?", "l_o_ a t__r_o_v_ˈa_t_o"),
    ("ru", "добрый вечер", "d_ˈo_b__r_y_j vʲ_ˈe_tʃʲ_i_r"),
])
def test_separator_after_a_phoneme_without_text(lang: str, text: str, want: str) -> None:
    """espeak-ng --sep=_ writes a separator also for a phoneme that has no text."""
    assert spoken(g2p(lang).phonemize(text, separator="_")) == want


def test_line_for_each_clause() -> None:
    assert g2p("fr").phonemize("Oui. Non.").split() == ["wˈi", "nˈɔ̃"]


def test_reader_splits_clauses() -> None:
    engine = g2p("en")
    options = engine.clause_translator().options
    clauses = list(read_clauses("One, two (three). Four?", options))
    assert [clause.is_sentence for clause in clauses] == [False, True, True]


@pytest.mark.parametrize("lang", language_data.CLAUSE_LANGUAGES)
def test_clause_languages_load(lang: str) -> None:
    engine = G2P(lang)
    assert engine.phonemize("a 1").strip()
    assert engine.phonemize("") == ""


def test_other_languages_keep_the_word_path() -> None:
    engine = G2P("sw")
    assert not engine._config.get("clause_phoneme_list")
    assert engine.phonemize("habari")
