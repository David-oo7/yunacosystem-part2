"""
Onlayn qidiruv (tools/web_search.py) testlari - TO'LIQ OFFLINE.

Tarmoq chaqruvlarini patch qilamiz: sahifalar tayyor HTML/JSON matn sifatida
beriladi, shunda test internet bo'lmasa ham yuradi.

Ishga tushirish:
    python -m unittest discover -s tests -v
    python -m unittest tests.test_web_search -v
"""
import sys
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import web_search  # noqa: E402

DDG_PAGE = """
<html><body>
<div class="result">
  <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fen.wikipedia.org%2Fwiki%2FUzbekistan&amp;rut=1">
     O&#39;zbekiston - Wikipedia</a>
  <a class="result__snippet" href="#">O&#39;zbekiston <b>Markaziy Osiyo</b>'da joylashgan davlat.</a>
</div>
<div class="result">
  <a class="result__a" href="https://example.com/second">Ikkinchi natija</a>
  <a class="result__snippet" href="#">Ikkinchi izoh</a>
</div>
</body></html>
"""

BING_PAGE = """
<html><ul>
<li class="b_algo"><h2><a href="https://bing.example.org/a">Bing sarlavhasi</a></h2>
<p>Bing izoh matni</p></li>
<li class="b_algo"><h2><a href="https://bing.example.org/b">Yana biri</a></h2>
<p>Ikkinchi Bing izohi</p></li>
</ul></html>
"""

YT_PAGE = (
    'var ytcfg={};{"videoRenderer":{"videoId":"dQw4w9WgXcQ","title":{"runs":'
    '[{"text":"Sevara - Yuregimni qoyib ket"}]}},'
    '{"videoRenderer":{"videoId":"abc123DEF45","title":{"runs":[{"text":"Boshqa trek"}]}}}'
)


class TestHelpers(TestCase):
    def test_clean_strips_tags_scripts_and_entities(self):
        out = web_search._clean(
            "<script>var a=1;</script><p>Salom&nbsp;<b>duny&#246;</b>   yo&#39;q</p>"
        )
        self.assertNotIn("var a", out)
        self.assertNotIn("<", out)
        self.assertEqual(out, "Salom dunyö yo'q")

    def test_clean_empty(self):
        self.assertEqual(web_search._clean(""), "")

    def test_truncate_short_text_untouched(self):
        self.assertEqual(web_search._truncate("qisqa", 50), "qisqa")

    def test_truncate_long_text_adds_ellipsis(self):
        out = web_search._truncate("a" * 30, 10)
        self.assertEqual(len(out), 10)
        self.assertTrue(out.endswith("…"))

    def test_resolve_ddg_href_unwraps_redirect(self):
        real = web_search._resolve_ddg_href(
            "//duckduckgo.com/l/?uddg=https%3A%2F%2Fmisol.uz%2Fpage&rut=abc"
        )
        self.assertEqual(real, "https://misol.uz/page")

    def test_resolve_ddg_href_keeps_plain_url(self):
        self.assertEqual(
            web_search._resolve_ddg_href("https://misol.uz/x"), "https://misol.uz/x"
        )

    def test_resolve_ddg_href_empty(self):
        self.assertEqual(web_search._resolve_ddg_href(""), "")


class TestParsing(TestCase):
    def test_parse_duckduckgo_titles_urls_snippets(self):
        items = web_search._parse_duckduckgo(DDG_PAGE, 6)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["url"], "https://en.wikipedia.org/wiki/Uzbekistan")
        self.assertIn("O'zbekiston", items[0]["title"])
        self.assertIn("Markaziy Osiyo", items[0]["snippet"])
        self.assertEqual(items[1]["title"], "Ikkinchi natija")

    def test_parse_duckduckgo_respects_max_results(self):
        self.assertEqual(len(web_search._parse_duckduckgo(DDG_PAGE, 1)), 1)

    def test_parse_duckduckgo_empty_page(self):
        self.assertEqual(web_search._parse_duckduckgo("<html></html>", 5), [])

    def test_parse_bing(self):
        items = web_search._parse_bing(BING_PAGE, 5)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["url"], "https://bing.example.org/a")
        self.assertEqual(items[0]["snippet"], "Bing izoh matni")

    def test_resolve_bing_href_decodes_ck_redirect(self):
        import base64

        real = "https://www.youtube.com/watch?v=MrkmnvtiycY"
        token = "a1" + base64.urlsafe_b64encode(real.encode()).decode().rstrip("=")
        href = (f"https://www.bing.com/ck/a?!&&amp;p=deadbeef&amp;ptn=3"
                f"&amp;u={token}&amp;ntb=1")
        self.assertEqual(web_search._resolve_bing_href(href), real)

    def test_resolve_bing_href_keeps_normal_and_broken(self):
        self.assertEqual(
            web_search._resolve_bing_href("https://kun.uz/news"), "https://kun.uz/news"
        )
        self.assertEqual(web_search._resolve_bing_href(""), "")
        bad = "https://www.bing.com/ck/a?!&&u=a1%%buzilgan%%"
        self.assertEqual(web_search._resolve_bing_href(bad), bad)


class TestSearch(TestCase):
    def test_search_uses_duckduckgo_first(self):
        with patch.object(web_search, "_http_get", return_value=DDG_PAGE) as get:
            out = web_search.search("O'zbekiston aholisi")
        self.assertEqual(get.call_count, 1)  # DDG ishladi - Bing kerak emas
        self.assertIn("(DuckDuckGo, 2 ta natija)", out)
        self.assertIn("1. O'zbekiston - Wikipedia", out)
        self.assertIn("https://en.wikipedia.org/wiki/Uzbekistan", out)
        self.assertIn("2. Ikkinchi natija", out)
        self.assertIn("read_url", out)

    def test_search_falls_back_to_bing(self):
        pages = iter([RuntimeError("HTTP 429"), BING_PAGE])

        def fake_get(url, data=None, timeout=15):
            item = next(pages)
            if isinstance(item, Exception):
                raise item
            return item

        with patch.object(web_search, "_http_get", side_effect=fake_get):
            out = web_search.search("misol")
        self.assertIn("Bing sarlavhasi", out)
        self.assertIn("(Bing,", out)

    def test_search_reports_all_errors_when_nothing_works(self):
        with patch.object(web_search, "_http_get", side_effect=RuntimeError("tarmoq yo'q")):
            out = web_search.search("misol")
        self.assertTrue(out.startswith("⚠️"), out)
        self.assertIn("DuckDuckGo", out)
        self.assertIn("Bing", out)
        self.assertIn("tarmoq yo'q", out)

    def test_search_empty_query_is_error(self):
        self.assertIn("Xato", web_search.search("   "))

    def test_search_engine_bing_only(self):
        with patch.object(web_search, "_http_get", return_value=BING_PAGE) as get:
            out = web_search.search("misol", engine="bing")
        self.assertEqual(get.call_count, 1)
        self.assertIn("Bing", out)

    def test_max_results_is_clamped(self):
        # _http_get ham patch qilinadi: test tarmoqga chiqmasligi uchun
        with patch.object(web_search, "_http_get", return_value="sahifa"), \
             patch.object(web_search, "_parse_duckduckgo", return_value=[]) as parse:
            web_search.search("misol", engine="duckduckgo", max_results=999)
            self.assertEqual(parse.call_args[0][1], 10)
        with patch.object(web_search, "_http_get", return_value="sahifa"), \
             patch.object(web_search, "_parse_duckduckgo", return_value=[]):
            web_search.search("misol", engine="duckduckgo", max_results="ko'p")


class TestSearchItems(TestCase):
    """search_items() - tuzilma ro'yxat (music_ops shunga tayanadi)."""

    def test_returns_dicts_from_first_working_engine(self):
        with patch.object(web_search, "_http_get", return_value=DDG_PAGE):
            items = web_search.search_items("misol", 5)
        self.assertTrue(items)
        self.assertIn("title", items[0])
        self.assertIn("url", items[0])

    def test_falls_back_to_bing(self):
        pages = iter([RuntimeError("HTTP 429"), BING_PAGE])

        def fake_get(url, data=None, timeout=15):
            item = next(pages)
            if isinstance(item, Exception):
                raise item
            return item

        with patch.object(web_search, "_http_get", side_effect=fake_get):
            items = web_search.search_items("misol")
        self.assertEqual(items[0]["url"], "https://bing.example.org/a")

    def test_empty_ddg_page_continues_to_bing(self):
        pages = iter(["<html></html>", BING_PAGE])

        def fake_get(url, data=None, timeout=15):
            return next(pages)

        with patch.object(web_search, "_http_get", side_effect=fake_get):
            items = web_search.search_items("misol")
        self.assertTrue(items)

    def test_raises_when_all_engines_fail(self):
        with patch.object(web_search, "_http_get", side_effect=RuntimeError("tarmoq yo'q")):
            with self.assertRaises(RuntimeError) as ctx:
                web_search.search_items("misol")
        self.assertIn("DuckDuckGo", str(ctx.exception))
        self.assertIn("Bing", str(ctx.exception))

    def test_max_results_is_clamped(self):
        with patch.object(web_search, "_parse_duckduckgo", return_value=[]) as ddg, \
             patch.object(web_search, "_parse_bing", return_value=[]) as bing:
            with self.assertRaises(RuntimeError):
                web_search.search_items("misol", 999)
        self.assertEqual(ddg.call_args[0][1], 15)
        self.assertEqual(bing.call_args[0][1], 15)


class TestReadUrl(TestCase):
    def test_read_url_html_title_and_body(self):
        page = "<html><title>Misol sayti</title><body>Salom&nbsp;dunyo</body></html>"
        with patch.object(web_search, "_http_get", return_value=page):
            out = web_search.read_url("misol.uz")
        self.assertIn("Misol sayti", out)
        self.assertIn("https://misol.uz", out)
        self.assertIn("Salom dunyo", out)

    def test_read_url_json_is_pretty_printed(self):
        with patch.object(web_search, "_http_get", return_value='{"a": 1}'):
            out = web_search.read_url("https://api.misol.uz/data")
        self.assertIn('"a": 1', out)

    def test_read_url_empty_and_bad(self):
        self.assertIn("Xato", web_search.read_url(""))
        self.assertIn("Xato", web_search.read_url("https://"))

    def test_read_url_network_error_is_message_not_exception(self):
        with patch.object(web_search, "_http_get", side_effect=RuntimeError("HTTP 500")):
            out = web_search.read_url("https://misol.uz")
        self.assertTrue(out.startswith("Xato"), out)
        self.assertIn("HTTP 500", out)

    def test_read_url_empty_page_body(self):
        with patch.object(web_search, "_http_get", return_value="<html></html>"):
            out = web_search.read_url("https://misol.uz")
        self.assertIn("matn topilmadi", out)

    def test_http_get_wraps_url_error(self):
        import urllib.error

        def boom(*a, **k):
            raise urllib.error.URLError("tarmoq yopiq")

        with patch.object(web_search.urllib.request, "urlopen", side_effect=boom):
            with self.assertRaises(RuntimeError) as ctx:
                web_search._http_get("https://misol.uz")
        self.assertIn("ulanib bo'lmadi", str(ctx.exception))


class TestRegistration(TestCase):
    def test_schemas_and_dispatch_exist(self):
        from core.tools_registry import DISPATCH, TOOLS_SCHEMA

        names = {s["function"]["name"] for s in TOOLS_SCHEMA}
        for tool in ("web_search", "read_url", "music_ops"):
            self.assertIn(tool, names)
            self.assertIn(tool, DISPATCH)

    def test_dispatch_passes_user_id_to_search(self):
        from core.tools_registry import DISPATCH

        with patch.object(web_search, "search", return_value="OK") as fake:
            out = DISPATCH["web_search"]({"query": "salom", "_user_id": 42})
        self.assertEqual(out, "OK")
        self.assertEqual(fake.call_args.kwargs["user_id"], 42)

    def test_dispatch_calls_read_url(self):
        from core.tools_registry import DISPATCH

        with patch.object(web_search, "read_url", return_value="PAGE") as fake:
            out = DISPATCH["read_url"]({"url": "https://x.uz", "max_chars": 900})
        self.assertEqual(out, "PAGE")
        fake.assert_called_once_with("https://x.uz", max_chars=900)

    def test_search_keyword_routes_web_tools(self):
        from core.orchestrator import _select_tools

        for text in (
            "internetsidan qidirib ber",
            "onlayn qidiruv yubor",
            "bu haqida yangiliklar",
            "youtube'da ochib qara",
        ):
            names = {t["function"]["name"] for t in _select_tools(text)}
            self.assertIn("web_search", names, text)
            self.assertIn("read_url", names, text)

    def test_plain_chat_gets_no_search_tools(self):
        from core.orchestrator import _select_tools

        names = {t["function"]["name"] for t in _select_tools("salom, qalaysan")}
        self.assertNotIn("web_search", names)


if __name__ == "__main__":
    main(verbosity=2)
