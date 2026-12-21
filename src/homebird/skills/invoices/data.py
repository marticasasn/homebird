"""Registros locales. Importes en céntimos y porcentajes enteros."""
import base64
import hashlib
import json
from datetime import date

from ..studio.data import client, positive, today

NOTICE = "Borrador · No es una factura"
SUMMARY = NOTICE + " · Resumen, no es una declaración fiscal"
EXPENSE = "supplier tax_id date base vat_rate vat total category paid_with".split()
OPTIONAL = {"taxes", "withheld"}


def setup(ctx):
    ctx.db.executescript("""
    CREATE TABLE IF NOT EXISTS invoice_billing(client_id INTEGER PRIMARY KEY, profile TEXT);
    CREATE TABLE IF NOT EXISTS invoice_records(
        id INTEGER PRIMARY KEY, kind TEXT, content TEXT, receipt BLOB);
    """)


def check(condition):
    if not condition:
        raise ValueError(NOTICE)


def text(value):
    check(isinstance(value, str) and value.strip() and len(value) <= 1000 and "\0" not in value)
    value.encode()
    return value.strip()


def day(value):
    check(isinstance(value, str) and date.fromisoformat(value).isoformat() == value)
    return date.fromisoformat(value)


def integer(value, maximum=10**14):
    check(type(value) is int and 0 <= value <= maximum)
    return value


def tax(base, rate):
    return (base * integer(rate, 100) + 50) // 100


def upload(value):
    check(isinstance(value, str) and len(value) <= 12 << 20)
    raw = base64.b64decode(value, validate=True)
    check(len(raw) <= 8 << 20)
    for prefix, ext in [(b"%PDF-", "pdf"), (b"\xff\xd8\xff", "jpeg"), (b"\x89PNG\r\n\x1a\n", "png")]:
        if raw.startswith(prefix):
            return raw, ext
    raise ValueError(NOTICE)


def breakdown(fields):
    rows = fields["taxes"]
    check(isinstance(rows, list) and 1 <= len(rows) <= 200)
    for row in rows:
        check(isinstance(row, dict) and set(row) == {"base", "rate", "vat"})
        check(abs(tax(integer(row["base"]), row["rate"]) - integer(row["vat"])) <= 1)
    for key in ("base", "vat"):
        amount = integer(sum(row[key] for row in rows))
        check(fields.setdefault(key, amount) == amount)
    rates = {row["rate"] for row in rows}
    if len(rates) == 1:
        rate = rates.pop()
        check(fields.setdefault("vat_rate", rate) == rate)
    else:
        check("vat_rate" not in fields)


def proposal(values):
    check(isinstance(values, dict) and not values.keys() - set(EXPENSE) - OPTIONAL)
    fields = {k: v for k, v in values.items() if v is not None}
    check(fields)
    for k, v in fields.items():
        if k == "taxes":
            continue
        if k in ("base", "vat", "total", "withheld"):
            integer(v)
        elif k == "vat_rate":
            integer(v, 100)
        elif k == "date":
            day(v)
        else:
            fields[k] = text(v)
    if "taxes" in fields:
        breakdown(fields)
    elif {"base", "vat", "vat_rate"} <= fields.keys():
        check(abs(tax(fields["base"], fields["vat_rate"]) - fields["vat"]) <= 1)
    withheld = fields.get("withheld", 0)
    if "base" in fields:
        check(withheld <= fields["base"])
    if {"base", "vat"} <= fields.keys():
        net = fields["base"] + fields["vat"] - withheld
        if fields.keys() & OPTIONAL:
            fields.setdefault("total", integer(net))
        if "total" in fields:
            check(abs(net - fields["total"]) <= 1)
    return fields


def expense(values):
    fields = proposal(values)
    required = set(EXPENSE) - ({"vat_rate"} if "taxes" in fields else set())
    check(required <= fields.keys() and values.keys() <= fields.keys())
    return fields


def billing(ctx, cid):
    row = ctx.db.execute("SELECT profile FROM invoice_billing WHERE client_id=?", (positive(cid),)).fetchone()
    check(row)
    return json.loads(row[0])


def set_billing(ctx, cid, values):
    client(ctx, cid)
    check(set(values) == {"name", "tax_id", "address"})
    profile = {k: text(v) for k, v in values.items()}
    ctx.db.execute("INSERT OR REPLACE INTO invoice_billing VALUES(?,?)", (cid, json.dumps(profile)))
    return profile


def income(ctx, values):
    check(set(values) == {"client_id", "lines", "date", "due", "vat_rate", "irpf_rate"})
    check(day(values["due"]) >= day(values["date"]))
    lines = values["lines"]
    check(isinstance(lines, list) and 0 < len(lines) <= 200)
    base, bases = 0, {}
    for line in lines:
        check(isinstance(line, dict) and set(line) - {"vat_rate"} == {"description", "amount"})
        text(line["description"])
        base += integer(line["amount"])
        rate = line.get("vat_rate", values["vat_rate"])  # optional rate for this line
        tax(0, rate)  # rejects a bad rate before it is used as a key
        bases[rate] = bases.get(rate, 0) + line["amount"]
    tax(0, values["vat_rate"])
    vat = sum(tax(amount, rate) for rate, amount in bases.items())  # rounded once per rate
    withheld = tax(base, values["irpf_rate"])
    return values | dict(billing=billing(ctx, values["client_id"]), base=base, vat=vat,
                         withheld=withheld, total=base + vat - withheld, number="", paid=False)


def mixed(row):
    """True when some line carries a VAT rate different from the invoice rate."""
    return any(line.get("vat_rate", row["vat_rate"]) != row["vat_rate"] for line in row.get("lines", ()))


def records(ctx, kind):
    rows = ctx.db.execute("SELECT id,content FROM invoice_records WHERE kind=? ORDER BY id", (kind,))
    return [dict(id=i, **json.loads(content)) for i, content in rows]


def get(ctx, kind, key):
    row = ctx.db.execute("SELECT content FROM invoice_records WHERE kind=? AND id=?",
                         (kind, positive(key))).fetchone()
    check(row)
    return dict(id=key, **json.loads(row[0]))


def receipt(ctx, key):
    row = ctx.db.execute("SELECT receipt FROM invoice_records WHERE id=?", (positive(key),)).fetchone()
    check(row and row[0])
    return row[0]


def status(ctx, item):
    late = (today(ctx) - day(item["due"])).days
    state = "draft"
    if item["number"]:
        state = "paid" if item["paid"] else ("overdue" if late > 0 else "issued_elsewhere")
    return item | dict(state=state, days_late=late if state == "overdue" else 0)


def duplicates(ctx, item):
    if not {"supplier", "date", "total"} <= item.keys():
        return []

    def signature(r):
        return r["supplier"].casefold(), r["date"], r["total"]
    return [r["id"] for r in records(ctx, "expenses")
            if r["id"] != item.get("id") and signature(r) == signature(item)]


def edit_income(ctx, key, values):
    if key is None:
        return income(ctx, values)
    old = get(ctx, "income", key)
    old.pop("id")
    if set(values) == {"paid"}:
        check(old["number"] and type(values["paid"]) is bool)
        return old | values
    if set(values) == {"number"}:
        return old | dict(number=text(values["number"]))
    check(not old["number"])
    fields = ("client_id", "lines", "date", "due", "vat_rate", "irpf_rate")
    return income(ctx, {k: old[k] for k in fields} | values)


def edit_expense(ctx, key, values):
    old = get(ctx, "expenses", key) if key is not None else {}
    fields = {k: old[k] for k in old.keys() & (set(EXPENSE) | OPTIONAL)}
    if "taxes" in values:
        for key in ("base", "vat", "vat_rate"):
            fields.pop(key, None)
    elif "vat_rate" in values:
        fields.pop("taxes", None)
    if values.keys() & OPTIONAL or ("withheld" in fields and values.keys() & {"base", "vat"}):
        fields.pop("total", None)
    body = values.copy()
    if "receipt" in body or not old:
        raw, ext = upload(body.pop("receipt", None))
        info = dict(extension=ext, digest=hashlib.sha256(raw).hexdigest())
    else:
        raw = None
        info = {k: old[k] for k in ("extension", "digest")}
    return expense(fields | body) | info, raw


def save(ctx, payload):
    kind, key, values = (payload[k] for k in ("kind", "id", "values"))
    with ctx.db:
        if kind == "billing":
            return set_billing(ctx, key, values)
        if kind == "expenses":
            item, raw = edit_expense(ctx, key, values)
        else:
            check(kind == "income")
            item, raw = edit_income(ctx, key, values), None
        content = json.dumps(item)
        if key is None:
            key = ctx.db.execute("INSERT INTO invoice_records(kind,content,receipt) VALUES(?,?,?)",
                                 (kind, content, raw)).lastrowid
        else:
            ctx.db.execute("UPDATE invoice_records SET content=?,receipt=coalesce(?,receipt) WHERE id=?",
                           (content, raw, key))
    return item | dict(id=key)


def delete(ctx, payload):
    kind, key = payload["kind"], payload["id"]
    check(kind in ("expenses", "income"))
    with ctx.db:
        cursor = ctx.db.execute("""
            DELETE FROM invoice_records WHERE kind=? AND id=?
            AND (kind='expenses' OR json_extract(content,'$.number')='')
        """, (kind, positive(key)))
        check(cursor.rowcount == 1)
    return dict(ok=True)


def quarter(ctx, year, quarter):
    check(integer(year, 9999) and integer(quarter, 4))

    def selected(kind):
        return [r for r in records(ctx, kind) if r["date"][:4] == f"{year:04}"
                and (int(r["date"][5:7]) - 1) // 3 + 1 == quarter]

    sales = [r for r in selected("income") if r["number"]]
    costs = selected("expenses")
    totals = dict(income=sum(r["base"] for r in sales), expenses=sum(r["base"] for r in costs),
                  vat_charged=sum(r["vat"] for r in sales), vat_paid=sum(r["vat"] for r in costs),
                  withheld=sum(r["withheld"] for r in sales))
    if any("withheld" in r for r in costs):
        totals["expense_withheld"] = sum(r.get("withheld", 0) for r in costs)
    return dict(notice=SUMMARY, year=year, quarter=quarter, totals=totals, sales=sales, costs=costs)
