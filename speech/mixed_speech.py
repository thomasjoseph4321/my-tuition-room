"""Prepare English + Malayalam text for the Malayalam voice.

The voice drops maths signs and guesses many school words badly, so numbers, signs and
English words are written out in Malayalam letters before synthesis.
"""
from __future__ import annotations

import re

_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()

_WORDS = """
zero സീറോ|one വൺ|two ടു|three ത്രീ|four ഫോർ|five ഫൈവ്|six സിക്സ്|seven സെവൻ|eight എയ്റ്റ്|nine നൈൻ|ten ടെൻ
eleven ഇലവൻ|twelve ട്വെൽവ്|thirteen തേർട്ടീൻ|fourteen ഫോർട്ടീൻ|fifteen ഫിഫ്റ്റീൻ|sixteen സിക്സ്റ്റീൻ|seventeen സെവന്റീൻ|eighteen എയ്റ്റീൻ|nineteen നൈന്റീൻ
twenty ട്വന്റി|thirty തേർട്ടി|forty ഫോർട്ടി|fifty ഫിഫ്റ്റി|sixty സിക്സ്റ്റി|seventy സെവന്റി|eighty എയ്റ്റി|ninety നൈന്റി
hundred ഹണ്ട്രഡ്|thousand തൗസൻഡ്|lakh ലാഖ്|crore ക്രോർ|million മില്യൺ|point പോയിന്റ്|and ആൻഡ്
plus പ്ലസ്|minus മൈനസ്|into ഇൻടു|times ടൈംസ്|divide ഡിവൈഡ്|by ബൈ|equal ഇക്വൽ|equals ഇക്വൽസ്|to ടു|over ഓവർ|than ദാൻ
percent പെർസെന്റ്|percentage പെർസെന്റേജ്|degree ഡിഗ്രി|rupee രൂപി|rupees രൂപീസ്|square സ്ക്വയർ|squared സ്ക്വയേർഡ്|cube ക്യൂബ്|cubed ക്യൂബ്ഡ്|root റൂട്ട്
centimetre സെന്റിമീറ്റർ|millimetre മില്ലിമീറ്റർ|metre മീറ്റർ|meter മീറ്റർ|kilometre കിലോമീറ്റർ|kilogram കിലോഗ്രാം|gram ഗ്രാം|litre ലിറ്റർ|liter ലിറ്റർ|hour ഔവർ|minute മിനിറ്റ്|second സെക്കൻഡ്
congruent കോൺഗ്രുവന്റ്|congruence കോൺഗ്രുവൻസ്|congruency കോൺഗ്രുവൻസി|median മീഡിയൻ|mean മീൻ|mode മോഡ്|range റേഞ്ച്|average ആവറേജ്
decimal ഡെസിമൽ|integer ഇന്റിജർ|bisector ബൈസെക്ടർ|bisect ബൈസെക്ട്|multiple മൾട്ടിപ്പിൾ|multiply മൾട്ടിപ്ലൈ|multiplication മൾട്ടിപ്ലിക്കേഷൻ
quotient ക്വോഷ്യന്റ്|remainder റിമെയിൻഡർ|divisor ഡിവൈസർ|dividend ഡിവിഡൻഡ്|divisible ഡിവിസിബിൾ|division ഡിവിഷൻ|addition അഡിഷൻ|subtraction സബ്ട്രാക്ഷൻ
unknown അൺനോൺ|known നോൺ|least ലീസ്റ്റ്|whole ഹോൾ|both ബോത്ത്|breadth ബ്രെഡ്ത്ത്|length ലെങ്ത്ത്|height ഹൈറ്റ്|width വിഡ്ത്ത്
side സൈഡ്|include ഇൻക്ലൂഡ്|high ഹൈ|highest ഹൈയസ്റ്റ്|higher ഹയർ|low ലോ|lowest ലോവസ്റ്റ്|lower ലോവർ|great ഗ്രേറ്റ്|greater ഗ്രേറ്റർ|greatest ഗ്രേറ്റസ്റ്റ്
algebra ആൾജിബ്ര|algebraic ആൾജിബ്രേയ്ക്|factorisation ഫാക്ടറൈസേഷൻ|factorization ഫാക്ടറൈസേഷൻ|factorise ഫാക്ടറൈസ്|factorize ഫാക്ടറൈസ്
transpose ട്രാൻസ്പോസ്|transposition ട്രാൻസ്പൊസിഷൻ|tile ടൈൽ|obtuse ഒബ്ട്യൂസ്|acute അക്യൂട്ട്|scalene സ്കേലീൻ|isosceles ഐസോസിലീസ്|equilateral ഇക്വിലാറ്ററൽ
tessellation ടെസലേഷൻ|tessellate ടെസലേറ്റ്|hexagon ഹെക്സഗൺ|pentagon പെന്റഗൺ|polygon പോളിഗൺ|quadrilateral ക്വാഡ്രിലാറ്ററൽ|parallelogram പാരലലോഗ്രാം|rhombus റോംബസ്|trapezium ട്രപീസിയം
vertex വെർട്ടെക്സ്|vertices വെർട്ടിസസ്|exponent എക്സ്പോണന്റ്|coefficient കോഎഫിഷ്യന്റ്|constant കോൺസ്റ്റന്റ്|variable വേരിയബിൾ|equation ഇക്വേഷൻ|expression എക്സ്പ്രഷൻ
angle ആംഗിൾ|triangle ട്രയാംഗിൾ|rectangle റെക്ടാംഗിൾ|circle സർക്കിൾ|number നമ്പർ|answer ആൻസർ|example എക്സാമ്പിൾ|question ക്വസ്റ്റ്യൻ|term ടേം
place പ്ലേസ്|measure മെഷർ|measurement മെഷർമെന്റ്|difference ഡിഫറൻസ്|change ചേഞ്ച്|shape ഷേപ്പ്|size സൈസ്|figure ഫിഗർ|line ലൈൻ|arc ആർക്ക്|gap ഗ്യാപ്പ്|overlap ഓവർലാപ്പ്
subtract സബ്ട്രാക്റ്റ്|add ആഡ്|odd ഓഡ്|even ഈവൻ|construct കൺസ്ട്രക്റ്റ്|arrange അറേഞ്ച്|decrease ഡിക്രീസ്|increase ഇൻക്രീസ്|respectively റെസ്പെക്ടീവ്ലി|satisfy സാറ്റിസ്ഫൈ
geometric ജിയോമെട്രിക്|geometry ജിയോമെട്രി|arithmetic അരിത്മെറ്റിക്|transversal ട്രാൻസ്വേഴ്സൽ|perpendicular പെർപെൻഡിക്കുലർ|parallel പാരലൽ|superpose സൂപ്പർപോസ്|superposition സൂപ്പർപൊസിഷൻ
corresponding കറസ്പോണ്ടിങ്|correspond കറസ്പോണ്ട്|correspondence കറസ്പോണ്ടൻസ്|condition കണ്ടീഷൻ|criterion ക്രൈറ്റീരിയൻ|criteria ക്രൈറ്റീരിയ|observation ഒബ്സർവേഷൻ|ascending അസെൻഡിങ്|descending ഡിസെൻഡിങ്
numerator ന്യൂമറേറ്റർ|denominator ഡിനോമിനേറ്റർ|fraction ഫ്രാക്ഷൻ|ratio റേഷ്യോ|proportion പ്രൊപോർഷൻ|inverse ഇൻവേഴ്സ്|reciprocal റെസിപ്രോക്കൽ|composite കോമ്പോസിറ്റ്|prime പ്രൈം
perimeter പെരിമീറ്റർ|area ഏരിയ|volume വോള്യം|circumference സർക്കംഫറൻസ്|radius റേഡിയസ്|diameter ഡയമീറ്റർ|chord കോർഡ്|diagonal ഡയഗണൽ|symmetry സിമട്രി|symmetric സിമട്രിക്|symmetrical സിമട്രിക്കൽ
adjacent അഡ്ജസന്റ്|opposite ഓപ്പോസിറ്റ്|alternate ആൾട്ടർനേറ്റ്|interior ഇന്റീരിയർ|exterior എക്സ്റ്റീരിയർ|complementary കോംപ്ലിമെന്ററി|supplementary സപ്ലിമെന്ററി|vertically വെർട്ടിക്കലി|intersect ഇന്റർസെക്റ്റ്
simplify സിംപ്ലിഫൈ|isolate ഐസലേറ്റ്|evaluate ഇവാല്യുവേറ്റ്|calculate കാൽക്കുലേറ്റ്|estimate എസ്റ്റിമേറ്റ്|approximate അപ്രോക്സിമേറ്റ്|represent റെപ്രസന്റ്|representation റെപ്രസന്റേഷൻ|pictograph പിക്ടോഗ്രാഫ്|frequency ഫ്രീക്വൻസി|outlier ഔട്ട്ലയർ
hypotenuse ഹൈപ്പോട്ടന്യൂസ്|altitude ആൾട്ടിറ്റ്യൂഡ്|protractor പ്രൊട്രാക്ടർ|compass കമ്പസ്|ruler റൂളർ|formula ഫോർമുല|property പ്രോപ്പർട്ടി|theorem തിയറം|inequality ഇൻഇക്വാലിറ്റി|equality ഇക്വാലിറ്റി
unlike അൺലൈക്|like ലൈക്|twice ട്വൈസ്|thrice ത്രൈസ്|half ഹാഫ്|quarter ക്വാർട്ടർ|third തേർഡ്|fourth ഫോർത്ത്|fifth ഫിഫ്ത്ത്|first ഫസ്റ്റ്|sixth സിക്സ്ത്ത്
alone അലോൺ|above എബവ്|below ബിലോ|together ടുഗെദർ|through ത്രൂ|between ബിറ്റ്വീൻ|until അൺടിൽ|leave ലീവ്|become ബിക്കം|how ഹൗ|do ഡു|does ഡസ്|get ഗെറ്റ്|have ഹാവ്|has ഹാസ്|each ഈച്ച്|which വിച്|when വെൻ|them ദെം|their ദെയർ|this ദിസ്|these ദീസ്|us അസ്|being ബീയിങ്|usual യൂഷ്വൽ|also ഓൾസോ|form ഫോം|method മെത്തേഡ്|sum സം|less ലെസ്|more മോർ
interest ഇന്ററസ്റ്റ്|principal പ്രിൻസിപ്പൽ|profit പ്രോഫിറ്റ്|loss ലോസ്|discount ഡിസ്കൗണ്ട്|bracket ബ്രാക്കറ്റ്|digit ഡിജിറ്റ്|unit യൂണിറ്റ്|tenth ടെന്ത്ത്|hundredth ഹണ്ട്രഡ്ത്ത്|thousandth തൗസൻഡ്ത്ത്
photosynthesis ഫോട്ടോസിന്തസിസ്|chlorophyll ക്ലോറോഫിൽ|stomata സ്റ്റൊമാറ്റ|respiration റെസ്പിറേഷൻ|digestion ഡൈജഷൻ|nutrient ന്യൂട്രിയന്റ്|nutrition ന്യൂട്രിഷൻ|autotroph ഓട്ടോട്രോഫ്|heterotroph ഹെറ്ററോട്രോഫ്|parasite പാരസൈറ്റ്|saprotroph സാപ്രോട്രോഫ്
conduction കണ്ടക്ഷൻ|convection കൺവെക്ഷൻ|radiation റേഡിയേഷൻ|conductor കണ്ടക്ടർ|insulator ഇൻസുലേറ്റർ|thermometer തെർമോമീറ്റർ|celsius സെൽഷ്യസ്|acid ആസിഡ്|acidic ആസിഡിക്|alkaline ആൽക്കലൈൻ|litmus ലിറ്റ്മസ്|indicator ഇൻഡിക്കേറ്റർ|neutralisation ന്യൂട്രലൈസേഷൻ|neutralization ന്യൂട്രലൈസേഷൻ
evaporation ഇവാപ്പറേഷൻ|condensation കണ്ടൻസേഷൻ|crystallisation ക്രിസ്റ്റലൈസേഷൻ|crystallization ക്രിസ്റ്റലൈസേഷൻ|galvanisation ഗാൽവനൈസേഷൻ|haemoglobin ഹീമോഗ്ലോബിൻ|hemoglobin ഹീമോഗ്ലോബിൻ|xylem സൈലം|phloem ഫ്ലോയം|transpiration ട്രാൻസ്പിറേഷൻ|excretion എക്സ്ക്രീഷൻ|amoeba അമീബ|oesophagus ഈസോഫഗസ്|intestine ഇന്റെസ്റ്റിൻ|diaphragm ഡയഫ്രം|alveoli ആൽവിയോളൈ|artery ആർട്ടറി|vein വെയിൻ|capillary കാപ്പിലറി
pollination പോളിനേഷൻ|fertilisation ഫെർട്ടിലൈസേഷൻ|fertilization ഫെർട്ടിലൈസേഷൻ|stamen സ്റ്റാമൻ|pistil പിസ്റ്റിൽ|zygote സൈഗോട്ട്|pendulum പെൻഡുലം|oscillation ഓസിലേഷൻ|electromagnet ഇലക്ട്രോമാഗ്നറ്റ്|refraction റിഫ്രാക്ഷൻ|concave കോൺകേവ്|convex കോൺവെക്സ്|prism പ്രിസം|aerobic എയ്റോബിക്|anaerobic അനയ്റോബിക്|carbon കാർബൺ|dioxide ഡയോക്സൈഡ്|oxygen ഓക്സിജൻ|hydrogen ഹൈഡ്രജൻ|nitrogen നൈട്രജൻ
try ട്രൈ|hint ഹിന്റ്|doubt ഡൗട്ട്|revise റിവൈസ്|chapter ചാപ്റ്റർ|teacher ടീച്ചർ|solve സോൾവ്|check ചെക്ക്|shift ഷിഫ്റ്റ്|move മൂവ്|combine കമ്പൈൻ|identify ഐഡന്റിഫൈ|compare കമ്പയർ|explain എക്സ്പ്ലെയിൻ|cover കവർ|exactly എക്സാക്റ്റ്ലി|same സെയിം|right റൈറ്റ്|left ലെഫ്റ്റ്
"""
WORDS = dict(item.strip().split(" ", 1) for item in re.split(r"[|\n]", _WORDS) if item.strip())

_LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", "എ ബി സി ഡി ഇ എഫ് ജി എച്ച് ഐ ജെ കെ എൽ എം എൻ ഒ പി ക്യു ആർ എസ് ടി യു വി ഡബ്ല്യു എക്സ് വൈ സെഡ്".split()))
_UNITS = {"cm": "centimetre", "mm": "millimetre", "km": "kilometre", "m": "metre", "kg": "kilogram", "g": "gram", "l": "litre", "ml": "millilitre", "hr": "hour", "hrs": "hour", "min": "minute", "sec": "second"}
WORDS["millilitre"] = "മില്ലിലിറ്റർ"
_SIGN = {"അ": "", "ആ": "ാ", "ഇ": "ി", "ഈ": "ീ", "ഉ": "ു", "ഊ": "ൂ", "എ": "െ", "ഏ": "േ", "ഐ": "ൈ", "ഒ": "ൊ", "ഓ": "ോ", "ഔ": "ൌ"}
_CHILLU = {"ൻ": "ന", "ർ": "ര", "ൽ": "ല", "ൾ": "ള", "ൺ": "ണ"}


def _lexicon() -> dict:
    try:
        from indic_tiny_tts.textnorm._translit.core import load_lexicon
        return load_lexicon("ml")
    except Exception:
        return {}


def _guess(word: str) -> str:
    from indic_tiny_tts.textnorm._translit.core import translit_word
    return translit_word(word, "ml")


def _is_cons(ch: str) -> bool:
    return "ക" <= ch <= "ഹ"


def attach(stem: str, suffix: str) -> str:
    """Join a Malayalam ending to a word: സൈഡ് + ഉം -> സൈഡും, സീറോ + ന്റെ -> സീറോയുടെ."""
    if not stem or not suffix:
        return stem + suffix
    last = stem[-1]
    if suffix[0] in _SIGN:
        v = _SIGN[suffix[0]]
        rest = suffix[1:]
        if last == "്":
            return stem[:-1] + v + rest
        if last in _CHILLU:
            return stem[:-1] + _CHILLU[last] + v + rest
        if last == "ം":
            return stem[:-1] + "മ" + v + rest
        if _is_cons(last):
            return stem + v + rest
        return stem + "യ" + v + rest
    vowel_end = not (last == "്" or last in _CHILLU or last == "ം" or _is_cons(last))
    if vowel_end:
        for a, b in (("ന്റെ", "യുടെ"), ("നെ", "യെ"), ("ന്", "ക്ക്"), ("നു", "ക്കു"), ("ൽ", "യിൽ"), ("ല", "യില")):
            if suffix.startswith(a):
                return stem + b + suffix[len(a):]
        return stem + suffix
    if last == "ം":
        return stem[:-1] + "മി" + suffix if suffix[0] in "നല" else stem + suffix
    base = stem[:-1] if last == "്" else stem[:-1] + _CHILLU[last] if last in _CHILLU else stem
    if suffix[0] in "നലൽ":
        return base + "ി" + suffix
    if suffix[0] == "യ":
        return base + "ി" + suffix
    return stem + suffix


def _plural(stem: str) -> str:
    last = stem[-1]
    if last == "്":
        prev = stem[-2]
        if prev in "സഷചജ" or stem.endswith("ഞ്ച്"):
            return stem[:-1] + "െസ്"
        return stem + "സ്"
    if last == "ം":
        return stem[:-1] + "ംസ്"
    return stem + "സ്"


def _base(word: str, strict: bool) -> str | None:
    if word in WORDS:
        return WORDS[word]
    return None if strict else _lexicon().get(word)


def _derive(word: str, strict: bool) -> str | None:
    def stems(s: str):
        yield s
        yield s + "e"
        if len(s) > 2 and s[-1] == s[-2]:
            yield s[:-1]
    for end, make in (("ies", lambda b: _plural(b)), ("ied", lambda b: b + "ഡ്")):
        if word.endswith(end) and (b := _base(word[:-3] + "y", strict)):
            return make(b)
    if word.endswith("es") and (b := _base(word[:-2], strict)):
        return _plural(b)
    if word.endswith("s") and not word.endswith("ss") and (b := _base(word[:-1], strict)):
        return _plural(b)
    if word.endswith("ing"):
        for s in stems(word[:-3]):
            if len(s) > 1 and (b := _base(s, strict)):
                return attach(b, "ഇങ്")
    if word.endswith("ed"):
        for s in stems(word[:-2]):
            if len(s) > 1 and (b := _base(s, strict)):
                if b.endswith(("ട്", "ഡ്")):
                    return b[:-1] + "ഡ്" if b.endswith("ഡ്") else b[:-1] + "െഡ്"
                return b + "ഡ്"
    if word.endswith("ly") and (b := _base(word[:-2], strict)):
        return b + "ലി"
    return None


def word(w: str) -> str:
    low = w.lower()
    if len(low) == 1:
        return _LETTERS[low]
    if w.isupper() and len(w) <= 5 and low not in {"NOT", "AND"} and low not in WORDS:
        return " ".join(_LETTERS[c] for c in low)
    if low in WORDS:
        return WORDS[low]
    return _derive(low, True) or _lexicon().get(low) or _derive(low, False) or _guess(low)


def number(n: int) -> str:
    def say(k: int) -> list[str]:
        if k < 20:
            return [_ONES[k]]
        if k < 100:
            return [_TENS[k // 10]] + ([_ONES[k % 10]] if k % 10 else [])
        for size, name in ((10_000_000, "crore"), (100_000, "lakh"), (1000, "thousand"), (100, "hundred")):
            if k >= size:
                rest = k % size
                return say(k // size) + [name] + ((["and"] if rest and rest < 100 else []) + say(rest) if rest else [])
        return []
    return " ".join(WORDS[w] for w in say(n))


def _num(s: str) -> str:
    s = s.replace(",", "")
    whole, _, frac = s.partition(".")
    if len(whole) > 9 or (len(whole) > 1 and whole[0] == "0"):
        out = " ".join(WORDS[_ONES[int(d)]] for d in whole)
    else:
        out = number(int(whole))
    if frac:
        out += " " + WORDS["point"] + " " + " ".join(WORDS[_ONES[int(d)]] for d in frac)
    return out


def _say(words: str) -> str:
    return " " + " ".join(word(w) for w in words.split()) + " "


_N = r"\d+(?:,\d{2,3})*(?:\.\d+)?"
_ML = r"[\u0d00-\u0d7f]"


def speakable(text: str) -> str:
    t = text.replace("−", "-").replace("–", "-").replace("—", ", ").replace("’", "'").replace("\u200c", "").replace("\u200d", "")
    t = t.replace("**", "").replace("`", "")
    # Protect Malayalam endings from the minus rules.
    t = re.sub(rf"(?<=[A-Za-z0-9)°%])\s?-?\s?(?={_ML})", lambda m: "\x01" if "-" in m.group(0) or not m.group(0) else m.group(0), t)
    t = re.sub(r"\b((?:[A-Z]\.){2,})", lambda m: m.group(1).replace(".", ""), t)
    t = re.sub(r"(?:₹|Rs\.?)\s*(" + _N + ")", r"\1 rupees", t)
    t = re.sub(r"(\d)\s*°\s*C\b", r"\1 degree celsius", t)
    t = re.sub(r"\s*°", " degree ", t)
    t = re.sub(r"\s*%", " percent ", t)
    t = re.sub(r"(?<=\d)\s*(sq\.?\s*)?(cm|mm|km|kg|ml|hrs|hr|min|sec|m|g|l)\b(?!\s*[=+×÷*/-])",
               lambda m: (" square " if m.group(1) else " ") + _UNITS[m.group(2)], t)
    t = re.sub(r"\b(cm|mm|km|kg)\b", lambda m: _UNITS[m.group(1)], t)
    t = t.replace("²", " squared ").replace("³", " cubed ").replace("√", " square root of ").replace("π", " പൈ ").replace("∠", " angle ").replace("△", " triangle ")
    t = re.sub(r"\^\s*2\b", " squared ", t)
    t = re.sub(r"\^\s*3\b", " cubed ", t)
    t = re.sub(r"\s*\^\s*", " to the power ", t)
    t = re.sub(r"\s*≅\s*", " is congruent to ", t)
    t = re.sub(r"\s*(?:->|→|=>|⇒)\s*", ", ", t)
    t = re.sub(r"\s*≠\s*", " is not equal to ", t)
    t = re.sub(r"\s*≈\s*", " is approximately equal to ", t)
    t = re.sub(r"\s*≥\s*", " is greater than or equal to ", t)
    t = re.sub(r"\s*≤\s*", " is less than or equal to ", t)
    t = re.sub(r"(?<=[\w)])\s*>\s*(?=[\w(\-])", " is greater than ", t)
    t = re.sub(r"(?<=[\w)])\s*<\s*(?=[\w(\-])", " is less than ", t)
    t = re.sub(r"(?<=[\d)])\s*[xX*]\s*(?=[\d(])", " × ", t)
    t = re.sub(r"(?<=\b[a-z])\s+\*\s+", " × ", t)
    t = re.sub(r"(?<=\d)\s*\(", " × (", t)
    t = re.sub(r"\)\s*\(", ") × (", t)
    t = t.replace("×", " into ").replace("÷", " divided by ").replace("&", " and ")
    t = re.sub(r"\s*\+\s*", " plus ", t)
    t = re.sub(r"\s*=\s*", " equals ", t)
    t = re.sub(r"(?<=[\d)])\s*/\s*(?=[\d(])|(?<=\b[a-z])\s*/\s*(?=[\d(]|[a-z]\b)|(?<=\d)\s*/\s*(?=[a-z]\b)", " by ", t)
    t = re.sub(r"(?<=[A-Za-z])/(?=[A-Za-z])", " ", t)
    # Minus between operands, then a negative sign.
    t = re.sub(r"(?<=[\d)])\s*-\s*(?=[\d(]|[a-z]\b)|(?<=\b[a-z])\s*-\s*(?=[\d(]|[a-z]\b)|(?<=\d[a-z])\s*-\s*(?=[\d(]|[a-z]\b)", " minus ", t)
    t = re.sub(r"(?<![A-Za-z\d)])-(?=\s?\d|[a-z]\b)", " minus ", t)
    t = re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", " ", t)
    t = re.sub(r"\b(\d+)(st|nd|rd|th)\b", lambda m: {"1": "first", "2": "second", "3": "third", "4": "fourth", "5": "fifth", "6": "sixth", "10": "tenth"}.get(m.group(1), m.group(1)), t)
    t = re.sub(r"(\d+):(\d+)", r"\1 is to \2", t)
    t = re.sub(r"(\d)([a-z]{1,2})\b", lambda m: m.group(1) + " " + " ".join(m.group(2).upper()), t)
    t = re.sub(r"(?<=[A-Za-z])(\d)", r" \1", t)
    t = re.sub(r"([A-Za-z])'s\b", r"\1s", t)
    t = t.replace("(", " ").replace(")", " ").replace("[", " ").replace("]", " ").replace("'", " ").replace('"', " ")
    t = re.sub(_N, lambda m: " " + _num(m.group(0)), t)
    t = re.sub(r"[A-Za-z]+", lambda m: word(m.group(0)), t)
    t = re.sub(rf"({_ML}+)\s*\x01({_ML}+)", lambda m: attach(m.group(1), m.group(2)), t)
    t = t.replace("\x01", " ").replace("*", " ").replace("_", " ")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+([,.?!;:])", r"\1", t)
    return t.strip()
