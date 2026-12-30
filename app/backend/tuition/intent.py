"""Recognise when a child asks for help, in the informal English children and speech recognition produce."""
from __future__ import annotations

import difflib
import re

_CANON = {
    "understand": ("understand", "understood", "understanding", "understan", "undertand", "understnd", "undestand", "anderstand", "understud"),
    "explain": ("explain", "explian", "explan", "explane", "explian", "exlpain", "explaining", "explained", "explanation", "explnation"),
    "repeat": ("repeat", "reapeat", "repet", "repat", "repeet", "repit", "repete", "repate"),
    "again": ("again", "agian", "agin", "agane", "aagin"),
    "confused": ("confused", "confusing", "confusion", "confuse", "confussed", "confus"),
    "please": ("please", "pls", "plz", "plss", "pleas", "plese", "plez", "pls"),
}
_EXACT = {w: k for k, ws in _CANON.items() for w in ws}
_KEEP = {"replace", "report", "repair", "represent", "against", "gain", "confined", "place", "places", "phase", "express",
         "expression", "example", "examples", "expand", "plain", "plane", "under", "standing", "explore", "remain", "repeat"}


def _fix(word: str) -> str:
    if word in _EXACT:
        return _EXACT[word]
    if len(word) < 5 or word in _KEEP:
        return word
    for canon, cutoff in (("understand", 0.72), ("explain", 0.78), ("confused", 0.8)):
        if difflib.get_close_matches(word, _CANON[canon], 1, cutoff):
            return canon
    if word[0] == "r" and len(word) <= 8 and difflib.get_close_matches(word, _CANON["repeat"], 1, 0.8):
        return "repeat"
    return word


def normalise(text: str) -> str:
    t = text.lower().replace("’", "'").replace("`", "'")
    t = re.sub(r"\bunder\s+(st|s)(and|ood|tood|tand)", r"underst\2", t)
    t = re.sub(r"\b(i'?m|im|iam)\b", "i am", t)
    t = re.sub(r"\b(don'?t|dnt|dont|do nt)\b", "do not", t)
    t = re.sub(r"\b(didn'?t|dident|didint|did nt)\b", "did not", t)
    t = re.sub(r"\b(doesn'?t)\b", "does not", t)
    t = re.sub(r"\b(can'?t|cannot|cant|cannt|couldn'?t|couldnt|could not|unable to|not able to|wasn'?t able to)\b", "cannot", t)
    t = re.sub(r"\b(isn'?t|wasn'?t|aren'?t|haven'?t|hasn'?t|won'?t)\b", "not", t)
    t = re.sub(r"\b(u|yu)\b", "you", t)
    t = re.sub(r"\b(wat|wht|whta)\b", "what", t)
    t = re.sub(r"\b(nt|ntt|knot)\b", "not", t)
    t = re.sub(r"\b(no|nt)t?\s*(?=under)", "not ", t)
    t = re.sub(r"\b(not|dont)(?=under)", "not ", t)
    t = re.sub(r"\b(one|1|on)\s*more\s*(time|tym|times)\b|\bonce\s*more\b|\bone\s*more\s*tym\b", "oncemore", t)
    t = re.sub(r"\b(once|ones|1)\s+(again|more)\b", "again", t)
    t = re.sub(r"\b(onemore|oncemore)\s*(time)?\b", "oncemore", t)
    t = re.sub(r"[^a-z0-9'\u0900-\u0d7f]+", " ", t)
    return " ".join(_fix(w) for w in t.split())


_SOFT = r"(?:(?:really|fully|properly|clearly|quite|completely|totally|even|well|very|so|too|much|still|yet|at all|able to|getting|get|got|being|been|be|have|having|that|all|any|anything|nothing|it|this|the|am|is|are|was|i|me|to|do|did|a|bit|little|going|going to)\s+)*"
_NEG = r"(?:not|cannot|never|no|hardly|unable)"

_LOST = [
    rf"\b{_NEG}\s+{_SOFT}understand\b",
    rf"\bunderstand\s+(?:illa|alla|nahi|nahin|not|nothing|zero)\b",
    r"\b(?:hard|difficult|tough|unable|fail|failed|failing|struggling|struggle)\s+(?:for me\s+)?to\s+(?:understand|follow|get it)\b",
    r"\bconfused\b",
    r"\b(?:not|no)\s+(?:(?:very|so|fully|that|really|at all|quite|much|still|yet|too)\s+)*(?:clear|clarity|cleared)\b",
    r"\bunclear\b",
    r"\b(?:i|we)\s+(?:(?:am|do|did|have|really|still|just|even)\s+)*(?:not|cannot)\s+(?:(?:really|still|even|quite|fully|properly)\s+)*(?:get|getting|got|follow|following|catch|catching|caught|grasp|grasping|grasped|follow)(?:\s+(?:it|this|that|anything|any thing|what|the|your|you|properly|clearly|fully|at all|well|still|yet|nothing|a thing|a word)\b|\s*$)",
    r"^(?:not|cannot|did not|do not)\s+(?:get|getting|got|catch|caught)(?:\s+(?:it|this|that|anything))?(?:\s+(?:properly|clearly|at all|still|yet))*$",
    r"\b(?:i am|i feel|i got|i'm|totally|completely|so|bit|little)\s+(?:(?:so|totally|completely|a bit|bit|little|a little|really|very)\s+)*lost\b",
    r"\b(?:does not|do not|did not|not|cannot)\s+(?:(?:really|even)\s+)?mak(?:e|ing)\s+(?:any\s+)?sense\b|\bmakes no sense\b|\bno sense\b",
    r"\b(?:it is|its|it's|this is|that is|this|it|too|very|so|really)\s+(?:(?:too|very|so|really|little|bit|a bit|a little)\s+)*(?:hard|difficult|tough|complicated|complex|tricky)(?:\s+(?:for me|to understand|topic|lesson|chapter|concept|part|please|teacher|sir|madam))*\s*$",
    r"\b(?:too|very|so) (?:hard|difficult|tough|complicated|complex) for me\b",
    r"\b(?:i am|i feel|feeling|getting|got|i got)\s+(?:(?:so|totally|completely|really|a bit)\s+)*(?:stuck|blank)\b|\b(?:brain|mind|head)\s+(?:is\s+)?(?:stuck|blank|stopped|not working)\b|\bover my head\b|\b(?:went|going|goes) over\b|\b(?:forgot|forgotten|do not remember|do not know)\s+how\b|\b(?:too|very|so) fast\b|\bslow down\b|\bover my head\b|\bi missed (?:it|that|this)\b",
    r"\bwhat (?:are|were|r) you (?:saying|talking|telling|teaching)\b|\bwhat do you mean\s*$|\bwhat does (?:this|that|it) mean\s*$|\bwhat is (?:this|that) (?:all )?about\b",
    r"\b(?:help me|make me)\s+(?:to\s+)?understand\b|\b(?:want|need|wish|like)\s+to\s+understand\b",
    # Malayalam and Hindi, in Latin letters and in script.
    r"\bmanas+i?l+a?a?y?i?l+a\b|\bmanas+il+a?k+u?n+il+a\b|\bmanass?il\w*\s+illa\b|\bpidikitt\w*illa\b|\bpidikittiyilla\b|\bkitti?yilla\b",
    r"\bsamajh?\w*\s+(?:me\s+|mein\s+)?(?:nahi|nahin|nhi|nai)\b|\b(?:nahi|nahin|nhi)\s+samajh|\bsamjha\w*\b|\bsamjhaiye\b",
    r"മനസ്സ?ി?ലാ(?:യില്ല|കുന്നില്ല|വുന്നില്ല|യിട്ടില്ല|വണില്ല)|മനസ്സിലായില്ല|കിട്ടിയില്ല|വിശദീകരി|ഒന്നുകൂടി പറ|വീണ്ടും പറ",
    r"समझ\s*(?:में\s*)?नहीं|नहीं समझ|समझा(?:इए|ओ|इये|दो|एँ|एं)|समझा\s*दो",
]

_ASK = r"(?:please|can you|could you|will you|would you|can u|you|kindly|just|now|so|and|then|teacher|sir|madam|mam|ma'am|miss|ok|okay|hey|hi|i want you to|i need you to|want you to|need you to|have to|help me|try to)"
_LEAD = rf"(?:(?:{_ASK}|but|or|no|sorry|actually|well|um|uh|hmm)\s+)*"
_HOW = r"(?:again|oncemore|more|better|well|very|properly|clearly|clear|simply|simple|simpler|slowly|slow|nicely|fully|in|with|detail|details|detailed|detailly|elaborately|briefly|carefully|step|from|differently|another|other|easy|easier|easily|please|to|for|me|us|now|a|bit|little|little bit|some|something|everything|all|it|this|that|these|those|the|about|topic|lesson|concept|chapter|part|portion|thing|things|idea|rule|question|example|examples|whole|same|one|way|words|manner|language|english|terms|point|by|once|time|first|beginning|start|scratch|nicer|good|clearer|deeper|deeply|thoroughly|proper|correctly|correct|really|kindly|teacher|sir|madam|mam|ma'am|miss|can|could|you|will|i|need|want|what|is|was|said|taught|told|just|mean|means|meaning|of|above|previous|last|here|there|or|and|repeat)"


def _generic(rest: str) -> bool:
    return bool(re.fullmatch(rf"(?:{_HOW}(?:\s+|$))*", rest.strip()))


def wants_explanation(text: str) -> bool:
    t = normalise(text)
    if t in {"not understand", "understand?", "no understand"} or any(re.search(p, t) for p in _LOST):
        return True
    # "explain" as a request to the teacher.
    for m in re.finditer(r"\b(explain|teach|clarify|elaborate|simplify|describe)\b", t):
        verb, before, after = m.group(1), t[: m.start()].strip(), t[m.end():].strip()
        asked = bool(re.search(rf"(?:^|\s){_ASK}$", before)) or bool(re.search(r"\b(?:need|want|give|give me|need an|want an|need more|give more|more|better|another|proper|clear|simple|good|detailed|full)\s*(?:a|an|some|the)?$", before))
        start = bool(re.fullmatch(_LEAD, before + " " if before else ""))
        tail_ask = bool(re.search(r"\b(?:please|again|oncemore|to me|for me|me)\b", after)) or bool(re.match(r"(?:it |this |that )?(?:more|better|well|very well|properly|clearly|simply|in simple|in detail|slowly|nicely|step by step|with (?:an |a |some )?(?:easy |simple )?examples?)", after))
        if verb == "teach" and not re.match(r"(?:me|us|it|this|that|again|oncemore|properly|well|better)\b", after):
            continue
        if verb == "describe" and not (asked and _generic(after)):
            continue
        if verb == "simplify" and not (asked and _generic(after)):
            continue
        if re.search(r"\b(?:i|we|they|he|she|to|will|can|should|must|helps?|used|which|that|graphs?|it)$", before) and not asked:
            continue
        if (start or asked or tail_ask) and _generic(after):
            return True
        if (start or asked) and re.search(r"\b(?:again|oncemore|very well|properly|clearly|simply|in simple|slowly|in detail|step by step|better)\b", after):
            return True
    if re.search(r"\b(?:give|show|tell)\s+(?:me\s+|us\s+)?(?:(?:a|an|one|another|more|some|new|other|different|easy|easier|simple|simpler|better|good|proper|clear)\s+)*examples?\b", t):
        return True
    if re.search(rf"^{_LEAD}(?:(?:say|tell|make|put|speak|do)\s+(?:it\s+|this\s+|that\s+|me\s+)*)?(?:in\s+)?(?:(?:a|more|very|bit|little)\s+)*(?:simple|simpler|simply|easy|easier|easily|slow|slowly|slower|clearly|clearer)(?:\s+(?:words|way|language|english|terms|manner|please|again|oncemore|for me|to me))*$", t):
        return True
    if re.search(rf"^{_LEAD}(?:tell|say|show)\s+(?:me\s+)?(?:more|in detail|about (?:it|this|that)|how to (?:do|solve|find) (?:it|this|that))(?:\s+(?:about (?:it|this|that)|please))*$", t):
        return True
    return False


def wants_repeat(text: str) -> bool:
    t = normalise(text)
    n = len(t.split())
    if re.search(r"\b(?:phir se|fir se|dobara|ek baar aur|ek bar aur|onnu ?koodi|onnukudi|veendum|vindum)\b|फिर से|दोबारा|एक बार और|വീണ്ടും|ഒന്നുകൂടി", t):
        return True
    if n > 14:
        return bool(re.search(r"\b(?:please|can you|could you|will you)\s+(?:please\s+)?repeat\b", t))
    if re.search(rf"(?:^{_LEAD}|\b(?:please|can you|could you|will you|kindly|you)\s+(?:please\s+)?)repeat\b", t) and not re.search(r"\brepeat\s+(?:the )?(?:process|steps?|division|addition|subtraction|multiplication|digits?|numbers?|adding|dividing|subtracting|until|till)\b", t):
        return True
    if re.search(r"\brepeat\s+(?:please|again|oncemore|it|that|this|the (?:question|lesson|topic|same)|for me|to me)\b", t) and not re.search(r"\b(?:we|i|they|digits|numbers|to)\s+repeat\b", t):
        return True
    if re.search(rf"^{_LEAD}(?:(?:say|tell|speak|read|ask|take|talk|show|go|come|start|do|play|speak out)\s+)?(?:(?:it|this|that|me|to|over|through|the|question|lesson|topic|same|thing|for|us|back)\s+)*(?:again|oncemore)(?:\s+(?:please|teacher|sir|madam|mam|ma'am|miss|can you|could you|for me|to me))*$", t):
        return True
    if re.search(rf"^{_LEAD}(?:again|oncemore)\s+(?:say|tell|speak|read|ask|take)(?:\s+(?:it|this|that|me|please|the question))*$", t):
        return True
    if re.search(r"\b(?:i )?(?:did not|cannot|not|could not)\s+(?:hear|heard|listen)\b|\bwhat did you say\b|\bcome again\b|\bpardon\b|\bi beg your\b", t):
        return True
    return bool(re.fullmatch(rf"{_LEAD}(?:what|huh|sorry|excuse me|what was that|say what)", t))


def may_need_help(text: str) -> bool:
    """Whether it is plausible that this message asks for help."""
    t = normalise(text)
    if re.search(r"[\u0900-\u0d7f]", t):
        return True
    return bool(re.search(r"\b(?:i|me|my|you|your|we|us|please|not|cannot|never|no idea|what|why|how|which|where|who|when|again|oncemore|repeat|explain|understand|teach|tell|say|help|stuck|blank|lost|hard|difficult|tough|fast|slow|slowly|confus\w*|doubt|huh|eh|pardon|sorry|example|meaning|means|mean|illa|nahi|nahin|kya|entha|enthu|enthaa|parayu|batao)\b", t))


def wants_hint(text: str) -> bool:
    t = normalise(text)
    return bool(re.fullmatch(rf"{_LEAD}(?:i\s+)?(?:(?:really|still|honestly|actually)\s+)*(?:do not|did not|cannot|not|no|have no|have not|am not)\s+(?:(?:really|even|have|got)\s+)*(?:know|idea|any idea|sure|remember|recall|solve|answer|find|do)(?:\s+(?:the|this|that|it|answer|about|anything|how|to|solve|do|find|what|say|teacher|sir|madam|mam|ma'am|miss|please|sorry))*", t)
                or re.fullmatch(rf"{_LEAD}(?:idk|dunno|i dunno|no clue|i have no clue|i forgot|i have forgotten|dont know)", t))


def _words(s: str) -> list[tuple[str, int, int]]:
    return [(m.group(0).lower(), m.start(), m.end()) for m in re.finditer(r"[\w\u0900-\u0d7f]+", s)]


def strip_echo(text: str, sources: list[str]) -> str:
    """Remove a long passage copied from the teacher, keeping what the child added."""
    mine = _words(text)
    if len(mine) < 12:
        return text
    drop = [False] * len(mine)
    keys = [w for w, _, _ in mine]
    for src in sources:
        theirs = [w for w, _, _ in _words(src or "")]
        if len(theirs) < 6:
            continue
        for a, _, size in difflib.SequenceMatcher(None, keys, theirs, autojunk=False).get_matching_blocks():
            if size >= 10 or (size >= 6 and size >= len(theirs) - 1):
                for i in range(a, a + size):
                    drop[i] = True
    if sum(drop) < 12:
        return text
    kept, run = [], []
    for (w, s, e), d in zip(mine, drop):
        if d:
            if run:
                kept.append(text[run[0]:run[-1]])
            run = []
        else:
            run += [s, e]
    if run:
        kept.append(text[run[0]:])
    return " ".join(kept).strip(" ,.;:-")
