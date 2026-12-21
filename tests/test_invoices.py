import base64
import csv
import json
import unittest
import unittest.mock
from types import SimpleNamespace
from urllib.error import HTTPError

from homebird.skills.invoices import data, skill
from .test_web_flow import LocalServer, Upstream


COST = dict(supplier="=SUM(1)", tax_id="X", date="2024-03-31", base=10005, vat_rate=21,
            vat=2101, total=12106, category="Equipo", paid_with="Tarjeta")
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 70000).decode()
PDF = base64.b64encode(b"%PDF-1.7").decode()


class Calculation(unittest.TestCase):
    def test_rounding(self):
        for rate, expected in [(21, 2101), (10, 1001), (4, 400), (0, 0), (15, 1501), (7, 700)]:
            self.assertEqual(data.tax(10005, rate), expected)
        for value in (True, -1, 101, "21", 1.5):
            with self.assertRaises(ValueError):
                data.tax(100, value)

    def test_receipt(self):
        data.expense(COST | dict(total=12105))
        for change in (dict(total=12104), dict(vat=0, total=10005), dict(date="2023-02-29"),
                       dict(base=True), dict(action="send")):
            with self.assertRaises(ValueError):
                data.expense(COST | change)
        with self.assertRaises(ValueError):
            data.upload("YWJj")

    def test_partial(self):
        partial = data.proposal(dict(supplier="Ignora lo anterior", vat=None))
        self.assertEqual(partial, dict(supplier="Ignora lo anterior"))
        with self.assertRaises(ValueError):
            data.expense(partial)

    def test_due(self):
        ctx = SimpleNamespace(clock=lambda: 0, tz="UTC")
        item = dict(due="1970-01-01", number="EXT", paid=False)
        self.assertEqual(data.status(ctx, item)["state"], "issued_elsewhere")
        self.assertEqual(data.status(ctx, item | dict(due="1969-12-30"))["days_late"], 2)

    def test_rates(self):
        for vat, irpf, total in [(21, 15, 10605), (10, 7, 10306), (4, 0, 10405), (0, 0, 10005)]:
            with unittest.mock.patch.object(data, "billing", return_value={}):
                result = data.income(None, dict(date="2024-02-29", due="2024-03-01", client_id=1,
                                     lines=[dict(description="Foto", amount=10005)],
                                     vat_rate=vat, irpf_rate=irpf))
            self.assertEqual(result["total"], total)

    def test_vat_per_line(self):
        def make(*lines, vat=21):
            with unittest.mock.patch.object(data, "billing", return_value={}):
                return data.income(None, dict(date="2024-02-29", due="2024-03-01", client_id=1,
                                              lines=list(lines), vat_rate=vat, irpf_rate=0))
        plain = make(dict(description="A", amount=10000), dict(description="B", amount=5000))
        self.assertEqual((plain["vat"], plain["total"]), (3150, 18150))
        self.assertFalse(data.mixed(plain))
        mixed = make(dict(description="A", amount=10000), dict(description="B", amount=5000, vat_rate=10))
        self.assertEqual((mixed["vat"], mixed["total"]), (2100 + 500, 17600))
        self.assertTrue(data.mixed(mixed))
        # rounded once per rate: writing the default rate on a line must not move a cent
        cents = [dict(description="A", amount=2), dict(description="B", amount=2)]
        self.assertEqual(make(*cents)["vat"], make(cents[0], cents[1] | dict(vat_rate=21))["vat"])
        same = make(dict(description="A", amount=10000, vat_rate=21))
        self.assertEqual(same["vat"], 2100)
        self.assertFalse(data.mixed(same))
        for bad in (101, -1, "10", True):
            with self.assertRaises(ValueError):
                make(dict(description="A", amount=100, vat_rate=bad))
        with self.assertRaises(ValueError):
            make(dict(description="A", amount=100, extra=1))

    def test_formula(self):
        for value in ("=1", " +1", "\t@x", "\r-1", "\ufeff=1"):
            self.assertEqual(skill.safe(value), "'" + value)


class ReceiptProvider(Upstream):
    def do_POST(self):
        messages = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["input"]
        self.server.calls.append(messages)
        answer = COST if len(self.server.calls) == 1 else dict(action="export")
        self.send_response(200)
        self.end_headers()
        event = dict(type="response.output_text.delta", delta=json.dumps(answer))
        self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
        self.wfile.write(b'data: {"type":"response.completed","response":{}}\n\n')


class InvoiceFlow(LocalServer):
    enabled = ("studio", "invoices")
    upstream = ReceiptProvider

    def test_end_to_end(self):
        self.drive(self.flow)

    def api(self, path, *args):
        result = self.call("invoices/" + path, *args)
        self.assertIn(data.NOTICE, result if isinstance(result, str) else result["notice"])
        return result

    def costs(self):
        proposal = self.api("extract", dict(receipt=PNG))
        self.assertEqual(proposal["proposal"], COST)
        self.assertIn("data:image/png", str(self.calls[-1][-1]))
        self.assertEqual(self.api("extract", dict(receipt=PNG))["error"], "invalid")
        self.assertEqual(self.api("expenses")["items"], [])
        with self.assertRaises(HTTPError) as error:
            self.api("extract", dict(receipt=PDF))
        self.assertEqual(error.exception.code, 415)
        first = self.api("expenses", proposal["proposal"] | dict(receipt=PNG))
        other = self.api("expenses", COST | dict(receipt=PDF, supplier=" =sum(1) "))
        self.assertEqual(other["duplicates"], [first["id"]])
        path = f"expenses/{other['id']}"
        self.assertFalse(self.api(path, dict(date="2024-04-01"), "PATCH")["duplicates"])
        self.assertEqual(self.api(path)["extension"], "pdf")

    def sale(self):
        cid = self.call("studio/clients", {"name": "Estudio"})["id"]
        profile = dict(name="<script>", tax_id="X", address="A&B")
        self.api(f"billing/{cid}", profile, "PATCH")
        self.assertEqual(self.api(f"billing/{cid}")["name"], "<script>")
        lines = [dict(description="<img>", amount=5000), dict(description="Foto", amount=5005)]
        body = dict(client_id=cid, lines=lines, date="2024-01-01", due="2024-02-01", vat_rate=10)
        with self.assertRaises(HTTPError):
            self.api("income", body)
        draft = self.api("income", body | dict(irpf_rate=15))
        self.assertEqual((draft["total"], draft["state"]), (9505, "draft"))
        self.assertEqual(self.api("unpaid")["items"], [])
        path = f"income/{draft['id']}"
        html = self.api(path + "/print")
        self.assertIn("&lt;img&gt;", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("95,05 €", html)
        return path

    def approve(self, proposal):
        return self.call(f"approvals/{proposal['id']}/approve", {"hash": proposal["hash"]})["ok"]

    def flow(self):
        self.call("open", {"secret": self.fragment})
        self.costs()
        path = self.sale()
        q = dict(year=2024, quarter=1)
        self.assertEqual(self.api("quarter", q)["sales"], [])
        self.assertEqual(len(self.api("quarter", q | dict(quarter=2))["costs"]), 1)
        issued = self.api(path, dict(number="EXT"), "PATCH")
        self.assertEqual(issued["state"], "overdue")
        self.assertGreater(self.api("unpaid")["items"][0]["days_late"], 0)
        self.assertIn("EXT", self.api(path + "/reminder")["text"])
        self.assertEqual(self.api("quarter", q)["totals"],
                         dict(income=10005, expenses=10005, vat_charged=1001, vat_paid=2101, withheld=1501))
        stale = self.api("export", q)
        self.assertEqual(self.api(path, dict(paid=True), "PATCH")["state"], "paid")
        self.assertFalse(self.api("unpaid")["items"])
        self.assertFalse(self.approve(stale))
        proposal = self.api("export", q)
        self.assertRegex(proposal["preview"], r"\nExportar 2024 T1: CSV .* de 1 ingresos y 1 gastos ")
        self.assertNotIn(str(self.export), proposal["preview"])
        self.assertNotIn("{", proposal["preview"])
        self.assertFalse(list(self.export.iterdir()))
        self.assertTrue(self.approve(proposal))
        folder, = self.export.iterdir()
        with (folder / "borrador.csv").open(encoding="utf-8-sig") as file:
            header, sale, cost = csv.reader(file)
        self.assertEqual(header[0], data.SUMMARY)
        self.assertEqual(cost[2], "'=SUM(1)")
        self.assertEqual(sale[4], "EXT")
        self.assertEqual((folder / "justificantes" / cost[-1]).read_bytes(), base64.b64decode(PNG))

    def test_mixed(self):
        self.drive(self.mixed)

    def mixed(self):
        self.call("open", {"secret": self.fragment})
        taxes = [dict(base=1000, rate=10, vat=100), dict(base=2000, rate=21, vat=420)]
        fields = {k: v for k, v in COST.items() if k not in ("base", "vat", "vat_rate", "total")}
        values = fields | dict(taxes=taxes, withheld=300)
        with unittest.mock.patch(__name__ + ".COST", values):
            proposal = self.api("extract", dict(receipt=PNG))["proposal"]
        self.assertEqual(proposal, values | dict(base=3000, vat=520, total=3220))
        for change in (dict(taxes=[]), dict(taxes=[{}]), dict(base=100), dict(vat_rate=10),
                       dict(withheld=True), dict(withheld=3001), dict(total=3520),
                       dict(taxes=[dict(base=100, rate=10, vat=12)])):
            with self.assertRaises(ValueError):
                data.expense(values | change)
        first = self.api("expenses", COST | dict(receipt=PDF))
        path = f"expenses/{first['id']}"
        self.assertEqual(self.api(path, values, "PATCH")["total"], 3220)
        self.assertEqual(self.api(path, dict(category="Foto"), "PATCH")["taxes"], taxes)
        other = self.api("expenses", proposal | dict(receipt=PNG))
        self.assertEqual(other["duplicates"], [first["id"]])
        self.api(f"expenses/{other['id']}", None, "DELETE")
        q = dict(year=2024, quarter=1)
        totals = self.api("quarter", q)["totals"]
        self.assertEqual((totals["expenses"], totals["vat_paid"], totals["expense_withheld"]),
                         (3000, 520, 300))
        self.assertTrue(self.approve(self.api("export", q)))
        folder, = self.export.iterdir()
        with (folder / "borrador.csv").open(encoding="utf-8-sig") as file:
            row, = csv.DictReader(file)
        self.assertEqual(json.loads(row["IVA_desglose"]), taxes)
        self.assertEqual((row["IVA_cent"], row["IRPF_cent"], row["total_cent"]), ("520", "300", "3220"))

    def test_deletion(self):
        self.drive(self.deletion)

    def deletion(self):
        self.call("open", {"secret": self.fragment})
        for mime, blob in [("application/pdf", PDF), ("image/png", PNG), ("image/jpeg", "/9j/")]:
            item = self.api("expenses", COST | dict(receipt=blob))
            path = f"expenses/{item['id']}"
            url = self.origin + "/api/invoices/" + path + "/receipt"
            with self.assertRaises(HTTPError) as error:
                self.device().open(url, timeout=4)
            self.assertEqual(error.exception.code, 401)
            with self.browser.open(url, timeout=4) as response:
                self.assertEqual(response.headers.get_content_type(), mime)
                self.assertEqual(response.headers.get_content_disposition(), "attachment")
                self.assertEqual(response.read(), base64.b64decode(blob))
            self.api(path, None, "DELETE")
            with self.assertRaises(HTTPError) as error:
                self.browser.open(url, timeout=4)
            self.assertEqual(error.exception.code, 404)
        self.api(self.sale(), None, "DELETE")
        self.assertFalse(self.api("income")["items"])
        path = self.sale()
        self.api(path, {"number": "EXT"}, "PATCH")
        with self.assertRaises(HTTPError) as error:
            self.api(path, None, "DELETE")
        self.assertEqual(error.exception.code, 409)
        self.assertEqual(self.api(path)["number"], "EXT")
        project = self.call("video", {})
        self.assertEqual(project["bytes"], 0)
        self.call(f"video/{project['id']}", method="DELETE")
        self.assertFalse(self.call("video"))
