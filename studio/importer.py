"""Contacts from a CSV file: read it, guess which column is which, then
import with the columns the person confirmed."""
import csv
import io
import re
from datetime import date

from .models import Contact, Suppression
from .textcase import fix_address, fix_name

MAX_BYTES = 3 * 1024 * 1024
MAX_ROWS = 5000

# Portal fields a CSV column can fill, in the order the matching screen lists them.
FIELDS = [
    ("", "Skip this column"),
    ("name", "Full name"),
    ("first_name", "First name"),
    ("last_name", "Last name"),
    ("company", "Company"),
    ("kind", "Type (client, vendor...)"),
    ("email", "Email"),
    ("phone", "Phone"),
    ("address", "Full address"),
    ("street", "Street"),
    ("city", "City"),
    ("state", "State"),
    ("zip", "ZIP code"),
    ("birthday", "Birthday"),
    ("newsletter", "Newsletter sign-up (yes/no)"),
    ("notes", "Notes"),
]
FIELD_KEYS = {k for k, _ in FIELDS if k}

# Header words that point to each field. Checked after lowercasing and removing punctuation.
GUESSES = [
    ("first_name", ["first name", "firstname", "first", "given name"]),
    ("last_name", ["last name", "lastname", "last", "surname", "family name"]),
    ("name", ["name", "full name", "fullname", "contact", "contact name", "client", "client name", "display name"]),
    ("company", ["company", "business", "organization", "organisation", "company name", "firm"]),
    ("kind", ["type", "contact type", "category", "kind", "role"]),
    ("email", ["email", "e mail", "email address", "primary email", "email 1"]),
    ("phone", ["phone", "phone number", "mobile", "cell", "mobile phone", "cell phone", "telephone", "primary phone", "phone 1"]),
    ("address", ["address", "full address", "mailing address", "home address"]),
    ("street", ["street", "street address", "address 1", "address line 1", "address1"]),
    ("city", ["city", "town"]),
    ("state", ["state", "province", "st"]),
    ("zip", ["zip", "zip code", "zipcode", "postal code", "postcode"]),
    ("birthday", ["birthday", "birth date", "birthdate", "date of birth", "dob", "bday"]),
    ("newsletter", ["newsletter", "subscribed", "opt in", "optin", "email opt in", "marketing"]),
    ("notes", ["notes", "note", "comments", "description"]),
]


def clean_header(h):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (h or "").lower())).strip()


# When no exact match: a word inside the header that points to a field. First match wins.
CONTAINS = [("email", ["email", "e mail"]), ("phone", ["phone", "mobile", "cell"]), ("birthday", ["birth", "bday"]),
            ("zip", ["zip", "postal"]), ("first_name", ["first"]), ("last_name", ["last", "surname"]),
            ("company", ["company", "business", "organization"]), ("street", ["street"]), ("city", ["city"]),
            ("newsletter", ["newsletter", "subscri"]), ("notes", ["note"])]


def guess_field(header):
    h = clean_header(header)
    for key, words in GUESSES:
        if h in words:
            return key
    for key, words in CONTAINS:
        if any(w in h for w in words):
            return key
    return ""


def read_csv(raw_bytes):
    """Return (headers, rows) or raise ValueError with a plain message."""
    if len(raw_bytes) > MAX_BYTES:
        raise ValueError("That file is over 3 MB. Split it into smaller files.")
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = [r for r in reader if any((c or "").strip() for c in r)]
    if len(rows) < 2:
        raise ValueError("The file needs a header row and at least one contact.")
    headers = [h.strip() or f"Column {i + 1}" for i, h in enumerate(rows[0])]
    body = rows[1:]
    if len(body) > MAX_ROWS:
        raise ValueError(f"That file has {len(body):,} rows. The limit is {MAX_ROWS:,} at a time.")
    width = len(headers)
    body = [(r + [""] * width)[:width] for r in body]
    return headers, body


MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"], 1)}


def parse_birthday(value):
    """Many shapes: 1980-05-17, 05/17/1980, 5/17/80, 5/17, May 17, May 17 1980, 17-May. None if unreadable."""
    v = (value or "").strip().lower().replace(",", " ")
    if not v:
        return None
    v = re.sub(r"\s+", " ", v)
    try:
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ t].*)?", v)
        if m:
            return date(int(m[1]), int(m[2]), int(m[3]))
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?", v)
        if m:
            year = Contact.NO_YEAR
            if m[3]:
                year = int(m[3])
                if year < 100:
                    year += 1900 if year > (date.today().year % 100) else 2000
            return date(year, int(m[1]), int(m[2]))
        m = re.fullmatch(r"([a-z]+)\.? (\d{1,2})(?:st|nd|rd|th)?(?: (\d{4}))?", v)
        if m and m[1][:3] in [k[:3] for k in MONTHS]:
            month = next(n for k, n in MONTHS.items() if k[:3] == m[1][:3])
            return date(int(m[3]) if m[3] else Contact.NO_YEAR, month, int(m[2]))
        m = re.fullmatch(r"(\d{1,2})[ -]([a-z]+)(?:[ -](\d{4}))?", v)
        if m and m[2][:3] in [k[:3] for k in MONTHS]:
            month = next(n for k, n in MONTHS.items() if k[:3] == m[2][:3])
            return date(int(m[3]) if m[3] else Contact.NO_YEAR, month, int(m[1]))
    except ValueError:
        return None
    return None


def parse_kind(value, default):
    v = clean_header(value)
    for k, label in Contact.Kind.choices:
        if v in (k, label.lower(), label.lower() + "s"):
            return k
    synonyms = {"customer": "client", "homeowner": "client", "sub": "contractor", "subcontractor": "contractor",
                "gc": "contractor", "builder": "contractor", "supplier": "vendor", "showroom": "vendor",
                "tradesman": "trade", "installer": "trade", "electrician": "trade", "plumber": "trade",
                "painter": "trade"}
    return synonyms.get(v, default)


def truthy(value):
    return clean_header(value) in ("yes", "y", "true", "1", "x", "subscribed", "opted in", "opt in")


def build_contact(row, mapping, default_kind):
    """Turn one CSV row into contact fields, using {column index: field key}."""
    vals = {}
    for idx, key in mapping.items():
        cell = (row[idx] or "").strip()
        if not cell:
            continue
        if key in vals and key in ("notes",):
            vals[key] += "\n" + cell
        else:
            vals.setdefault(key, cell)
    name = vals.get("name") or " ".join(x for x in [vals.get("first_name"), vals.get("last_name")] if x)
    address = vals.get("address") or ", ".join(x for x in [
        vals.get("street"), vals.get("city"),
        " ".join(y for y in [vals.get("state"), vals.get("zip")] if y)] if x)
    data = {
        "name": fix_name(name.strip())[:160],
        "company": vals.get("company", "")[:160],
        "kind": parse_kind(vals.get("kind", ""), default_kind) if vals.get("kind") else default_kind,
        "email": vals.get("email", "").lower()[:254],
        "phone": vals.get("phone", "")[:40],
        "address": fix_address(address)[:255],
        "notes": vals.get("notes", ""),
        "newsletter_opt_in": truthy(vals.get("newsletter", "")),
    }
    problems = []
    if vals.get("birthday"):
        bday = parse_birthday(vals["birthday"])
        if bday:
            data["birthday"] = bday
        else:
            problems.append(f"birthday “{vals['birthday']}” not understood, left blank")
    if data["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", data["email"]):
        problems.append(f"email “{data['email']}” looks wrong, left blank")
        data["email"] = ""
    if not data["name"]:
        data["name"] = data["company"] or data["email"]
    return data, problems


def run_import(headers, rows, mapping, default_kind, duplicates):
    """duplicates: 'skip' leaves an existing contact alone; 'fill' fills its blank fields.
    A contact counts as existing when its email matches, or, with no email, its name and phone match."""
    result = {"created": 0, "updated": 0, "skipped": [], "notes": []}
    seen_emails = set()
    blocked = set(Suppression.objects.values_list("email", flat=True))
    for n, row in enumerate(rows, start=2):  # row 1 is the header
        data, problems = build_contact(row, mapping, default_kind)
        if data.get("newsletter_opt_in") and data.get("email") and data["email"].lower() in blocked:
            data["newsletter_opt_in"] = False  # they unsubscribed; an old spreadsheet doesn't sign them back up
        label = data["name"] or f"Row {n}"
        if not data["name"]:
            result["skipped"].append(f"Row {n}: no name, company or email")
            continue
        existing = None
        if data["email"]:
            if data["email"] in seen_emails:
                result["skipped"].append(f"Row {n} ({label}): same email as an earlier row in the file")
                continue
            seen_emails.add(data["email"])
            existing = Contact.objects.filter(email__iexact=data["email"]).first()
        elif data["phone"]:
            existing = Contact.objects.filter(name__iexact=data["name"], phone=data["phone"]).first()
        if existing:
            if duplicates == "fill":
                changed = []
                for f, v in data.items():
                    if f == "newsletter_opt_in":
                        if v and not existing.newsletter_opt_in:
                            existing.newsletter_opt_in = True
                            changed.append(f)
                    elif v and not getattr(existing, f):
                        setattr(existing, f, v)
                        changed.append(f)
                if changed:
                    existing.save(update_fields=changed)
                    result["updated"] += 1
                else:
                    result["skipped"].append(f"Row {n} ({label}): already in Contacts, nothing new")
            else:
                result["skipped"].append(f"Row {n} ({label}): already in Contacts")
            continue
        Contact.objects.create(**data)
        result["created"] += 1
        for p in problems:
            result["notes"].append(f"Row {n} ({label}): {p}")
    return result
