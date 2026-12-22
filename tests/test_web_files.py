import re
import unittest
from pathlib import Path

from homebird.channels.web import CSP, FILES, WEB
from tests.test_web import WebTests as Base

LANGS = ("ca", "es", "en")
JS = WEB / "js"


def tables():
    source = (JS / "texts.js").read_text(encoding="utf-8")
    result = {}
    for lang, body in re.findall(r"// @lang (\w+)\nconst \w+ = \{\n(.*?)\n\};", source, re.S):
        result[lang] = dict(re.findall(r'^  "([\w.]+)": (".*"),$', body, re.M))
    return result


class Files(Base):
    def test_every_file_is_served_with_its_type(self):
        for path, (name, mime) in FILES.items():
            body = self.call(path)
            self.assertEqual(body, (WEB / name).read_bytes(), path)
            self.assertIn("Content-Type: " + mime, self.headers)

    def test_list_matches_the_folder(self):
        on_disk = {str(p.relative_to(WEB)) for p in WEB.rglob("*") if p.is_file()}
        self.assertEqual(on_disk, {name for name, _ in FILES.values()})

    def test_csp(self):
        self.call("/")
        self.assertIn("Content-Security-Policy: " + CSP, self.headers)
        self.assertNotIn("unsafe", CSP)
        for rule in ("default-src 'none'", "script-src 'self'", "style-src 'self'",
                     "font-src 'self'", "manifest-src 'self'", "img-src 'self' blob:", "media-src 'self'",
                     "frame-ancestors 'none'"):
            self.assertIn(rule, CSP)

    def test_no_traversal_or_unlisted_paths(self):
        for path in ("/../pyproject.toml", "/js/../../core/web.py", "/%2e%2e/x", "/js/%2e%2e/main.js",
                     "/js/main.js?x=1", "/js/", "/web/app.css", "/app.css/", "/js/screens/nope.js",
                     "/index.html", "/js/texts.js%00"):
            self.call(path, status=401)  # unlisted: falls to the API, which wants a session
        self.pair()
        for path in ("/../pyproject.toml", "/js/main.js?x=1", "/index.html", "/js/screens/nope.js"):
            self.call(path, status=404)

    def test_wide_layouts_are_not_flattened_by_the_single_column_rule(self):
        css = (WEB / "app.css").read_text(encoding="utf-8")
        shared = re.search(r"([^{}]*\.errbox)\s*\{\s*grid-template-columns", css)
        self.assertTrue(shared)
        for name in (".today-grid", ".week", ".editor"):
            self.assertNotIn(name + ",", shared.group(1) + ",", name)
            self.assertRegex(css, r"@media \(max-width: [\d.]+px\) \{[^}]*" + re.escape(name) + r"[^{}]*\{ grid-template-columns")

    def test_video_hint_names_the_calendar_when_there_is_no_post_to_pick(self):
        source = (JS / "screens/video.js").read_text(encoding="utf-8")
        self.assertIn("video.attach.no_posts", source)
        for lang, table in tables().items():
            self.assertIn("video.attach.no_posts", table, lang)

    def test_page_has_no_inline_code_or_style(self):
        page = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(page, r"<script(?![^>]*\bsrc=)")
        self.assertNotIn("<style", page)
        self.assertNotRegex(page, r"\sstyle=|\son\w+=")
        for name in list(JS.rglob("*.js")):
            code = name.read_text(encoding="utf-8")
            self.assertNotIn("innerHTML", code, name)
            self.assertNotIn("insertAdjacentHTML", code, name)
            self.assertNotRegex(code, r"\bstyle:\s", name.name)
            self.assertNotIn("eval(", code, name)

    def test_manifest_icons_exist(self):
        manifest = (WEB / "manifest.webmanifest").read_text()
        for src in re.findall(r'"src": "(/[^"]+)"', manifest):
            self.assertIn(src, FILES)

    def test_languages_have_the_same_keys_and_placeholders(self):
        found = tables()
        self.assertEqual(tuple(found), LANGS)
        keys = set(found["ca"])
        self.assertGreater(len(keys), 250)
        for lang in LANGS:
            self.assertEqual(set(found[lang]), keys, lang)
        holes = lambda s: sorted(re.findall(r"\{(\w+)\}", s))
        for key in keys:
            self.assertEqual(holes(found["ca"][key]), holes(found["es"][key]), key)
            self.assertEqual(holes(found["ca"][key]), holes(found["en"][key]), key)
            for lang in LANGS:
                self.assertNotIn(found[lang][key], ('""',), key)

    def test_every_key_used_in_the_code_exists(self):
        keys = set(tables()["ca"])
        used = set()
        for name in JS.rglob("*.js"):
            used |= set(re.findall(r"\bt\(\s*[\"']([\w.]+)[\"']", name.read_text(encoding="utf-8")))
        self.assertEqual(sorted(used - keys), [])
        for code in ("login_needed", "plan_limit", "plan_not_eligible", "offline", "other"):
            self.assertIn(f"err.{code}.title", keys)
            self.assertIn(f"err.{code}.text", keys)
        for state in ("idea", "draft", "ready", "client_ok", "published"):
            self.assertIn(f"status.{state}", keys)
        for kind in ("reel", "photo", "carousel", "story"):
            self.assertIn(f"type.{kind}", keys)

    def test_every_coded_notice_has_a_human_text_and_the_page_never_paints_json(self):
        keys = set(tables()["ca"])
        written = set()
        for name in (WEB.parent / "core").glob("*.py"):
            written |= set(re.findall(r"code=\"(\w+)\"", name.read_text(encoding="utf-8")))
        self.assertTrue({"ideas_ready", "quota_"} <= written)  # quota_ + level
        for code in ("quota_low", "quota_out", "ideas_ready"):
            self.assertIn(f"notice.{code}", keys)
        today = (JS / "screens" / "today.js").read_text(encoding="utf-8")
        self.assertNotIn("}, m.text)", today)
        self.assertIn("noticeText(m)", today)
        for engine in ("chatgpt", "claude_cli", "ollama", "openai", "fake", "other"):
            self.assertIn(f"engine.{engine}", keys)

    def test_invoice_pages_never_print_null_and_the_long_notice_is_dismissible(self):
        # append() and replaceChildren() print null as a word: screens go through fill(), which skips it
        for path in JS.rglob("*.js"):
            code = path.read_text(encoding="utf-8")
            self.assertNotRegex(code, r"clear\(\w+\)\.append\(", path.name)
            if path.name != "dom.js":
                self.assertNotRegex(code, r"replaceChildren\([^)]*(\? |&& |null)", path.name)
        shared = (JS / "screens" / "invoices-shared.js").read_text(encoding="utf-8")
        self.assertIn("inv.notice.short", shared)
        self.assertIn("inv.notice.dismiss", shared)
        approvals = (JS / "approvals.js").read_text(encoding="utf-8")
        self.assertIn("approval.export.invoices", approvals)

    def test_the_menu_follows_the_modules_the_server_reports(self):
        self.pair()
        modules = self.call("/api/modules")
        self.assertTrue(all(type(v) is bool for v in modules.values()))
        self.assertIn(self.call("/api/chatgpt/status")["status"], ("authorized", "login_needed", "plan_not_eligible"))
        self.assertIn(self.call("/api/usage")["level"], ("ok", "low", "out", "unknown"))


class Navigation(unittest.TestCase):
    def test_phone_bar_is_capped_and_overflow_has_a_screen(self):
        main = (JS / "main.js").read_text(encoding="utf-8")
        self.assertIn("MAX_TABS = 5", main)
        index = (JS / "screens" / "index.js").read_text(encoding="utf-8")
        self.assertIn("more", index)
        for name in re.findall(r'from "\./(\w[\w-]*)\.js"', index):
            self.assertIn(f"/js/screens/{name}.js", FILES)


def load_tests(loader, tests, pattern):
    names = [f"{__name__}.Files.{n}" for n in dir(Files) if n.startswith("test_") and n not in dir(Base)]
    return loader.loadTestsFromNames(names + [f"{__name__}.Navigation"])


if __name__ == "__main__":
    unittest.main()
