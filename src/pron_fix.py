"""Tech Shot — pronunciation fix for Kokoro's Hindi voice.

Kokoro's Hindi (hm_omega) mispronounces some Devanagari spellings so badly
that Whisper hears a different word — the "robotic" sound the user
reported on the v6 GTA 6 reel (2026-11-24):

  script           Whisper heard      problem
  इंतज़ार          इंद्दार            ज़ read as द
  जीटीए 6          जीटीए चहाया        digit merges into the next word
  पीएस5            प्येस पांग          acronym + digit garbled
  एक्सबॉक्स        एकसबोक            क्स conjunct + बॉ
  एक्स/एस          एक सलाश एस         "/" read aloud as "slash"
  लॉन्च            लांज               ॉ (aw) mangled
  फॉलो            पालो               फॉ mangled
  मेटाक्रिटिक      मेटाक्रितिक         क्रि conjunct slurred
  लूसिया          लॉस्या              लू + सि mangled

Fix: rewrite those spellings into forms Kokoro pronounces cleanly, right
before synthesis (after latin_fix, in src/voice.py). The script file and
the on-screen subtitles are NOT touched — subtitles come from the scene
text, so they keep the clean spellings (GTA 6, PS5, ...).

Two layers:
  1. A word dictionary (longest match first) for the known-bad words.
  2. General rules that are safe for colloquial Hindi TTS:
     - nukta consonants -> base (ज़->ज, फ़->फ, क़->क, ख़->ख, ग़->ग):
       Kokoro reads ज़ as द/ज inconsistently; the base consonant is how
       most Hindi speakers say these words anyway. (Caveat: राज़ "secret"
       and राज "kingdom" would merge — राज़ is poetic and near-absent
       from tech news, and an unintelligible ज़ is worse.)
     - ॉ/ऑ (aw) -> ो/ओ: Kokoro mangles the aw sound in loanwords
       (लॉन्च, शॉट, फॉलो, कॉल); "ो" is the colloquial pronunciation.
     - "/" -> space: Kokoro reads it aloud as "slash".
  3. Numbers -> Hindi words (2026-11-29): Kokoro reads digits one by
     one ("₹50,000" came out as "रुपय पचास सुन्या सुन्या सुन्या
     सुन्या" on the 29 Nov laptop reel) — every number is rewritten
     before synthesis: 50000 -> "पचास हजार", 1.38 -> "एक दशमलव तीन
     आठ", 2026 -> "दो हजार छब्बीस". Indian grouping (hazar/lakh/crore).
"""

import re

# Devanagari -> Kokoro-friendly Devanagari. Longest first at apply time.
PRON_MAP = {
    # Acronyms + digits: Kokoro reads the joined form as one garbled word.
    # Spaced letters + the number as a word is how Indians say them.
    "जीटीए 6": "जी टी ए सिक्स",
    "जीटीए 5": "जी टी ए पाँच",
    "जीटीए 4": "जी टी ए चार",
    "जीटीए": "जी टी ए",
    "पीएस5": "पी एस पाँच",
    "पीएस4": "पी एस चार",
    "पीएस": "पी एस",
    "एक्सबॉक्स": "एक्स बॉक्स",
    "मेटाक्रिटिक": "मेटा क्रिटिक",
    # Names / Hindi words Kokoro mangles.
    "लूसिया": "लुसिया",
    "इंतज़ार": "इन्तजार",
    "रिव्यूज़": "रिव्यूज",
}

# Nukta consonant -> base consonant (see module docstring).
_NUKTA = {"ज़": "ज", "फ़": "फ", "क़": "क", "ख़": "ख", "ग़": "ग"}
# "aw" vowel -> "o" (sign and independent forms).
_AW = {"ॉ": "ो", "ऑ": "ओ"}

# --- Hindi number words -----------------------------------------------------
_ONES = [
    "शून्य", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ",
    "दस", "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह",
    "अठारह", "उन्नीस", "बीस", "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस",
    "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस", "तीस", "इकतीस", "बत्तीस",
    "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस",
    "चालीस", "इकतालीस", "बयालीस", "तैंतालीस", "चौवालीस", "पैंतालीस",
    "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास", "इक्यावन", "बावन",
    "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन", "उनसठ", "साठ",
    "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ", "छियासठ", "सड़सठ", "अड़सठ",
    "उनहत्तर", "सत्तर", "इकहत्तर", "बहत्तर", "तिहत्तर", "चौहत्तर", "पचहत्तर",
    "छिहत्तर", "सतहत्तर", "अठहत्तर", "उनासी", "अस्सी", "इक्यासी", "बयासी",
    "तिरासी", "चौरासी", "पचासी", "छियासी", "सतासी", "अठासी", "नवासी",
    "नब्बे", "इक्यानवे", "बानवे", "तिरानवे", "चौरानवे", "पचानवे", "छियानवे",
    "सत्तानवे", "अट्ठानवे", "निन्यानवे",
]
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# A number token: digits with Indian/Western commas, optional decimal.
# Must not be glued to a Latin token (e.g. "1.5kg" is left alone — the
# unit is handled by latin_fix); Devanagari letters after it are fine
# ("16जीबी", "7,000एमएएच").
_NUM_RE = re.compile(r"(?<![0-9A-Za-z])([0-9][0-9,]*)(?:\.([0-9]+))?"
                     r"(?![0-9A-Za-z]|\.[0-9])")


def _under_1000(n):
    if n < 100:
        return _ONES[n]
    h, r = divmod(n, 100)
    return _ONES[h] + " सौ" + ((" " + _ONES[r]) if r else "")


def num_to_hindi(n):
    """Integer -> Hindi words, Indian grouping (hazar / lakh / crore)."""
    if n == 0:
        return _ONES[0]
    parts = []
    crore, rem = divmod(n, 10_000_000)
    if crore:
        parts.append(_under_1000(crore) + " करोड़")
    lakh, rem = divmod(rem, 100_000)
    if lakh:
        parts.append(_under_1000(lakh) + " लाख")
    thou, rem = divmod(rem, 1000)
    if thou:
        parts.append(_under_1000(thou) + " हजार")
    if rem:
        parts.append(_under_1000(rem))
    return " ".join(parts)


def _num_match_to_words(m):
    try:
        val = int(m.group(1).replace(",", ""))
    except ValueError:
        return m.group(0)
    words = num_to_hindi(val)
    frac = m.group(2)
    if frac:
        words += " दशमलव " + " ".join(_ONES[int(d)] for d in frac)
    # A Devanagari letter glued right after the digits ("16जीबी") needs a
    # space, or the words merge into one garbled token ("सोलहजीबी").
    nxt = m.string[m.end():m.end() + 1]
    if nxt and "\u0900" <= nxt <= "\u097f":
        words += " "
    return words


def fix_numbers(text):
    """Rewrite digits in `text` as Hindi words for clean TTS."""
    if not text:
        return text
    text = text.translate(_DEVANAGARI_DIGITS)
    text = text.replace("₹", " ")  # the number words carry the meaning
    text = _NUM_RE.sub(_num_match_to_words, text)
    text = text.replace("%", " प्रतिशत")
    return re.sub(r" {2,}", " ", text)


def fix_pronunciation(text):
    """Rewrite Devanagari `text` into forms Kokoro pronounces cleanly."""
    if not text:
        return text
    # Dictionary first (longest match first so "जीटीए 6" wins over "जीटीए").
    for src in sorted(PRON_MAP, key=len, reverse=True):
        if src in text:
            text = text.replace(src, PRON_MAP[src])
    # General rules.
    for src, dst in _NUKTA.items():
        text = text.replace(src, dst)
    for src, dst in _AW.items():
        text = text.replace(src, dst)
    text = text.replace("/", " ")
    # Numbers last: digits -> Hindi words ("50,000" -> "पचास हजार").
    text = fix_numbers(text)
    # Tidy up any double spaces the replacements created.
    text = re.sub(r" {2,}", " ", text)
    return text
