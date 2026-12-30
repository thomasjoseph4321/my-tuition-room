"""English + Malayalam teaching: lessons stay in English inside and are retold on the way out."""
from __future__ import annotations

import hashlib
import logging
import re
import threading
from typing import Callable

from . import db
from .config import LLM_MODEL

log = logging.getLogger("tuition")

CODE = "ml-en"
VERSION = "3"
_ML = re.compile(r"[\u0d00-\u0d7f]")

# Fixed classroom phrases, so they are instant and always worded well.
FIXED = {
    "No problem, let us go through it again slowly.": "സാരമില്ല, നമുക്ക് ഒന്നുകൂടി പതുക്കെ നോക്കാം.",
    "That is all right. Let me try another way.": "കുഴപ്പമില്ല, ഞാൻ വേറൊരു രീതിയിൽ പറഞ്ഞു തരാം.",
    "That is all right.": "കുഴപ്പമില്ല.",
    "Here is a hint.": "ഇതാ ഒരു hint.",
    "Take your time. Let us look at it once more.": "സമയമെടുത്തോളൂ. നമുക്ക് ഒരിക്കൽ കൂടി നോക്കാം.",
    "Now try this.": "ഇനി ഇത് try ചെയ്തു നോക്കൂ.",
    "All right, let us move on.": "ശരി, നമുക്ക് മുന്നോട്ട് പോകാം.",
    "All right.": "ശരി.",
    "Let us move on.": "നമുക്ക് മുന്നോട്ട് പോകാം.",
    "Good try.": "നല്ല ശ്രമം.",
    "Let us go on to the next idea.": "നമുക്ക് അടുത്ത ഭാഗത്തേക്ക് പോകാം.",
    "Well done!": "മിടുക്ക്!",
    "Not quite.": "അത് ശരിയായില്ല.",
    "Try once more.": "ഒന്നുകൂടി try ചെയ്യൂ.",
    "I am not sure I heard that clearly.": "എനിക്ക് അത് വ്യക്തമായി കിട്ടിയില്ല.",
    "Let us go back to the question.": "നമുക്ക് question-ലേക്ക് തിരിച്ചു പോകാം.",
    "Let us begin.": "നമുക്ക് തുടങ്ങാം.",
    "Sorry, I could not check that just now. Please say your answer again.": "ക്ഷമിക്കണം, ഇപ്പോൾ എനിക്ക് അത് check ചെയ്യാൻ പറ്റിയില്ല. Answer ഒന്നുകൂടി പറയാമോ?",
    "Sorry, I did not quite catch that. Could you ask your question again in other words?": "ക്ഷമിക്കണം, എനിക്ക് അത് ശരിക്കും മനസ്സിലായില്ല. വേറൊരു രീതിയിൽ ഒന്നുകൂടി ചോദിക്കാമോ?",
    "I could not answer that just now. Please ask again.": "ഇപ്പോൾ എനിക്ക് answer ചെയ്യാൻ പറ്റിയില്ല. ഒന്നുകൂടി ചോദിക്കാമോ?",
    "Let me say the main idea again.": "പ്രധാന കാര്യം ഞാൻ ഒന്നുകൂടി പറയാം.",
    "Do the same operation on both sides until the variable is alone.": "Variable മാത്രം ബാക്കിയാകുന്നതുവരെ രണ്ട് sides-ലും ഒരേ operation ചെയ്യൂ.",
    "Call the number x, write an equation, and solve it.": "ആ number-നെ x എന്ന് എടുത്ത് ഒരു equation എഴുതി solve ചെയ്യൂ.",
    "The product of the HCF and LCM equals the product of the two numbers.": "HCF-ന്റെയും LCM-ന്റെയും product, ആ രണ്ട് numbers-ന്റെ product-ന് equal ആണ്.",
    "Use the same steps as in my example, one at a time.": "എന്റെ example-ലെ അതേ steps ഓരോന്നായി ചെയ്തു നോക്കൂ.",
    "Think back to the rule I just explained.": "ഞാൻ ഇപ്പോൾ പറഞ്ഞ rule ഒന്ന് ഓർത്തു നോക്കൂ.",
    "We have presented every required idea in this chapter for now. Next we can recap, try a mixed quiz, and note what still needs revision.":
        "ഈ chapter-ലെ പ്രധാന കാര്യങ്ങളെല്ലാം നമ്മൾ പഠിച്ചു കഴിഞ്ഞു. ഇനി നമുക്ക് ഒന്ന് revise ചെയ്യാം.",
}
_FIXED_RE = re.compile("|".join(re.escape(k) for k in sorted(FIXED, key=len, reverse=True)))

_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()
_recent: dict[str, str] = {}  # English -> mixed, for this process

Call = Callable[[str, str], str]  # (prompt name, user text) -> text


def has_malayalam(text: str) -> bool:
    return bool(_ML.search(text or ""))


def _key(text: str) -> str:
    return "mixed:" + hashlib.sha256(f"{VERSION}|{LLM_MODEL}|{text}".encode()).hexdigest()[:32]


def _remember(en: str, out: str) -> str:
    if len(_recent) > 400:
        _recent.pop(next(iter(_recent)))
    _recent[en] = out
    return out


def cached(text: str) -> str | None:
    text = text.strip()
    hit = _recent.get(text) or db.get_setting(_key(text))
    return _remember(text, hit) if hit else None


def _norm(text: str) -> str:
    text = text.replace("−", "-").replace("–", "-")
    text = re.sub(r"(?<=[\d)])\s+[xX*]\s+(?=[\d(\-])", " × ", text)
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)


def _numbers(text: str) -> set[str]:
    return {n.rstrip("0").rstrip(".") if "." in n else n for n in re.findall(r"\d+(?:\.\d+)?", _norm(text))}


def _negatives(text: str) -> set[str]:
    return set(re.findall(r"(?<![\w).])-\s?(\d+(?:\.\d+)?)", _norm(text)))


def _formulas(text: str) -> list[str]:
    """Calculations such as 3x+7=22, without spaces."""
    term = r"\(?-?(?:\d+(?:\.\d+)?(?:[a-z](?![a-z]))?|[a-z](?![a-z]))(?:\(\d+\))?\)?"
    found = re.findall(rf"(?<![A-Za-z\d.]){term}(?:\s*[=+\-×÷]\s*{term})+", _norm(text))
    return [re.sub(r"\s+", "", f) for f in found if re.search(r"\d", f)]


def _needs_model(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]{3,}", text)) and not has_malayalam(text)


def _garbled(out: str) -> bool:
    # Latin letters glued after Malayalam ones, or letters of some other script.
    return bool(re.search(r"[\u0d00-\u0d7f][A-Za-z]|[\u0370-\u0cff\u0d80-\u1fff\u3000-\uffff]", out))


def acceptable(en: str, out: str) -> bool:
    if not out or not has_malayalam(out):
        return False
    if not _numbers(en) <= _numbers(out):
        return False
    if not _negatives(en) <= _negatives(out):
        return False
    flat = re.sub(r"\s+", "", _norm(out))
    if any(f not in flat for f in _formulas(en)):
        return False
    # Letters of an equation or a figure must survive.
    for sym in set(re.findall(r"\b[A-Z]{2,4}\b", en)) | set(re.findall(r"(?<![A-Za-z])([xyz])(?![A-Za-z])", _norm(en))):
        if sym not in out:
            return False
    return 0.4 * len(en) <= len(out) <= 3 * len(en) + 40


def translate(text: str, call: Call, store: bool = True) -> str:
    """One passage in mixed form. Falls back to English when the retelling is unsafe."""
    text = text.strip()
    if text in FIXED:
        return FIXED[text]
    if not _needs_model(text):
        return text
    hit = cached(text)
    if hit:
        return hit
    key = _key(text)
    with _guard:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:
        hit = cached(text)
        if hit:
            return hit
        note, rough = "", ""
        for _ in range(2):
            try:
                out = re.sub(r"\s+", " ", call("mixed", f"English: {_norm(text)}{note}")).strip()
            except Exception as exc:
                log.warning("Mixed translation failed: %s", exc)
                break
            out = re.sub(r"^(?:Output|Malayalam)\s*:\s*", "", out).replace("*", "")
            if out and not has_malayalam(out) and len(text.split()) <= 4:
                break  # A bare term such as "Right angle" can stay in English.
            out = re.sub(r"(?<=[A-Za-z])(?=[\u0d00-\u0d7f])", "-", out)
            if "?" not in text:
                out = re.sub(r"(?<=[.!])\s+[^.!?]{0,40}\?$", "", out)
            if acceptable(text, out) and _garbled(out):
                rough = out
                note = "\n(Write each word fully in Malayalam letters or fully in English letters.)"
                continue
            if acceptable(text, out):
                if store:
                    db.set_setting(key, out)
                return _remember(text, out)
            log.warning("Mixed translation rejected: %s", out[:200])
            note = "\n(Keep every number, formula and letter exactly as written above.)"
    with _guard:
        _locks.pop(key, None)
    return _remember(text, rough) if rough else text


def seed(en: str, out: str) -> None:
    """Keep a retelling that came with the answer, if it passes the usual checks."""
    en, out = en.strip(), re.sub(r"(?<=[A-Za-z])(?=[\u0d00-\u0d7f])", "-", out.strip())
    if en and acceptable(en, out) and not _garbled(out):
        _remember(en, out)


def _piece(text: str, call: Call, store: bool) -> str:
    text = text.strip()
    if not text:
        return ""
    if text == "For your question:":
        return "നിന്റെ question-ന്:"
    if text == "The answer is:":
        return "ശരിയായ answer ഇതാണ്:"
    m = re.fullmatch(r"The answer is: (.+)", text, re.S)
    if m:
        ans = m.group(1).strip()
        bare = ans.rstrip(".")
        if not _needs_model(bare):
            return f"ശരിയായ answer {bare} ആണ്."
        return f"ശരിയായ answer ഇതാണ്: {translate(ans, call, store)}"
    m = re.fullmatch(r"For your question: (.+)", text, re.S)
    if m:
        return f"നിന്റെ question-ന്: {translate(m.group(1), call, store)}"
    m = re.match(r"(?:(?:very |really )?(?:good|great|nice|excellent|perfect|correct|exactly|right|spot on|well done|awesome|fantastic|wonderful|brilliant|superb|amazing|that'?s (?:right|correct|it|exactly right)|you got it|you'?re right|absolutely)(?: job| work| try| going| effort| one)?)(?:[,!] ?(?:[A-Z][a-z]+)?)![ ]*", text, re.I)
    if m:
        return f"മിടുക്ക്! {_piece(text[m.end():], call, store)}".strip()
    m = re.fullmatch(r"(.+?) is correct\.", text)
    if m and not _needs_model(m.group(1)):
        return f"{m.group(1)} ശരിയാണ്."
    m = re.fullmatch(r"Hello (.+?)\. Today we'll explore (.+?)\. I'll lead the class.*", text)
    if m:
        return f"ഹലോ {m.group(1)}. ഇന്ന് നമ്മൾ {m.group(2)} എന്ന chapter ആണ് പഠിക്കുന്നത്. Answer പറയാനോ doubt ചോദിക്കാനോ എപ്പോൾ വേണമെങ്കിലും എന്നെ നിർത്താം."
    return translate(text, call, store)


def render(text: str, call: Call, known: list[str] | None = None, store: bool = True) -> str:
    """Retell a whole teacher turn, reusing fixed phrases and passages already translated."""
    text = (text or "").strip()
    if not text or has_malayalam(text):
        return text
    # Cut out passages we know, longest first.
    spans: list[tuple[int, int, str]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e, _ in spans)

    cands = [k.strip() for k in (known or []) if k and k.strip()] + [k for k in _recent if len(k) > 25]
    for k in sorted(set(cands), key=len, reverse=True):
        i = text.find(k)
        if i >= 0 and free(i, i + len(k)):
            spans.append((i, i + len(k), k))
    for m in _FIXED_RE.finditer(text):
        if free(m.start(), m.end()):
            spans.append((m.start(), m.end(), m.group(0)))
    out, pos = [], 0
    for s, e, k in sorted(spans):
        out.append(_piece(text[pos:s], call, store))
        out.append(translate(k, call, store))
        pos = e
    out.append(_piece(text[pos:], call, store))
    return " ".join(o for o in out if o)


_MANGLISH = re.compile(
    r"\b(aanu|aann|aano|alle|alla|illa|illaa|entha|enthaa|enthu|enthanu|enthaanu|ethra|ethraya|engane|engana|engine aanu|enthina|enthukondu|"
    r"enikku|enikk|njan|njaan|nammal|athu|ithu|athe|sheri|shari|sheriyaanu|ariyilla|ariyila|ariyula|manassilayilla|manasilayilla|manassilayi|"
    r"parayamo|onukuri|onnukuri|onnukoori|parayu|paranju|paranj|tharu|tharamo|tharaamo|onnukoodi|onnu koodi|veendum|kitti|kittum|aakum|aavum|cheyyu|cheyyanam|cheyyuka|cheyyum|"
    r"randum|randu|moonnu|moonu|naalu|anchu|aaru|ezhu|ettu|onpathu|pathu|onnu|kootti|koottuka|kurakku|gunichu|harichu|samsarikku|samsarikkoo|"
    r"aano|aayirunnu|alle|allelo|aayalo|aakumo|aavumo|aayalo|ennanu|ennano|enthaanu|enthan|enthaanu|enthaayirunnu|enthinaanu|enthina|ethraya|ethrayaanu|ethrayanu|enganeya|enganeyanu|evide|eppo|eppol|aarannu|ethaanu|etha|"
    r"eniku|enik|njangal|namukku|namuk|nammalude|ente|ningal|ningalkku|athe|athaa|ithaa|athinu|ithinu|athinte|ithinte|athil|ithil|avide|ivide|ippo|ippol|pinne|appo|appol|koodi|kudi|"
    r"ariyillaa|ariyula|ariyoola|ariyillaa|pattilla|pattula|pattum|manassilaayilla|manasilaayilla|mansilayilla|manassilayille|manassilayi|manasilayi|manassilaayi|"
    r"para|parayamo|parayoo|parayuka|paranjutharu|tharu|thannu|thaa|cheyyamo|cheyyam|cheyyu|cheythu|cheyyan|cheyth|aakku|aakkanam|aakki|koottanam|koottu|kurakkanam|gunikku|gunikkanam|harikku|harikkanam|"
    r"pathinonnu|panthrandu|irupathu|muppathu|nooru|ellam|ellaam|onnum|randinum|oru|valuthu|cheruthu|koode|kuravu|koothal|kooduthal|aduthathu|adutha|pokam|pokaam|nokkam|sheriyano|sheriyalla|"
    r"malayalathil|malayalaththil|thudaru|thudaroo|mathi|kollam|venda|venam|undu|undo|aayirikkum|ennu|ennanu)\b", re.I)


def needs_english(text: str) -> bool:
    return has_malayalam(text) or bool(_MANGLISH.search(text))


# Common replies, recognised without the model.
_LEAD = r"(?:(?:എനിക്ക്|ഇത്|അത്|ഇപ്പോൾ|ഇപ്പോ|ശരി|ഓക്കേ|ok|okay|sorry|teacher|enikku|eniku|ithu|athu|ippo|sheri|sir|miss|madam)[ ,]*)*"
_TAIL = r"(?:[ ,]*(?:teacher|ടീച്ചർ|sir|സാർ|miss|madam|please))*"
_QUICK = [
    ("I don't understand", r"(?:ഒന്നും |onnum )?(?:മനസ്സ?ി?ലാ(?:യില്ല|കുന്നില്ല|വുന്നില്ല|യിട്ടില്ല|വണില്ല)|മനസിലായില്ല|മനസ്സിലായില്ലാ|പിടികിട്ടിയില്ല|പിടി കിട്ടിയില്ല|കിട്ടിയില്ല|manas+i?l+a+y?i?l+a+|manas+il+a+(?:k|v)?u?n+il+a+|pidi ?kit+i?y?il+a+)"),
    ("I don't know", r"(?:ഒന്നും |onnum )?(?:അറിയില്ല|അറിയൂല|അറിയില്ലാ|അറിഞ്ഞൂടാ|പറ്റില്ല|പറ്റൂല|ariyil+a+|ariy[ou]+l+a+|pat+il+a+|pat+[ou]+l+a+)"),
    ("Please repeat", r"(?:ഒന്ന് ?കൂടി|ഒന്നുകൂടി|വീണ്ടും|ഇനിയും|onnu ?k[ou]+di|v[ei]+ndum) ?(?:പറയൂ|പറയു|പറയാമോ|പറ|പറയണം|പറഞ്ഞു തരാമോ|പറഞ്ഞുതരാമോ|para|parayu+|parayamo|parayamo+|paranj?u ?thar(?:u|amo)|repeat(?: cheyyu| ചെയ്യൂ)?)|(?:repeat|റിപ്പീറ്റ്) ?(?:ചെയ്യൂ|ചെയ്യാമോ|cheyyu|cheyyamo)"),
    ("Give me a hint", r"(?:ഒരു |oru )?(?:hint|ഹിന്റ്|സൂചന) ?(?:തരാമോ|തരൂ|തരു|താ|വേണം|thar(?:u|amo)|thaa|venam)"),
    ("Tell me the answer", r"(?:answer|ഉത്തരം|ആൻസർ) ?(?:പറയൂ|പറയു|പറയാമോ|പറ|തരൂ|para|parayu+|parayamo|tharu)"),
    ("Okay, understood", r"(?:മനസ്സ?ി?ലായി|manas+i?l+a+yi|ശരി|sheri|ശരിയാണ്|ഓക്കേ)"),
    ("Next", r"(?:അടുത്തത്|അടുത്തതിലേക്ക് പോകാം|അടുത്തതിലേക്ക്|തുടരൂ|തുടരാം|aduthathu|thudaru+|next ?(?:പോകാം|pokam|pokaam))"),
]
_ML_NUM = {"പൂജ്യം": 0, "ഒന്ന്": 1, "രണ്ട്": 2, "മൂന്ന്": 3, "നാല്": 4, "അഞ്ച്": 5, "ആറ്": 6, "ഏഴ്": 7, "എട്ട്": 8, "ഒമ്പത്": 9, "പത്ത്": 10,
           "onnu": 1, "randu": 2, "moonnu": 3, "moonu": 3, "naalu": 4, "anchu": 5, "aaru": 6, "ezhu": 7, "ettu": 8, "onpathu": 9, "pathu": 10}


def _quick(text: str) -> str | None:
    t = text.strip().lower().strip(" .!?,")
    for out, pat in _QUICK:
        if re.fullmatch(_LEAD + f"(?:{pat})" + _TAIL, t):
            return out
    m = re.fullmatch(r"(?:(?:answer|ഉത്തരം|ആൻസർ|അത്|athu)\s+)?(?:([a-z])\s*(?:=\s*)?)?(-?\d+(?:\.\d+)?(?:/\d+)?|[\u0d00-\u0d7f]+|[a-z]+)\s*-?\s*(?:ആണ്|ആകും|ആയിരിക്കും|ആണോ|ആകുമോ|aanu|aano|aakum|aakumo|aayirikkum|ആണ് എന്ന് തോന്നുന്നു)?", t)
    if m:
        var, val = m.groups()
        val = str(_ML_NUM[val]) if val in _ML_NUM else val
        if re.match(r"-?\d", val):
            return f"{var} = {val}" if var else val
    return None


def _canonical(out: str) -> str:
    """Put common requests in the form the classroom recognises."""
    t = out.lower().replace("’", "'").strip(" .!?")
    n = len(t.split())
    if n > 12:
        return out
    if re.search(r"\b(?:hint|clue)\b", t) and not re.search(r"\d", t):
        return "Give me a hint"
    if re.fullmatch(r"(?:please |can you |could you |will you |just )*(?:tell|say|give|show)(?: me| us)? (?:the |what the )?(?:correct |right |real )?answer(?: is)?(?: please)?", t):
        return "Tell me the answer"
    if re.fullmatch(r"(?:please |can you |could you |will you )*(?:say|tell|repeat|ask)(?: it| that| this| me)*(?: it| that)? (?:again|once more|one more time)(?: please)?", t):
        return "Please repeat"
    if re.search(r"\b(?:let'?s|let us|can we|shall we|go|move)\b.*\bnext\b|^(?:let'?s|let us) (?:continue|go on|proceed|move on)", t) and not re.search(r"\d", t):
        return "Next"
    if re.search(r"\bi (?:can'?t|cannot|am unable to|am not able to|won'?t be able to) (?:do|solve|answer|find)(?: it| this| that| the answer)?$|\bi (?:don'?t|do not) know(?: it| this| that| the answer)?$", t):
        return "I don't know"
    m = re.fullmatch(r"(?:is it|will it be|could it be|would it be|can it be|maybe|i think(?: it is| it's)?|it will be|it would be|it must be|the answer will be|the answer is|answer is|it is|it's)\s+(-?\d+(?:\.\d+)?(?:/\d+)?)", t)
    if m:
        return m.group(1)
    return out


def to_english(text: str, call: Call) -> str:
    if not needs_english(text):
        return text
    quick = _quick(text)
    if quick:
        return quick
    try:
        # The question is withheld: seeing it tempts the model to correct the child's answer.
        out = call("to_english", f"Child's reply: {text[:600]}").strip()
    except Exception as exc:
        log.warning("Could not translate the reply: %s", exc)
        return text
    if not out:
        return text
    given = _numbers(text)
    if not given <= _numbers(out):
        log.warning("Reply translation changed a number: %s -> %s", text, out)
        nums = re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", _norm(text))
        if len(given) == 1 and len(text.split()) <= 5:
            return nums[0]
        return text
    return _canonical(out)


def recent() -> list[str]:
    return list(_recent.values())[-12:]


def switch_request(text: str) -> str | None:
    """'explain in malayalam', 'speak english', 'ഇംഗ്ലീഷിൽ പറയൂ'."""
    t = text.lower().strip()
    if len(t.split()) > 14 or re.search(r"\b(?:not|don'?t|no|never|cannot|can'?t)\s+(?:\w+\s+){0,2}(?:malayalam|english)|\b(?:understand|know)\s+(?:malayalam|english)|(?:മലയാളം|ഇംഗ്ലീഷ്|ഇംഗ്ലീഷില്‍)\s*(?:വേണ്ട|അറിയില്ല|മനസ്സിലാ)", t):
        return None
    verb = r"(?:explain|say|tell|speak|talk|teach|repeat|answer|reply|switch|change|translate|continue|use|want|need|prefer)"
    for code, word, native in ((CODE, r"malayal(?:am|ath+il|aththil)", r"മലയാള(?:ം|ത്തിൽ|ത്തില്‍)"), ("en", r"english(?:il)?", r"ഇംഗ്ലീഷ്|ഇംഗ്ലീഷിൽ|ഇംഗ്ലീഷില്‍")):
        if re.fullmatch(rf"(?:in |only )?{word}(?: please| only| il)?[ .!?]*", t) or re.fullmatch(rf"(?:{native})[ .!?]*", t):
            return code
        if re.search(rf"\b{verb}\b.*\b(?:in|into|to)\s+(?:english and |only )?{word}\b|\b(?:speak|talk|use|want|prefer)\s+(?:only )?{word}\b|\b{word}\s+(?:il\s+)?(?:parayu|parayamo|para|samsarikku|samsarikkoo|venam|please)\b", t):
            return code
        if re.search(rf"(?:{native})\s*(?:പറ|സംസാരി|വിശദീകരി|പഠിപ്പി|മതി|വേണം|മാറ്റ|explain|ഒന്ന്|ഒന്നുകൂടി)", t):
            return code
    return None
