import difflib
import sys
import json
import os
import re
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat
from edition import IS_PUBLIC, PROFILE, atomic_write_json, get_config_file_path, load_json_file, load_personal_overlay, migrate_legacy_config_file
from formatting import DEFAULT_TEXT_STYLES, INLINE_MARKER_RE, parse_block

_NZ_SUPPLEMENT = (
    "defence", "defences", "recognises", "recognised", "recognising",
    "offence", "offences", "licence", "licences", "practise", "practised", "practising",
)

_PERSONAL_OVERLAY = load_personal_overlay() if not IS_PUBLIC else {}
_PERSONAL_WORDS = tuple(_PERSONAL_OVERLAY.get("personal_words") or ())

def _expand_custom_forms(word):
    w = str(word).strip().lower()
    if not w:
        return []
    forms = [w]
    if "'" not in w and "\u2019" not in w and len(w) >= 2:
        forms.append(w + "'s")
    if w.isalpha() and len(w) >= 2:
        if w.endswith(("s", "x", "z", "ch", "sh")):
            forms.append(w + "es")
        elif w.endswith("y") and w[-2] not in "aeiou":
            forms.append(w[:-1] + "ies")
            forms.append(w + "s")
        else:
            forms.append(w + "s")
    return forms

_CONTRACTION_APOSTROPHE_MAP = {
    "im": "I'm", "ive": "I've", "idve": "I'd've",
    "dont": "don't", "doesnt": "doesn't", "didnt": "didn't",
    "isnt": "isn't", "arent": "aren't", "wasnt": "wasn't", "werent": "weren't",
    "hasnt": "hasn't", "havent": "haven't", "hadnt": "hadn't",
    "wouldnt": "wouldn't", "couldnt": "couldn't", "shouldnt": "shouldn't",
    "mustnt": "mustn't", "neednt": "needn't", "mightnt": "mightn't",
    "oughtnt": "oughtn't", "darent": "daren't", "maynt": "mayn't",
    "shant": "shan't", "aint": "ain't", "wont": "won't",
    "youre": "you're", "youve": "you've", "youll": "you'll", "youd": "you'd",
    "theyre": "they're", "theyve": "they've", "theyll": "they'll", "theyd": "they'd",
    "weve": "we've", "hed": "he'd",
    "hes": "he's", "shes": "she's", "thats": "that's", "whats": "what's",
    "whos": "who's", "wheres": "where's", "whens": "when's", "whys": "why's",
    "hows": "how's", "theres": "there's", "heres": "here's",
    "couldve": "could've", "wouldve": "would've", "shouldve": "should've",
    "mightve": "might've", "mustve": "must've", "mayve": "may've",
    "oughtve": "ought've", "whove": "who've", "whatve": "what've",
    "whereve": "where've", "whenve": "when've", "howve": "how've",
    "whyve": "why've", "thereve": "there've", "thatve": "that've",
    "youdve": "you'd've", "theydve": "they'd've", "wedve": "we'd've",
    "hedve": "he'd've", "shedve": "she'd've", "itdve": "it'd've",
    "thatdve": "that'd've", "hadntve": "hadn't've", "wouldntve": "wouldn't've",
    "couldntve": "couldn't've", "shouldntve": "shouldn't've",
    "thatll": "that'll", "wholl": "who'll", "therell": "there'll",
    "itll": "it'll", "whatll": "what'll", "wherell": "where'll",
    "whenll": "when'll", "howll": "how'll", "thisll": "this'll",
    "itd": "it'd", "thatd": "that'd", "whod": "who'd", "thered": "there'd",
    "hered": "here'd", "whatd": "what'd", "whered": "where'd",
    "whend": "when'd", "howd": "how'd", "whyd": "why'd",
    "whatre": "what're", "wherere": "where're", "whenre": "when're",
    "howre": "how're", "whyre": "why're", "therere": "there're", "thatre": "that're",
    "everyones": "everyone's", "someones": "someone's", "anyones": "anyone's",
    "nobodys": "nobody's", "somebodys": "somebody's", "everybodys": "everybody's",
    "anybodys": "anybody's", "nothings": "nothing's", "somethings": "something's",
    "everythings": "everything's", "anythings": "anything's",
    "oclock": "o'clock", "maam": "ma'am", "yall": "y'all",
    "cmon": "c'mon", "twas": "'twas", "twere": "'twere", "neer": "ne'er", "oer": "o'er",
}

_ACADEMIC_CONTRACTION_RE = re.compile(
    r"\b(?:"
    r"(?:don|doesn|didn|can|won|shouldn|wouldn|couldn|isn|aren|wasn|weren|hasn|haven|hadn|mustn|needn|mightn|oughtn|daren|shan|ain)[\x27\u2019]t"
    r"|I[\x27\u2019](?:m|ve|ll|d)"
    r"|(?:you|we|they|what|where|when|how|why|there|that)[\x27\u2019]re"
    r"|(?:you|we|they|could|would|should|might|must|may|ought|who|what|where|when|how|why|there|that)[\x27\u2019]ve"
    r"|(?:he|she|it|you|we|they|that|who|there|what|where|when|how|this)[\x27\u2019]ll"
    r"|(?:he|she|it|you|we|they|that|who|there|here|what|where|when|how|why)[\x27\u2019]d"
    r"|(?:he|she|it|that|there|here|what|who|where|when|why|how|let)[\x27\u2019]s"
    r")\b",
    re.IGNORECASE,
)

def _extract_words(data):
    if isinstance(data, list):
        return [str(w).strip() for w in data if str(w).strip()]
    if isinstance(data, dict):
        for k in ("words", "custom_words"):
            if isinstance(data.get(k), list):
                return [str(w).strip() for w in data[k] if str(w).strip()]
    return []

def _expand_hunspell_entry(word, flags):
    out = [word]
    if not flags or not word.isalpha():
        return out
    vowels = "aeiou"
    if "S" in flags:
        if word.endswith("y") and len(word) > 1 and word[-2] not in vowels:
            out.append(word[:-1] + "ies")
        elif word.endswith(("s", "x", "z", "ch", "sh")):
            out.append(word + "es")
        else:
            out.append(word + "s")
    if "D" in flags:
        if word.endswith("e"):
            out.append(word + "d")
        elif word.endswith("y") and len(word) > 1 and word[-2] not in vowels:
            out.append(word[:-1] + "ied")
        else:
            out.append(word + "ed")
    if "G" in flags:
        if word.endswith("e") and not word.endswith(("ee", "oe", "ye")) and len(word) > 2:
            out.append(word[:-1] + "ing")
        else:
            out.append(word + "ing")
    if "R" in flags:
        if word.endswith("e"):
            out.append(word + "r")
        elif word.endswith("y") and len(word) > 1 and word[-2] not in vowels:
            out.append(word[:-1] + "ier")
        else:
            out.append(word + "er")
    if "Y" in flags:
        if word.endswith("y") and len(word) > 1 and word[-2] not in vowels:
            out.append(word[:-1] + "ily")
        else:
            out.append(word + "ly")
    if "M" in flags:
        out.append(word + "'s")
    return out

_ALWAYS_CAPITALIZED = {
    "monday": "Monday", "tuesday": "Tuesday", "wednesday": "Wednesday",
    "thursday": "Thursday", "friday": "Friday", "saturday": "Saturday",
    "sunday": "Sunday",
    "january": "January", "february": "February", "april": "April",
    "june": "June", "july": "July", "september": "September",
    "october": "October", "november": "November", "december": "December",
    "english": "English", "maori": "Māori", "māori": "Māori", "zealand": "Zealand",
    "french": "French", "italian": "Italian", "spanish": "Spanish",
    "german": "German", "latin": "Latin", "greek": "Greek", "arabic": "Arabic",
    "russian": "Russian", "japanese": "Japanese", "chinese": "Chinese",
    "korean": "Korean", "portuguese": "Portuguese", "dutch": "Dutch",
    "scottish": "Scottish", "irish": "Irish", "welsh": "Welsh",
    "british": "British", "american": "American", "australian": "Australian",
    "european": "European", "asian": "Asian", "african": "African",
    "christmas": "Christmas", "easter": "Easter",
}

_PERSONAL_PROPER_NOUNS = dict(_PERSONAL_OVERLAY.get("proper_nouns") or {})

_ABBREVS = {
    "mr", "mrs", "ms", "dr", "prof", "st", "sr", "jr", "vs", "etc",
    "e.g", "i.e", "fig", "no", "vol", "ch", "p", "pp", "ed", "al",
    "inc", "ltd", "co", "approx", "ca", "c",
}

_MIXED_CASE_ALLOW = {
    "iPhone", "iPad", "iOS", "macOS", "PySide", "PyQt", "LaTeX",
    "JavaScript", "TypeScript", "GitHub", "YouTube", "WordPress",
    "PowerPoint", "eBay", "PayPal", "PhD",
}

_MIXED_CASE_NAME_RE = re.compile(r"^(?:Mc|Mac|O'|D'|De|La|Le)[A-Z][a-z']+$")

_DIC_LOWER = set()
_PROPER_NOUN_MAP = dict(_ALWAYS_CAPITALIZED)
if not IS_PUBLIC and _PERSONAL_PROPER_NOUNS:
    _PROPER_NOUN_MAP.update(_PERSONAL_PROPER_NOUNS)

try:
    from spellchecker import SpellChecker
    _base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    _en_gz = os.path.join(_base, "spellchecker", "resources", "en.json.gz")
    _SPELL = SpellChecker(language=None, local_dictionary=_en_gz) if os.path.exists(_en_gz) else SpellChecker()
    _dic_path = os.path.join(_base, "dicts", "en_NZ.dic")
    if os.path.exists(_dic_path):
        with open(_dic_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.read().splitlines()[1:]
        nz_words = []
        dic_cap = {}
        for line in lines:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if "/" in s:
                base_raw, flags = s.split("/", 1)
                base_raw = base_raw.strip()
                flags_s = flags.strip()
                expanded = _expand_hunspell_entry(base_raw.lower(), flags_s)
            else:
                base_raw = s
                expanded = [base_raw.lower()]
            nz_words.extend(expanded)
            if base_raw.isalpha() and len(base_raw) >= 2 and base_raw[0].isupper() and base_raw[1:].islower():
                for exp in expanded:
                    dic_cap.setdefault(exp, exp[0].upper() + exp[1:])
            elif base_raw.islower():
                _DIC_LOWER.update(expanded)
        for low_w, cap_w in dic_cap.items():
            if low_w not in _DIC_LOWER and len(low_w) >= 2:
                _PROPER_NOUN_MAP.setdefault(low_w, cap_w)
        nz_words.extend(_NZ_SUPPLEMENT)
        _DIC_LOWER.update(_NZ_SUPPLEMENT)
        if not IS_PUBLIC and _PERSONAL_WORDS:
            for pw in _PERSONAL_WORDS:
                nz_words.extend(_expand_custom_forms(pw))
        _SPELL.word_frequency.load_words(nz_words)
except Exception:
    _SPELL = None


def load_project_lore_words(root_folder):
    """In Quire Personal, auto-learn proper nouns from sibling ../Characters & ../Assorted notes."""
    if IS_PUBLIC or not _SPELL or not root_folder or not os.path.isdir(root_folder):
        return 0
    parent = os.path.dirname(os.path.abspath(root_folder))
    learned = set()
    for sub in ("Characters", "Assorted notes"):
        sub_dir = os.path.join(parent, sub)
        if not os.path.isdir(sub_dir):
            continue
        for dp, dns, fns in os.walk(sub_dir):
            dns[:] = [d for d in dns if not d.startswith(".")]
            for fn in fns:
                if not fn.lower().endswith(".md") or fn.startswith("."):
                    continue
                stem = os.path.splitext(fn)[0]
                for tok in re.findall(r"[A-Za-zÀ-ÿ]{3,}", stem):
                    low = tok.lower()
                    learned.add(low)
                    if tok[0].isupper() and tok[1:].islower() and low not in _DIC_LOWER:
                        _PROPER_NOUN_MAP.setdefault(low, tok)
                fp = os.path.join(dp, fn)
                try:
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        head = f.read(900)
                except Exception:
                    continue
                if head.startswith("---"):
                    fm_end = head.find("\n---", 3)
                    fm = head[3:fm_end] if fm_end != -1 else head[3:]
                    for line in fm.splitlines():
                        if re.match(r"^\s*(?:title|subtitle|tags)\s*:", line, re.IGNORECASE):
                            val = line.split(":", 1)[1]
                            for tok in re.findall(r"[A-Za-zÀ-ÿ]{3,}", val):
                                low = tok.lower()
                                learned.add(low)
                                if tok[0].isupper() and tok[1:].islower() and low not in _DIC_LOWER:
                                    _PROPER_NOUN_MAP.setdefault(low, tok)
    if learned:
        expanded_learned = []
        for lw in learned:
            expanded_learned.extend(_expand_custom_forms(lw))
        _SPELL.word_frequency.load_words(expanded_learned)
        _invalidate_suggestion_caches()
    return len(learned)

_CUSTOM_DICT_PATH = get_config_file_path(PROFILE["dict_filename"])
_SUGGEST_CACHE = {}
_BY_CHAR_LEN = None


def _invalidate_suggestion_caches():
    global _BY_CHAR_LEN
    _SUGGEST_CACHE.clear()
    _BY_CHAR_LEN = None

def load_custom_words():
    migrate_legacy_config_file(_CUSTOM_DICT_PATH, PROFILE["legacy_dict_filename"])
    if os.path.exists(_CUSTOM_DICT_PATH):
        try:
            raw = load_json_file(_CUSTOM_DICT_PATH, expect=(list, dict))
            raw_words = _extract_words(raw)
            words = [w.lower() for w in raw_words]
            for rw in raw_words:
                low = rw.lower()
                if len(rw) >= 2 and rw[0].isupper() and rw[1:].islower() and low not in _DIC_LOWER:
                    _PROPER_NOUN_MAP.setdefault(low, rw)
            if _SPELL and words:
                expanded = []
                for w in words:
                    expanded.extend(_expand_custom_forms(w))
                _SPELL.word_frequency.load_words(expanded)
                _invalidate_suggestion_caches()
            return set(words)
        except Exception:
            pass
    return set()

def add_custom_word(word):
    w_orig = word.strip()
    w = w_orig.lower()
    if not w:
        return
    raw = []
    if os.path.exists(_CUSTOM_DICT_PATH):
        raw = load_json_file(_CUSTOM_DICT_PATH, expect=(list, dict)) or []
    by_low = {}
    for x in _extract_words(raw):
        by_low[x.lower()] = x
    by_low[w] = w_orig
    ordered = sorted(by_low.values(), key=str.lower)
    out_data = {"words": ordered} if isinstance(raw, dict) else ordered
    atomic_write_json(_CUSTOM_DICT_PATH, out_data, indent=2)
    if len(w_orig) >= 2 and w_orig[0].isupper() and w_orig[1:].islower() and w not in _DIC_LOWER:
        _PROPER_NOUN_MAP[w] = w_orig
    if _SPELL:
        _SPELL.word_frequency.load_words(_expand_custom_forms(w))
        _invalidate_suggestion_caches()

def merge_custom_words(words):
    """Add words from another computer's dictionary. Call on the GUI thread only."""
    raw = []
    if os.path.exists(_CUSTOM_DICT_PATH):
        raw = load_json_file(_CUSTOM_DICT_PATH, expect=(list, dict)) or []
    by_low = {x.lower(): x for x in _extract_words(raw)}
    added = False
    for w in words or []:
        cur = by_low.get(w.lower())
        if cur is None or (cur == cur.lower() and w != w.lower()):
            by_low[w.lower()] = w
            added = True
    if added:
        ordered = sorted(by_low.values(), key=str.lower)
        atomic_write_json(_CUSTOM_DICT_PATH, {"words": ordered} if isinstance(raw, dict) else ordered, indent=2)
    load_custom_words()

load_custom_words()

def is_unknown_word(token):
    if not _SPELL or not token:
        return False
    norm = token.strip("\x27\u2019").replace("\u2019", "\x27")
    if len(norm) < 2:
        return False
    low = norm.lower()
    if low in _CONTRACTION_APOSTROPHE_MAP:
        return True
    if not _SPELL.unknown([low]):
        return False
    if low.endswith("'s") and len(low) > 2 and not _SPELL.unknown([low[:-2]]):
        return False
    return True


_INLINE_CODE_RE = re.compile(r"`[^`]*`")
_MD_LINK_TARGET_RE = re.compile(r"!?\[[^\]]*\]\(([^)\n]+)\)")
_RAW_URL_RE = re.compile(r"https?://[^\s<>)\]]+")

def _is_sentence_start(inner_text, match_start):
    if not inner_text or match_start < 0:
        return False
    prefix = inner_text[:match_start]
    if prefix.count("`") % 2 == 1:
        return False
    if prefix.lstrip(" \t\"'\u201c\u2018(") == "":
        stripped = inner_text.lstrip()
        if stripped.startswith(("-", "*", "+", "|", ">", "`", "http://", "https://")):
            return False
        if re.match(r"^[A-Za-z0-9_-]+\s*:", stripped):
            return False
        return True
    trimmed = prefix.rstrip(" \t")
    if not trimmed or trimmed.endswith(("...", "\u2026")):
        return False
    if re.search(r'[!?]["\u201d\']$', trimmed):
        return False
    if re.search(r"(?:^|[\s\"'\u201c(])[A-Za-z]\.$", trimmed) and re.match(r"^[A-Za-z]\.", inner_text[match_start:]):
        return False
    before = trimmed.rstrip(" \t\"'\u201c\u2018(")
    if not before or before.endswith(("...", "\u2026")):
        return False
    if before.endswith("."):
        m_prev = re.search(r"([A-Za-z.]+)\.$", before)
        if m_prev and m_prev.group(1).lower() in _ABBREVS:
            return False
        return True
    return before.endswith(("!", "?", '."', ".\u201d"))


def check_word_capitalization(token, inner_text="", match_start=-1):
    """Return suggested properly capitalized form if token has a capitalization error, else None."""
    if not token:
        return None
    norm = token.strip("\x27\u2019").replace("\u2019", "\x27")
    if not norm or norm.isupper():
        return None
    if inner_text and match_start >= 0 and inner_text[:match_start].count("`") % 2 == 1:
        return None
    if len(norm) == 1 and inner_text and match_start >= 0:
        if inner_text[match_start:match_start + 4].lower() in ("i.e.", "e.g."):
            return None

    low = norm.lower()
    if low in ("i", "i'm", "i've", "i'll", "i'd"):
        expected = "I" + low[1:]
        return expected if norm != expected else None

    has_upper = any(c.isupper() for c in norm)
    has_lower = any(c.islower() for c in norm)
    if len(norm) >= 2 and has_upper and has_lower and not (norm[0].isupper() and norm[1:].islower()):
        if norm not in _MIXED_CASE_ALLOW and not _MIXED_CASE_NAME_RE.match(norm):
            if norm[:2].isupper() or norm[0].isupper():
                return _PROPER_NOUN_MAP.get(low) or (norm[0].upper() + norm[1:].lower())
            return _PROPER_NOUN_MAP.get(low) or (
                norm.capitalize() if _is_sentence_start(inner_text, match_start) else low
            )

    if norm.islower():
        possessive = low.endswith("'s") and len(low) > 2
        stem = low[:-2] if possessive else low
        if stem in _PROPER_NOUN_MAP:
            return _PROPER_NOUN_MAP[stem] + ("'s" if possessive else "")
        if not possessive:
            if low.endswith("s") and len(low) > 2 and low[:-1] in _PROPER_NOUN_MAP:
                return _PROPER_NOUN_MAP[low[:-1]] + "s"
            if low.endswith("es") and len(low) > 3 and low[:-2] in _PROPER_NOUN_MAP:
                return _PROPER_NOUN_MAP[low[:-2]] + "es"
        if _is_sentence_start(inner_text, match_start):
            return norm.capitalize()

    return None


def get_minor_autocorrect(token, inner_text="", match_start=-1, next_char=""):
    """Return minor automatic fix (contraction apostrophe or capitalisation only), else None."""
    if not token:
        return None
    norm = token.strip("\x27\u2019").replace("\u2019", "\x27")
    if not norm or norm.isupper():
        return None
    if inner_text and match_start >= 0 and inner_text[:match_start].count("`") % 2 == 1:
        return None
    if len(norm) == 1 and next_char == ".":
        return None
    low = norm.lower()
    if low in _CONTRACTION_APOSTROPHE_MAP:
        rep = _CONTRACTION_APOSTROPHE_MAP[low]
        if norm[0].isupper() or _is_sentence_start(inner_text, match_start):
            rep = rep[0].upper() + rep[1:]
        return rep if rep != norm else None
    if low == "cant" and inner_text and match_start >= 0:
        _cant_prev = {
            "i", "you", "we", "they", "he", "she", "it", "who", "that", "there", "one",
            "nobody", "noone", "everyone", "someone", "anyone", "still", "just", "really",
            "simply", "literally", "surely", "certainly",
        }
        m_prev = re.search(r"([A-Za-z]+)\s+$", inner_text[:match_start])
        is_start = _is_sentence_start(inner_text, match_start)
        if is_start or (m_prev and m_prev.group(1).lower() in _cant_prev):
            return "Can't" if (norm[0].isupper() or is_start) else "can't"
    return check_word_capitalization(norm, inner_text, match_start)


def _fast_candidates(low):
    c1 = _SPELL.known(_SPELL.edit_distance_1(low))
    if c1:
        return c1
    if len(low) <= 6:
        c2 = _SPELL.known(_SPELL.edit_distance_2(low))
        if c2:
            return c2
    global _BY_CHAR_LEN
    if _BY_CHAR_LEN is None:
        buckets = {}
        for w in _SPELL.word_frequency.keys():
            if len(w) >= 2:
                buckets.setdefault((w[0], len(w)), []).append(w)
        _BY_CHAR_LEN = buckets
    length = len(low)
    first_chars = {low[0], low[1]} if length > 1 else {low[0]}
    pool = []
    for ch in first_chars:
        for k in range(max(2, length - 2), length + 3):
            pool.extend(_BY_CHAR_LEN.get((ch, k), ()))
    if not pool:
        return set()
    return set(difflib.get_close_matches(low, pool, n=6, cutoff=0.72))


def get_suggestions(word, expected_cap=None):
    if not _SPELL or not word:
        return []
    token = word.strip("\x27\u2019").replace("\u2019", "\x27")
    if not token:
        return []
    cap_fix = expected_cap if expected_cap is not None else check_word_capitalization(token)
    out = []
    if cap_fix and cap_fix != word:
        out.append(cap_fix)
    low_tok = token.lower()
    if low_tok in _CONTRACTION_APOSTROPHE_MAP:
        c_fix = _CONTRACTION_APOSTROPHE_MAP[low_tok]
        if (word[0].isupper() or bool(cap_fix and cap_fix[0].isupper())) and c_fix and c_fix[0].islower():
            c_fix = c_fix[0].upper() + c_fix[1:]
        if c_fix not in out:
            out.insert(0, c_fix)
    if is_unknown_word(token):
        low = token.lower()
        want_cap = word[0].isupper() or bool(cap_fix and cap_fix[0].isupper())
        cache_key = (low, want_cap)
        ranked_disp = _SUGGEST_CACHE.get(cache_key)
        if ranked_disp is None:
            cands = _fast_candidates(low)
            ranked_disp = []
            if cands:
                ranked = sorted(cands, key=lambda c: _SPELL.word_frequency[c], reverse=True)
                for r in ranked[:12]:
                    disp = _PROPER_NOUN_MAP.get(r, r)
                    if want_cap and disp and disp[0].islower():
                        disp = disp[0].upper() + disp[1:]
                    if disp not in ranked_disp:
                        ranked_disp.append(disp)
            if len(_SUGGEST_CACHE) >= 512:
                _SUGGEST_CACHE.clear()
            _SUGGEST_CACHE[cache_key] = ranked_disp
        for disp in ranked_disp:
            if disp not in out:
                out.append(disp)
            if len(out) >= 6:
                break
    return out[:6]

_WORD_RE = re.compile(r"\b[A-Za-z\u0100\u0101\u0112\u0113\u012a\u012b\u014c\u014d\u016a\u016b\x27\u2019]+\b")


def select_word_span_at(text, col):
    """Return (start, end, word) for the apostrophe-aware word token covering col, else None."""
    if not text or col < 0:
        return None
    for m in _WORD_RE.finditer(text):
        if m.start() <= col <= m.end():
            return (m.start(), m.end(), m.group(0))
    return None

def find_misspelled_words(text, ignore_words=None):
    """Return list of (block_index, start_col, length, raw_word, line_text) for misspelled or miscapitalized words."""
    if not _SPELL or not text:
        return []
    ignored = set(ignore_words or ())
    ignored_low = {w.lower() for w in ignored}
    hits = []
    in_code_fence = False
    for blk_idx, line in enumerate(text.split("\n")):
        if line.lstrip().startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence:
            continue
        _style, _align, inner, pre_len, _suf_len = parse_block(line)
        if not inner:
            continue
        marker_spans = [(m.start(), m.end()) for m in INLINE_MARKER_RE.finditer(line)]
        code_spans = [(m.start(), m.end()) for m in _INLINE_CODE_RE.finditer(line)]
        link_spans = [(m.start(1), m.end(1)) for m in _MD_LINK_TARGET_RE.finditer(line)]
        url_spans = [(m.start(), m.end()) for m in _RAW_URL_RE.finditer(line)]
        skip_spans = marker_spans + code_spans + link_spans + url_spans
        for m in _WORD_RE.finditer(inner):
            w_start = pre_len + m.start()
            w_end = pre_len + m.end()
            if any(w_start < me and w_end > ms for ms, me in skip_spans):
                continue
            raw = m.group(0)
            token = raw.strip("\x27\u2019").replace("\u2019", "\x27")
            if not token or token.isupper() or raw in ignored or token.lower() in ignored_low:
                continue
            if is_unknown_word(token) or check_word_capitalization(token, inner, m.start()) is not None:
                hits.append((blk_idx, w_start, w_end - w_start, raw, line))
    return hits

_BOLD_RE = re.compile(r"\*\*([^*\n]+)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")
_STRIKE_RE = re.compile(r"~~([^~\n]+)~~")


class SpellHighlighter(QSyntaxHighlighter):
    def __init__(self, parent, text_styles=None, muted_color="#6c7086", bg_color="#1e1e2e"):
        super().__init__(parent)
        self.enabled = True
        self.delayed_mode = False
        self.active_block_num = -1
        self.text_styles = text_styles or DEFAULT_TEXT_STYLES
        self.muted_color = muted_color
        self.bg_color = bg_color or "#1e1e2e"
        self.err_fmt = QTextCharFormat()
        self.err_fmt.setUnderlineStyle(QTextCharFormat.SpellCheckUnderline)
        self._rebuild_formats()

    def set_text_styles(self, text_styles, muted_color=None, bg_color=None):
        self.text_styles = text_styles
        if muted_color:
            self.muted_color = muted_color
        if bg_color:
            self.bg_color = bg_color
        self._rebuild_formats()
        self.rehighlight()

    def _rebuild_formats(self):
        is_light = QColor(self.bg_color).lightness() > 128
        if is_light:
            err_c = "#c0263b"
            mk_fg, mk_bg = "#b45309", QColor(180, 83, 9, 26)
            gm_fg, gm_bg = "#6d28d9", QColor(109, 40, 217, 24)
            ch_fg, ch_bg = "#0f766e", QColor(15, 118, 110, 24)
            sl_fg = "#9a5b13"
            wk_fg = "#1d4ed8"
            ra_bg = QColor(180, 83, 9, 20)
            cd_bg = QColor(29, 78, 216, 20)
        else:
            err_c = "#f38ba8"
            mk_fg, mk_bg = "#fab387", QColor(250, 179, 135, 38)
            gm_fg, gm_bg = "#cba6f7", QColor(203, 166, 247, 36)
            ch_fg, ch_bg = "#94e2d5", QColor(148, 226, 213, 34)
            sl_fg = "#f9e2af"
            wk_fg = "#89b4fa"
            ra_bg = QColor(249, 226, 175, 28)
            cd_bg = QColor(137, 180, 250, 28)
        self._err_color = QColor(err_c)
        self.err_fmt.setUnderlineColor(self._err_color)

        self._style_fmts = {}
        for key in ("title", "subtitle", "heading3", "body"):
            cfg = self.text_styles.get(key, DEFAULT_TEXT_STYLES[key])
            fmt = QTextCharFormat()
            f = QFont(cfg["family"], int(cfg["size"]))
            f.setBold(bool(cfg.get("bold", False)))
            f.setItalic(bool(cfg.get("italic", False)))
            fmt.setFont(f)
            self._style_fmts[key] = fmt
        self._meta_fmt = QTextCharFormat()
        self._meta_fmt.setForeground(QColor(self.muted_color))
        body_cfg = self.text_styles.get("body", DEFAULT_TEXT_STYLES["body"])
        mf = QFont(body_cfg["family"], max(9, int(body_cfg["size"]) - 2))
        self._meta_fmt.setFont(mf)
        self._marker_fmt = QTextCharFormat()
        self._marker_fmt.setForeground(QColor(mk_fg))
        self._marker_fmt.setBackground(mk_bg)
        mk_f = QFont(body_cfg["family"], max(9, int(body_cfg["size"]) - 1))
        mk_f.setBold(True)
        self._marker_fmt.setFont(mk_f)
        self._gm_fmt = QTextCharFormat()
        self._gm_fmt.setForeground(QColor(gm_fg))
        self._gm_fmt.setBackground(gm_bg)
        self._gm_fmt.setFont(mk_f)
        self._choice_fmt = QTextCharFormat()
        self._choice_fmt.setForeground(QColor(ch_fg))
        self._choice_fmt.setBackground(ch_bg)
        self._choice_fmt.setFont(mk_f)
        self._slug_fmt = QTextCharFormat()
        sl_f = QFont(body_cfg["family"], int(body_cfg["size"]))
        sl_f.setBold(True)
        self._slug_fmt.setFont(sl_f)
        self._slug_fmt.setForeground(QColor(sl_fg))
        self._wiki_fmt = QTextCharFormat()
        self._wiki_fmt.setForeground(QColor(wk_fg))
        self._wiki_fmt.setFontUnderline(True)
        self._wiki_fmt.setFont(base_f if (base_f := QFont(body_cfg["family"], int(body_cfg["size"]))) else mk_f)
        self._readaloud_fmt = QTextCharFormat()
        ra_f = QFont(body_cfg["family"], int(body_cfg["size"]))
        ra_f.setItalic(True)
        self._readaloud_fmt.setFont(ra_f)
        self._readaloud_fmt.setBackground(ra_bg)
        self._code_fmt = QTextCharFormat()
        cd_f = QFont("Monospace", max(9, int(body_cfg["size"]) - 1))
        self._code_fmt.setFont(cd_f)
        self._code_fmt.setBackground(cd_bg)

    def _apply_inline_md_format(self, text, pattern, delim_len, skip_spans, base_fmt, mutator):
        for m in pattern.finditer(text):
            ms, me = m.start(), m.end()
            if any(ms < se and me > ss for ss, se in skip_spans):
                continue
            self.setFormat(ms, delim_len, self._meta_fmt)
            self.setFormat(me - delim_len, delim_len, self._meta_fmt)
            inner_s = ms + delim_len
            inner_e = me - delim_len
            for pos in range(inner_s, inner_e):
                cur_f = self.format(pos)
                f = QTextCharFormat(cur_f if cur_f.font().family() else base_fmt)
                mutator(f)
                self.setFormat(pos, 1, f)

    def highlightBlock(self, text):
        prev_in_fence = (self.previousBlockState() == 1)
        if text.lstrip().startswith("```"):
            self.setCurrentBlockState(0 if prev_in_fence else 1)
            self.setFormat(0, len(text), self._meta_fmt)
            return
        if prev_in_fence:
            self.setCurrentBlockState(1)
            self.setFormat(0, len(text), self._code_fmt)
            return
        self.setCurrentBlockState(0)

        style, _align, inner, pre_len, suf_len = parse_block(text)
        base_fmt = self._style_fmts.get(style, self._style_fmts["body"])
        if text.lstrip().startswith("> "):
            self.setFormat(0, len(text), self._readaloud_fmt)
        elif re.match(r"^\s*(?:INT\.|EXT\.|INT\./EXT\.|I/E\.)", text):
            self.setFormat(0, len(text), self._slug_fmt)
        if style in ("title", "subtitle", "heading3") or pre_len or suf_len:
            if pre_len:
                self.setFormat(0, pre_len, self._meta_fmt)
            if inner:
                self.setFormat(pre_len, len(inner), base_fmt)
            if suf_len:
                self.setFormat(len(text) - suf_len, suf_len, self._meta_fmt)

        marker_spans = [(m.start(), m.end(), m.group(1).strip()) for m in INLINE_MARKER_RE.finditer(text)]
        code_spans = [(m.start(), m.end()) for m in _INLINE_CODE_RE.finditer(text)]
        link_target_spans = [(m.start(1), m.end(1)) for m in _MD_LINK_TARGET_RE.finditer(text)]
        url_spans = [(m.start(), m.end()) for m in _RAW_URL_RE.finditer(text)]
        spell_skip_spans = code_spans + link_target_spans + url_spans
        inline_skip = [(ms, me) for ms, me, _in in marker_spans] + code_spans

        def _make_bold(fmt):
            f = fmt.font()
            f.setBold(True)
            fmt.setFont(f)

        def _make_italic(fmt):
            f = fmt.font()
            f.setItalic(True)
            fmt.setFont(f)

        def _make_strike(fmt):
            f = fmt.font()
            f.setStrikeOut(True)
            fmt.setFont(f)

        self._apply_inline_md_format(text, _BOLD_RE, 2, inline_skip, base_fmt, _make_bold)
        self._apply_inline_md_format(text, _ITALIC_RE, 1, inline_skip, base_fmt, _make_italic)
        self._apply_inline_md_format(text, _STRIKE_RE, 2, inline_skip, base_fmt, _make_strike)
        for cs, ce in code_spans:
            if not any(cs < me and ce > ms for ms, me, _in in marker_spans):
                self.setFormat(cs, ce - cs, self._code_fmt)

        skip_spell_active = self.delayed_mode and (self.currentBlock().blockNumber() == self.active_block_num)
        if self.enabled and _SPELL and inner and not skip_spell_active:
            for m in _WORD_RE.finditer(inner):
                w_start = pre_len + m.start()
                w_end = pre_len + m.end()
                if any(w_start < me and w_end > ms for ms, me, _in in marker_spans):
                    continue
                if any(w_start < ce and w_end > cs for cs, ce in spell_skip_spans):
                    continue
                token = m.group(0).strip("\x27\u2019").replace("\u2019", "\x27")
                if not token or token.isupper():
                    continue
                if is_unknown_word(token) or check_word_capitalization(token, inner, m.start()) is not None:
                    cur_f = self.format(w_start)
                    err_fmt = QTextCharFormat(cur_f if cur_f.font().family() else base_fmt)
                    err_fmt.setUnderlineColor(self._err_color)
                    err_fmt.setUnderlineStyle(QTextCharFormat.SpellCheckUnderline)
                    self.setFormat(w_start, w_end - w_start, err_fmt)

        for ms, me, m_inner in marker_spans:
            low = m_inner.lower()
            if low.startswith(("gm:", "secret:")):
                self.setFormat(ms, me - ms, self._gm_fmt)
            elif low.startswith("choice:"):
                self.setFormat(ms, me - ms, self._choice_fmt)
            elif ":" in m_inner:
                self.setFormat(ms, me - ms, self._marker_fmt)
            else:
                self.setFormat(ms, me - ms, self._wiki_fmt)

_LT_TOOL = None
_PASSIVE_ADJECTIVES = {
    "tired", "interested", "excited", "bored", "worried", "scared", "married",
    "pleased", "surprised", "confused", "annoyed", "disappointed", "prepared",
    "relieved", "exhausted", "delighted", "frightened", "shocked", "amazed",
    "concerned", "convinced", "satisfied", "embarrassed", "depressed", "relaxed",
}

def check_grammar(text, academic_mode=False):
    global _LT_TOOL
    issues = []
    used_lt = False
    try:
        import language_tool_python
        if _LT_TOOL is None:
            _LT_TOOL = language_tool_python.LanguageTool("en-NZ")
        matches = _LT_TOOL.check(text)
        for m in matches[:40]:
            line_no = text[:m.offset].count(chr(10)) + 1
            repl = (" -> Suggestions: " + ", ".join(m.replacements[:3])) if m.replacements else ""
            issues.append(f"Line {line_no}: {m.message}{repl}")
        used_lt = True
    except Exception:
        pass

    in_code_fence = False
    if not used_lt:
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code_fence = not in_code_fence
                continue
            if in_code_fence:
                continue
            clean_line = re.sub(r"`[^`]*`", "CODE", line)
            for m in re.finditer(r"\b(\w+)\s+\1\b", clean_line, re.IGNORECASE):
                issues.append(f"Line {idx}: Repeated word \x27{m.group(0)}\x27")
            if "  " in clean_line.strip():
                issues.append(f"Line {idx}: Double space found")
            for m in re.finditer(r"\bi\b", clean_line):
                issues.append(f"Line {idx}: Lowercase pronoun \x27i\x27")
            for m in re.finditer(r"\b(was|were|is|are|been)\s+(\w+ed)\b", clean_line, re.IGNORECASE):
                if m.group(2).lower() not in _PASSIVE_ADJECTIVES:
                    issues.append(f"Line {idx}: Possible passive voice (\x27{m.group(0)}\x27)")

    if academic_mode:
        in_code_fence = False
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code_fence = not in_code_fence
                continue
            if in_code_fence:
                continue
            clean_line = re.sub(r"`[^`]*`", "CODE", line)
            for m in _ACADEMIC_CONTRACTION_RE.finditer(clean_line):
                issues.append(f"Line {idx} [Academic Tone]: Contraction \x27{m.group(0)}\x27 — {PROFILE['contraction_hint']}")
            for m in re.finditer(r"\b(I think|I believe|I feel|in my opinion|a lot of|kind of|sort of|really|very)\b", clean_line, re.IGNORECASE):
                issues.append(f"Line {idx} [Academic Tone]: Informal phrasing \x27{m.group(0)}\x27")
    elif not IS_PUBLIC:
        _speech_verbs = r"(?:said|asked|replied|called|whispered|muttered|shouted|murmured|answered|continued|added|sighed)"
        _abbrev_ok = {"e.g.", "i.e.", "etc.", "mr.", "mrs.", "ms.", "dr.", "st."}
        in_code_fence = False
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code_fence = not in_code_fence
                continue
            if in_code_fence or not stripped or stripped.startswith(("#", "---")):
                continue
            clean_line = re.sub(r"`[^`]*`", "CODE", line)
            # 1. Comma outside closing quote before dialogue tag: "Hello", he said / "Hello", her mother called
            for m in re.finditer(r'["\u201d]\s*,\s*(?:[A-Za-z]+\s+){1,2}' + _speech_verbs + r'\b', clean_line, re.IGNORECASE):
                issues.append(f"Line {idx} [Craft Guide]: Comma outside quote before dialogue tag ({m.group(0).strip()}) — place comma inside quotes.")
            # 2. Capitalized dialogue tag right after closing quote: "..." He said
            for m in re.finditer(r'["\u201d]\s+(He|She|They)\s+' + _speech_verbs + r'\b', clean_line):
                issues.append(f"Line {idx} [Craft Guide]: Capitalized dialogue tag ({m.group(0).strip()}) — use lowercase '{m.group(1).lower()} ...'.")
            # 3. Period before quote after speech verb: replied. "Yes"
            for m in re.finditer(r'\b' + _speech_verbs + r'\.\s+["\u201c]', clean_line, re.IGNORECASE):
                issues.append(f"Line {idx} [Craft Guide]: Period before quote after speech verb ({m.group(0).strip()}) — use a comma instead.")
            # 4. Stray space before punctuation: rigging ,
            for m in re.finditer(r'\b\w+\s+[,;:.!?](?=\s|$)', clean_line):
                issues.append(f"Line {idx} [Craft Guide]: Stray space before punctuation ({m.group(0).strip()}).")
            # 5. Lowercase sentence start after period: hand. his eyeglasses
            for m in re.finditer(r'(\b[A-Za-z.]+)\.\s+([a-z][a-z]+)\b', clean_line):
                prev_tok = (m.group(1) + ".").lower()
                if prev_tok in _abbrev_ok or len(m.group(1)) <= 1:
                    continue
                issues.append(f"Line {idx} [Craft Guide]: Lowercase start after period ({m.group(0).strip()}).")

    return issues

_DIALOGUE_RE = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d')
_PAST_VERBS_RE = re.compile(
    r"\b(was|were|had|did|said|went|came|saw|felt|looked|walked|turned|asked|replied|knew|thought|stood|sat|ran|took|gave|made|found|told)\b",
    re.IGNORECASE,
)
_REGULAR_ED_RE = re.compile(r"\b([a-z]{3,}ed)\b")
_PRESENT_VERBS_RE = re.compile(
    r"\b(is|are|has|does|says|goes|comes|sees|feels|looks|walks|turns|asks|replies|knows|thinks|stands|sits|runs|takes|gives|makes|finds|tells)\b",
    re.IGNORECASE,
)
_FILTER_WORDS_RE = re.compile(
    r"\b(I|he|she|they|we)\s+(saw|heard|felt|noticed|realised|realized|watched|seemed to|appeared to|began to|started to|tried to|decided to)\b",
    re.IGNORECASE,
)
_CRUTCH_RE = re.compile(
    r"\b(suddenly|began to|started to|somehow|literally|basically|actually)\b",
    re.IGNORECASE,
)
_STOPWORDS = {
    "that", "this", "with", "from", "have", "were", "been", "they", "their", "them",
    "there", "then", "than", "when", "what", "where", "which", "while", "about",
    "would", "could", "should", "into", "over", "after", "before", "under", "through",
    "your", "just", "like", "some", "more", "very", "also", "only", "back", "down",
    "even", "still", "much", "here", "such", "each", "most", "both", "many", "well",
    "said", "asked", "went", "came", "made", "know", "will", "does", "didn", "don",
}

def _strip_dialogue(line):
    return _DIALOGUE_RE.sub(" ", line)

def analyze_prose(text, academic_mode=False):
    """Run instant offline grammar, tense, filter/crutch word, repetition, and sentence stats."""
    raw_grammar = check_grammar(text, academic_mode=academic_mode)
    grammar_issues = []
    for item in raw_grammar:
        m = re.match(r"^Line\s+(\d+):\s*(.*)$", item)
        if m:
            grammar_issues.append((int(m.group(1)), m.group(2)))
        else:
            m2 = re.match(r"^Line\s+(\d+)\s+(.*)$", item)
            grammar_issues.append((int(m2.group(1)), m2.group(2)) if m2 else (1, item))

    lines = text.splitlines()
    past_hits = []
    present_hits = []
    craft_issues = []
    word_counts = {}
    total_words = 0
    dialogue_words = 0
    sentence_lens = []
    long_sentences = 0
    paragraphs = 0
    prev_sent_starts = []
    in_code_fence = False

    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence or not stripped:
            continue
        if stripped.startswith("#"):
            continue
        paragraphs += 1
        clean_line = re.sub(r"`[^`]*`", "CODE", stripped)
        dlg_matches = _DIALOGUE_RE.findall(clean_line)
        dialogue_words += sum(len(dm.split()) for dm in dlg_matches)
        total_words += len(clean_line.split())

        narr = _strip_dialogue(clean_line)
        # Tense tallies outside dialogue
        for m in _PAST_VERBS_RE.finditer(narr):
            past_hits.append((idx, m.group(0)))
        for m in _REGULAR_ED_RE.finditer(narr):
            w = m.group(1).lower()
            if w not in _PASSIVE_ADJECTIVES:
                past_hits.append((idx, m.group(1)))
        for m in _PRESENT_VERBS_RE.finditer(narr):
            present_hits.append((idx, m.group(0)))

        # Craft: filter words & crutch words outside dialogue
        for m in _FILTER_WORDS_RE.finditer(narr):
            craft_issues.append((idx, f"Filter/distancing phrase: '{m.group(0)}'"))
        for m in _CRUTCH_RE.finditer(narr):
            craft_issues.append((idx, f"Crutch/filler word: '{m.group(0)}'"))

        # Sentence stats & consecutive sentence-start echo
        for sent in re.split(r"(?<=[.!?])\s+", clean_line):
            sw = sent.split()
            if not sw:
                continue
            sentence_lens.append(len(sw))
            if len(sw) > 35:
                long_sentences += 1
                craft_issues.append((idx, f"Long sentence ({len(sw)} words): '{' '.join(sw[:8])}...'"))
            first_w = re.sub(r"^[^A-Za-z]+|[^A-Za-z]+$", "", sw[0]).lower()
            if first_w:
                prev_sent_starts.append((idx, first_w))
                if len(prev_sent_starts) >= 3 and prev_sent_starts[-1][1] == prev_sent_starts[-2][1] == prev_sent_starts[-3][1]:
                    craft_issues.append((idx, f"Sentence-start echo: 3+ consecutive sentences starting with '{first_w}'"))

        for w in re.findall(r"\b[a-z]{4,}\b", narr.lower()):
            if w not in _STOPWORDS:
                word_counts[w] = word_counts.get(w, 0) + 1

    # Determine dominant narrative tense
    tense_issues = []
    tot_v = len(past_hits) + len(present_hits)
    dominant_tense = "Mixed / Unclear"
    if tot_v >= 6:
        past_ratio = len(past_hits) / tot_v
        if past_ratio >= 0.65:
            dominant_tense = "Past"
            seen_lines = set()
            for ln, verb in present_hits:
                if ln not in seen_lines:
                    seen_lines.add(ln)
                    tense_issues.append((ln, f"Possible present-tense slip ('{verb}') in a past-tense narrative"))
        elif past_ratio <= 0.35:
            dominant_tense = "Present"
            seen_lines = set()
            for ln, verb in past_hits:
                if ln not in seen_lines:
                    seen_lines.add(ln)
                    tense_issues.append((ln, f"Possible past-tense slip ('{verb}') in a present-tense narrative"))

    avg_sent = round(sum(sentence_lens) / len(sentence_lens), 1) if sentence_lens else 0.0
    dlg_pct = int(round((dialogue_words / total_words) * 100)) if total_words > 0 else 0
    top_repeated = sorted([(w, c) for w, c in word_counts.items() if c >= 4], key=lambda x: (-x[1], x[0]))[:8]

    return {
        "grammar_issues": grammar_issues[:60],
        "tense_issues": tense_issues[:40],
        "craft_issues": craft_issues[:60],
        "stats": {
            "words": total_words,
            "sentences": len(sentence_lens),
            "paragraphs": paragraphs,
            "avg_sentence_len": avg_sent,
            "long_sentence_count": long_sentences,
            "dialogue_pct": dlg_pct,
            "dominant_tense": dominant_tense,
            "top_repeated": top_repeated,
        },
    }
