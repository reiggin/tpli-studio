"""Fix capitalization on names and addresses that arrived ALL CAPS or all lowercase.

Only text that is entirely upper case or entirely lower case is touched. Anything
with mixed case (McDonald, DeLuca, iPhone) was typed on purpose and is left alone.
"""
import re

SUFFIXES = {"ii", "iii", "iv", "v", "vi", "jr", "sr", "md", "dds", "phd", "cpa", "esq"}
SUFFIX_FORM = {"jr": "Jr", "sr": "Sr", "phd": "PhD"}
DIRECTIONS = {"n", "s", "e", "w", "ne", "nw", "se", "sw"}
UPPER_WORDS = {"po", "nc", "sc", "va", "ga", "tn", "fl", "us", "usa", "rr", "hc"}
STATES = {
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "dc", "fl", "ga", "hi", "id", "il", "in", "ia", "ks", "ky",
    "la", "me", "md", "ma", "mi", "mn", "ms", "mo", "mt", "ne", "nv", "nh", "nj", "nm", "ny", "nc", "nd", "oh",
    "ok", "or", "pa", "ri", "sc", "sd", "tn", "tx", "ut", "vt", "va", "wa", "wv", "wi", "wy",
}
TOKEN = re.compile(r"[A-Za-z0-9']+|[^A-Za-z0-9']+")


def needs_fix(text):
    """True when every letter is upper case, or every letter is lower case."""
    letters = [c for c in text or "" if c.isalpha()]
    if len(letters) < 2:
        return False
    return all(c.isupper() for c in letters) or all(c.islower() for c in letters)


def _cap(word):
    """Capitalize one word, handling O'Brien, D'Angelo and Mc/Mac names."""
    w = word.lower()
    if "'" in w:
        head, _, tail = w.partition("'")
        if len(head) == 1 and tail:
            return head.upper() + "'" + tail.capitalize()
        return w.capitalize()
    if w.startswith("mc") and len(w) > 3:
        return "Mc" + w[2:].capitalize()
    return w.capitalize()


def fix_name(text):
    if not needs_fix(text):
        return text
    out = []
    for tok in TOKEN.findall(text):
        if not tok[0].isalnum() and tok[0] != "'":
            out.append(tok)
            continue
        low = tok.lower()
        if low in SUFFIXES:
            out.append(SUFFIX_FORM.get(low, low.upper()))
        elif len(tok) == 1:
            out.append(tok.upper())  # middle initial
        else:
            out.append(_cap(tok))
    return "".join(out)


def fix_address(text):
    if not needs_fix(text):
        return text
    toks = TOKEN.findall(text)
    words = [i for i, t in enumerate(toks) if t[0].isalnum() or t[0] == "'"]
    out = list(toks)
    for n, i in enumerate(words):
        tok, low = toks[i], toks[i].lower()
        nxt = toks[words[n + 1]] if n + 1 < len(words) else ""
        if any(c.isdigit() for c in tok):
            m = re.fullmatch(r"(\d+)(st|nd|rd|th)", low)
            out[i] = m.group(1) + m.group(2) if m else tok.upper()  # 1st, 2nd; 12B, 4A
        elif low in DIRECTIONS or low in UPPER_WORDS:
            out[i] = tok.upper()
        elif low in STATES and "," in text and (nxt[:1].isdigit() or n == len(words) - 1):
            out[i] = tok.upper()  # the state right before the ZIP, or at the very end
        else:
            out[i] = _cap(tok)
    return "".join(out)
