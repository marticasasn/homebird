"""Documentos de trabajo y exportación autorizada."""
import csv
import hashlib
import json
import tempfile
from html import escape
from pathlib import Path

from ...core.skills import Skill
from . import data


def euros(cents):
    return f"{cents // 100},{cents % 100:02} €"


def page(item):
    client = item["billing"]
    mixed = data.mixed(item)
    def own(line):
        return f" (IVA {line['vat_rate']} %)" if mixed and "vat_rate" in line else ""
    rows = "".join(f'<tr><td>{escape(line["description"])}{own(line)}</td>'
                   f'<td>{euros(line["amount"])}</td></tr>' for line in item["lines"])
    rate = "varios tipos" if mixed else f"{item['vat_rate']} %"
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><title>{data.NOTICE}</title>
    <h1>{data.NOTICE}</h1><p>{escape(client['name'])} · {escape(client['tax_id'])}
    <br>{escape(client['address'])}</p><p>Fecha {escape(item['date'])} · Vence {escape(item['due'])}</p>
    <p>Referencia externa {escape(item['number'])}</p>
    <table><thead><tr><th>Concepto</th><th>Importe</th></tr></thead><tbody>{rows}</tbody></table>
    <p>Base {euros(item['base'])}<br>IVA ({rate}) +{euros(item['vat'])}
    <br>IRPF ({item['irpf_rate']} %) −{euros(item['withheld'])}</p>
    <h2>Total {euros(item['total'])}</h2><footer>{data.NOTICE}</footer></html>"""


def reminder(item):
    data.check(item["number"] and not item["paid"])
    return (f"{data.NOTICE}\nHola, tengo pendiente el cobro de {euros(item['total'])} "
            f"con referencia {item['number']} y vencimiento {item['due']}. "
            "¿Podríais confirmarme la fecha de pago? Gracias.")


def safe(value):
    if isinstance(value, str) and value.lstrip().lstrip("\ufeff").lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def filename(row):
    return f"borrador-{row['id']}.{row['extension']}"


def write_csv(folder, report):
    with (folder / "borrador.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
        writer.writerow([data.SUMMARY, "fecha", "nombre", "NIF", "referencia", "base_cent",
                         "IVA_%", "IVA_cent", "IRPF_%", "IRPF_cent", "total_cent",
                         "categoría", "medio_pago", "IVA_desglose", "justificante"])
        for row in report["sales"] + report["costs"]:
            sale = "billing" in row
            party = row.get("billing", row)
            writer.writerow(map(safe, [
                "Ingreso" if sale else "Gasto", row["date"], party.get("name", party.get("supplier")),
                party["tax_id"], row.get("number", ""), row["base"], "mixto" if data.mixed(row) else row.get("vat_rate", ""), row["vat"],
                row.get("irpf_rate", ""), row.get("withheld", ""), row["total"],
                row.get("category", ""), row.get("paid_with", ""),
                json.dumps(row["taxes"]) if "taxes" in row else "", "" if sale else filename(row)]))


def root(ctx):
    path = Path(ctx.options.get("export_dir", ""))
    data.check(path.is_absolute() and path.is_dir())
    path = path.resolve(strict=True)
    data.check(path.parent != path)
    return path


def propose(ctx, body, owner):
    report = data.quarter(ctx, **body)
    destination = str(root(ctx))
    # The web app parses this exact line to show it in the user's language (see approvals.js).
    preview = (f"{data.SUMMARY}\nExportar {report['year']} T{report['quarter']}: "
               f"CSV con datos fiscales de {len(report['sales'])} ingresos y "
               f"{len(report['costs'])} gastos con sus justificantes")
    return ctx.propose("invoices", "export", dict(report=report, destination=destination), preview, owner)


def export(ctx, payload):
    report = payload["report"]
    destination = root(ctx)
    data.check(str(destination) == payload["destination"])
    data.check(report == data.quarter(ctx, report["year"], report["quarter"]))
    folder = Path(tempfile.mkdtemp(prefix=f"borrador-{report['year']}-T{report['quarter']}-", dir=destination))
    receipts = folder / "justificantes"
    receipts.mkdir(mode=0o700)
    for row in report["costs"]:
        raw = data.receipt(ctx, row["id"])
        data.check(hashlib.sha256(raw).hexdigest() == row["digest"])
        with (receipts / filename(row)).open("xb") as stream:
            stream.write(raw)
    write_csv(folder, report)
    return f"{data.SUMMARY} · {folder.name}"


SKILL = Skill("invoices", setup=data.setup, local_actions=frozenset({"save", "delete"}),
              executors={"save": data.save, "delete": data.delete, "export": export})
