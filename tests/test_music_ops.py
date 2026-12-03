"""
Musiqa bo'limi (tools/music_ops.py) testlari - TO'LIQ OFFLINE.

Hech qanday holda tarmoqga chiqilmaydi va Windows MCI haqiqiy ijrosi
ishlatilmaydi: yt-dlp, fayl yuklash va MCI chaqruvlarining o'rniga soxta
(stub) obyektlar qo'yiladi. Kutubxona esa vaqtinchalik papkada ochiladi.

Ishga tushirish:
    python -m unittest discover -s tests -v
    python -m unittest tests.test_music_ops -v
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import music_ops  # noqa: E402

YT_HTML = (
    'x{"videoRenderer":{"videoId":"dQw4w9WgXcQ","title":{"runs":'
    '[{"text":"Sevara - Yuregimni qoyib ket"}]}},'
    '{"videoRenderer":{"videoId":"abc123DEF45","title":{"runs":'
    '[{"text":"Yana bir trek"}]}}}'
)


def _flat_info(entries):
    """yt-dlp extract_info() ning qisqartirilgan natijasi."""
    return {"entries": entries}


class _FakeYdl:
    """YoutubeDL o'rniga: qidiruv va yuklash uchun tayyor javob qaytaradi."""

    def __init__(self, info=None, error=None, downloaded=None):
        self._info = info
        self._error = error
        self._downloaded = downloaded
        self.opts = {}
        self.params = {}
        self.calls = []

    def extract_info(self, url, download=False):
        self.calls.append((url, download))
        if self._error:
            raise self._error
        if download and self._downloaded is not None:
            return {"id": "dQw4w9WgXcQ", "title": "Trek",
                    "requested_downloads": [{"filepath": str(self._downloaded)}]}
        return self._info


class TempLibraryCase(TestCase):
    """Har test uchun vaqtinchalik kutubxona + kesh papkasi."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="aelira-music-test-"))
        self.lib = self.tmp / "music"
        self.cache = self.tmp / "cache"
        self.lib.mkdir()
        self.cache.mkdir()
        self._patches = [
            patch.object(music_ops, "music_dir", return_value=self.lib),
            patch.object(music_ops, "cache_dir", return_value=self.cache),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(music_ops._last_results.clear)
        music_ops._last_results.clear()

    def make(self, folder: Path, name: str, age: float = 0.0) -> Path:
        """Kutubxonaga audio fayl qo'yadi (age - necha soniya 'kari')."""
        path = folder / name
        path.write_bytes(b"ID3fake-audio")
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
        return path


class TestSmallHelpers(TestCase):
    def test_fmt_seconds(self):
        self.assertEqual(music_ops._fmt_seconds(245), "4:05")
        self.assertEqual(music_ops._fmt_seconds(0), "")
        self.assertEqual(music_ops._fmt_seconds(None), "")
        self.assertEqual(music_ops._fmt_seconds("abc"), "")

    def test_fmt_size(self):
        self.assertEqual(music_ops._fmt_size(500), "500.0B")
        self.assertEqual(music_ops._fmt_size(2048), "2.0KB")
        self.assertEqual(music_ops._fmt_size(5 * 1048576), "5.0MB")

    def test_safe_name_removes_bad_chars_keeps_brackets(self):
        name = music_ops._safe_name('Sevara/Yuregi:*?"<>| (Remix) [2026]', "vid123")
        self.assertNotIn("/", name)
        self.assertNotIn("*", name)
        self.assertNotIn("?", name)
        self.assertIn("[vid123]", name)
        self.assertIn("(Remix)", name)

    def test_safe_name_empty_title_falls_back_to_id(self):
        self.assertEqual(music_ops._safe_name("", "vid123"), "vid123")

    def test_safe_name_is_length_limited(self):
        self.assertLessEqual(len(music_ops._safe_name("a" * 500, "id")), 90)

    def test_unknown_action_lists_valid_actions(self):
        out = music_ops.music_ops("uchir_tashla")
        self.assertTrue(out.startswith("Xato"), out)
        for needed in ("search", "play", "save", "library_list", "library_add"):
            self.assertIn(needed, out)

    def test_search_without_query_is_error(self):
        self.assertIn("Xato", music_ops.music_ops("search", query=""))

    def test_max_results_is_clamped(self):
        with patch.object(music_ops, "yt_search", return_value=[]) as fake:
            music_ops.music_ops("search", query="sevara", max_results=999)
            self.assertEqual(fake.call_args[0][1], music_ops._MAX_RESULTS)


class TestResultsFormatting(TestCase):
    def test_format_results_numbers_and_hint(self):
        items = [
            {"title": "Birinchi", "duration": "3:20", "channel": "Kanal"},
            {"title": "Ikkinchi", "duration": "", "channel": ""},
        ]
        out = music_ops.format_results(items, "🎵 Natijalar")
        self.assertIn("1. Birinchi (3:20) — Kanal", out)
        self.assertIn("2. Ikkinchi", out)
        self.assertIn("Raqamni yozing", out)

    def test_results_for_is_empty_for_unknown_user(self):
        music_ops._last_results.clear()
        self.assertEqual(music_ops.results_for(12345), [])

    def test_search_stores_results_per_user(self):
        items = [{"id": "abc", "title": "Trek", "url": "u", "channel": "", "duration": ""}]
        with patch.object(music_ops, "yt_search", return_value=items):
            out = music_ops.music_ops("search", query="trek", user_id=77)
        self.assertIn("1. Trek", out)
        self.assertEqual(music_ops.results_for(77), items)
        self.assertEqual(music_ops.results_for(88), [])

    def test_search_error_is_message_not_exception(self):
        with patch.object(music_ops, "yt_search", side_effect=RuntimeError("yt ishlamadi")):
            out = music_ops.music_ops("search", query="trek")
        self.assertIn("⚠️", out)
        self.assertIn("yt-dlp", out)

    def test_search_without_hits(self):
        with patch.object(music_ops, "yt_search", return_value=[]):
            out = music_ops.music_ops("search", query="yo'q narsa")
        self.assertIn("hech narsa topilmadi", out)


class TestIndexFor(TestCase):
    def setUp(self):
        music_ops._last_results.clear()
        self.items = [
            {"id": "aaa11111111", "title": "Bitta", "url": "https://u/1",
             "channel": "", "duration": ""},
            {"id": "bbb22222222", "title": "Ikkita", "url": "https://u/2",
             "channel": "", "duration": ""},
        ]
        music_ops._last_results["9"] = list(self.items)

    def tearDown(self):
        music_ops._last_results.clear()

    def test_number_selects_previous_result(self):
        self.assertEqual(music_ops._index_for("2", 9)["title"], "Ikkita")

    def test_out_of_range_number(self):
        self.assertIsNone(music_ops._index_for("5", 9))

    def test_direct_url(self):
        item = music_ops._index_for("https://youtu.be/xyz", 9)
        self.assertEqual(item["url"], "https://youtu.be/xyz")

    def test_bare_video_id_becomes_watch_url(self):
        item = music_ops._index_for("yt:dQw4w9WgXcQ", 9)
        self.assertIn("watch?v=dQw4w9WgXcQ", item["url"])

    def test_query_prefix_searches_youtube(self):
        with patch.object(music_ops, "yt_search", return_value=[self.items[0]]) as fake:
            item = music_ops._index_for("q:sevara", 9)
        self.assertEqual(item["title"], "Bitta")
        self.assertEqual(fake.call_args[0][0], "sevara")

    def test_plain_text_without_results_is_none(self):
        self.assertIsNone(music_ops._index_for("oddiy matn", 9))

    def test_empty_target(self):
        self.assertIsNone(music_ops._index_for("", 9))


class TestLibrary(TempLibraryCase):
    def test_library_files_sorted_newest_first_and_skips_non_audio(self):
        self.make(self.lib, "eski.mp3", age=100)
        self.make(self.lib, "yangi.flac", age=1)
        self.make(self.lib, "rasm.png")
        (self.lib / "albom").mkdir()
        self.make(self.lib / "albom", "ichida.mp3", age=50)
        names = [f.name for f in music_ops.library_files()]
        self.assertEqual(names, ["yangi.flac", "ichida.mp3", "eski.mp3"])

    def test_library_files_query_filters(self):
        self.make(self.lib, "Sevara.mp3")
        self.make(self.lib, "Boshqa.mp3")
        found = music_ops.library_files("sevara")
        self.assertEqual([f.name for f in found], ["Sevara.mp3"])

    def test_listing_empty_explains_how_to_fill(self):
        out = music_ops.music_ops("library_list")
        self.assertIn("Kutubxona bo'sh", out)
        self.assertIn(str(self.lib), out)
        self.assertIn("mp3 tashlasangiz", out)

    def test_listing_shows_tracks_with_size(self):
        self.make(self.lib, "Trek A.mp3")
        out = music_ops.music_ops("library_list")
        self.assertIn("1 ta trek", out)
        self.assertIn("1. Trek A [mp3]", out)
        self.assertIn("Raqamni yozing", out)

    def test_library_play_by_number(self):
        path = self.make(self.lib, "Trek A.mp3")
        with patch.object(music_ops, "play_file", return_value="▶ Ijro: Trek A") as fake:
            out = music_ops.music_ops("library_play", target="1")
        self.assertEqual(out, "▶ Ijro: Trek A")
        self.assertEqual(Path(fake.call_args[0][0]), path)

    def test_library_play_by_name_substring(self):
        self.make(self.lib, "Sevara - Yuregi.mp3")
        with patch.object(music_ops, "play_file", return_value="▶") as fake:
            music_ops.music_ops("library_play", target="sevara")
        self.assertIn("Sevara", fake.call_args[0][0])

    def test_library_play_ambiguous_lists_candidates(self):
        self.make(self.lib, "Sevara 1.mp3")
        self.make(self.lib, "Sevara 2.mp3")
        out = music_ops.music_ops("library_play", target="sevara")
        self.assertIn("bir nechta", out)
        self.assertIn("Sevara 1", out)
        self.assertIn("Sevara 2", out)

    def test_library_play_missing_name(self):
        self.make(self.lib, "Boshqa.mp3")
        out = music_ops.music_ops("library_play", target="yok")
        self.assertIn("topilmadi", out)

    def test_library_play_out_of_range(self):
        self.make(self.lib, "Trek.mp3")
        self.assertIn("oralig'ida emas", music_ops.music_ops("library_play", target="9"))

    def test_library_add_copies_file_and_skips_duplicate(self):
        src_dir = self.tmp / "kirim"
        src_dir.mkdir()
        source = self.make(src_dir, "tashqi.mp3")
        out = music_ops.music_ops("library_add", target=str(source))
        self.assertIn("qo'shildi: 1 ta", out)
        self.assertTrue((self.lib / "tashqi.mp3").is_file())
        # Asl fayl o'chirilmaydi (nusxa olinadi)
        self.assertTrue(source.is_file())
        again = music_ops.music_ops("library_add", target=str(source))
        self.assertIn("allaqachon bor", again)

    def test_library_add_folder_copies_all_audio(self):
        src_dir = self.tmp / "kirim"
        (src_dir / "albom").mkdir(parents=True)
        self.make(src_dir / "albom", "a.mp3")
        self.make(src_dir / "albom", "b.wav")
        self.make(src_dir / "albom", "c.txt")
        out = music_ops.music_ops("library_add", target=str(src_dir))
        self.assertIn("qo'shildi: 2 ta", out)
        self.assertEqual(len(music_ops.library_files()), 2)

    def test_library_add_missing_path(self):
        out = music_ops.music_ops("library_add", target=str(self.tmp / "yoq.mp3"))
        self.assertTrue(out.startswith("Xato"), out)

    def test_library_add_non_audio(self):
        bad = self.tmp / "matn.txt"
        bad.write_text("salom")
        self.assertIn("audio fayl emas", music_ops.music_ops("library_add", target=str(bad)))

    def test_open_folder_reports_path(self):
        with patch.object(music_ops.os, "startfile") as fake:
            out = music_ops.music_ops("open_folder")
        self.assertIn("Papka ochildi", out)
        fake.assert_called_once_with(str(self.lib))

    def test_open_folder_error_is_message(self):
        with patch.object(music_ops.os, "startfile", side_effect=OSError("tyoq")):
            out = music_ops.music_ops("open_folder")
        self.assertTrue(out.startswith("Xato"), out)


class TestFindCached(TempLibraryCase):
    def test_finds_by_video_id_in_cache(self):
        made = self.make(self.cache, "Trek [dQw4w9WgXcQ].m4a")
        self.assertEqual(music_ops._find_cached("dQw4w9WgXcQ"), made)

    def test_finds_in_library_too(self):
        made = self.make(self.lib, "Saqlangan [abc123].mp3")
        self.assertEqual(music_ops._find_cached("abc123"), made)

    def test_ignores_non_audio(self):
        self.make(self.cache, "Trek [zzz11111111].txt")
        self.assertIsNone(music_ops._find_cached("zzz11111111"))

    def test_empty_id(self):
        self.assertIsNone(music_ops._find_cached(""))

    def test_no_hit(self):
        self.assertIsNone(music_ops._find_cached("qqq11111111"))


class TestPlaybackEngine(TempLibraryCase):
    def setUp(self):
        super().setUp()
        self.track = self.make(self.lib, "Namuna.mp3")
        self.addCleanup(self._reset_state)

    def _reset_state(self):
        music_ops._now_playing = None

    def test_play_file_with_mci(self):
        with patch.object(music_ops, "_mci_play", return_value=True) as fake:
            out = music_ops.play_file(str(self.track), title="Namuna")
        self.assertTrue(out.startswith("▶"), out)
        fake.assert_called_once()
        self.assertEqual(music_ops._now_playing["engine"], "mci")
        self.assertEqual(music_ops._now_playing["title"], "Namuna")

    def test_play_file_falls_back_to_shell(self):
        with patch.object(music_ops, "_mci_play", return_value=False), \
             patch.object(music_ops.os, "startfile") as shell:
            out = music_ops.play_file(str(self.track))
        self.assertIn("Ijro etilmoqda", out)
        self.assertEqual(music_ops._now_playing["engine"], "shell")
        shell.assert_called_once()

    def test_play_file_mci_exception_still_plays_via_shell(self):
        with patch.object(music_ops, "_mci_play", side_effect=RuntimeError("MCI yo'q")), \
             patch.object(music_ops.os, "startfile"):
            out = music_ops.play_file(str(self.track))
        self.assertIn("▶", out)

    def test_play_file_missing_file(self):
        out = music_ops.play_file(str(self.lib / "yoq.mp3"))
        self.assertTrue(out.startswith("Xato"), out)

    def test_play_file_both_engines_fail(self):
        with patch.object(music_ops, "_mci_play", return_value=False), \
             patch.object(music_ops.os, "startfile", side_effect=OSError("pleyer yo'q")):
            out = music_ops.play_file(str(self.track))
        self.assertTrue(out.startswith("Xato"), out)

    def test_pause_then_resume(self):
        with patch.object(music_ops, "_mci_play", return_value=True):
            music_ops.play_file(str(self.track), title="Namuna")
        with patch.object(music_ops, "_mci_mode", return_value="playing"), \
             patch.object(music_ops, "_mci", return_value=(0, "")) as mci:
            out = music_ops.pause_resume()
        self.assertIn("⏸", out)
        self.assertIn("pause", mci.call_args[0][0])
        with patch.object(music_ops, "_mci_mode", return_value="paused"), \
             patch.object(music_ops, "_mci", return_value=(0, "")) as mci:
            out = music_ops.pause_resume()
        self.assertIn("▶ Davom", out)
        self.assertIn("resume", mci.call_args[0][0])

    def test_pause_unknown_mode_is_honest(self):
        with patch.object(music_ops, "_mci_play", return_value=True):
            music_ops.play_file(str(self.track))
        with patch.object(music_ops, "_mci_mode", return_value=""), \
             patch.object(music_ops, "_mci", return_value=(0, "")):
            out = music_ops.pause_resume()
        self.assertIn("⚠️", out)
        self.assertIn("to'xtatib", out)

    def test_pause_shell_engine_uses_media_keys(self):
        music_ops._now_playing = {"title": "X", "path": "p", "engine": "shell",
                                 "source": "local", "started": time.time()}
        with patch.object(music_ops.system_ops, "media_control") as media:
            out = music_ops.pause_resume()
        self.assertIn("⏯", out)
        media.assert_called_once_with("playpause")

    def test_pause_without_playback(self):
        music_ops._now_playing = None
        self.assertIn("ijro etilmayapti", music_ops.pause_resume())

    def test_stop_closes_mci(self):
        with patch.object(music_ops, "_mci_play", return_value=True):
            music_ops.play_file(str(self.track), title="Namuna")
        with patch.object(music_ops, "_mci", return_value=(0, "")) as mci:
            out = music_ops.stop()
        self.assertIn("⏹ To'xtatildi: Namuna", out)
        self.assertIsNone(music_ops._now_playing)
        self.assertIn("close", mci.call_args_list[-1][0][0])

    def test_stop_when_nothing_playing(self):
        music_ops._now_playing = None
        self.assertIn("To'xtatadigan narsa yo'q", music_ops.stop())

    def test_status_text_shows_mode_and_elapsed(self):
        with patch.object(music_ops, "_mci_play", return_value=True):
            music_ops.play_file(str(self.track), title="Namuna", source="youtube")
        with patch.object(music_ops, "_mci_mode", return_value="playing"):
            out = music_ops.music_ops("status")
        self.assertIn("🎧 playing: Namuna", out)
        self.assertIn("youtube", out)
        self.assertIn(str(self.track), out)

    def test_status_when_idle(self):
        music_ops._now_playing = None
        self.assertEqual(music_ops.music_ops("status"), "⏹ Ijro faol emas.")

    def test_mci_command_runs_in_worker_thread(self):
        err, _text = music_ops._mci("status nothing mode")
        # Windows'da noto'g'ri buyruq xato qaytaradi, lekin exception bo'lmaydi
        self.assertIsInstance(err, int)

    def test_mci_timeout_is_reported(self):
        import concurrent.futures

        with patch.object(music_ops._mci_pool, "submit",
                          side_effect=concurrent.futures.TimeoutError):
            err, msg = music_ops._mci("play aeliraMusic")
        self.assertEqual(err, -1)
        self.assertIn("timeout", msg)


class TestYtSearch(TestCase):
    def test_flat_entries_are_mapped(self):
        info = _flat_info([
            {"id": "dQw4w9WgXcQ", "title": "Sevara - Trek",
             "url": "https://youtu.be/dQw4w9WgXcQ", "channel": "Kanal",
             "duration": 245},
            None,
            {"id": "", "title": "bo'sh"},
        ])
        with patch.object(music_ops, "_ydl", return_value=_FakeYdl(info=info)):
            items = music_ops.yt_search("sevara", 5)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Sevara - Trek")
        self.assertEqual(items[0]["duration"], "4:05")
        self.assertEqual(items[0]["channel"], "Kanal")

    def test_falls_back_to_html_when_no_yt_dlp(self):
        with patch.object(music_ops, "_ydl", return_value=None), \
             patch("tools.web_search._http_get", return_value=YT_HTML):
            items = music_ops.yt_search("sevara", 5)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["url"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    def test_falls_back_to_html_when_extract_raises(self):
        with patch.object(music_ops, "_ydl",
                          return_value=_FakeYdl(error=RuntimeError("429"))), \
             patch("tools.web_search._http_get", return_value=YT_HTML):
            items = music_ops.yt_search("sevara", 5)
        self.assertTrue(items)

    def test_html_failure_raises_readably(self):
        with patch.object(music_ops, "_ydl",
                          return_value=_FakeYdl(error=RuntimeError("429"))), \
             patch("tools.web_search._http_get", side_effect=RuntimeError("tarmoq yo'q")):
            with self.assertRaises(RuntimeError) as ctx:
                music_ops.yt_search("sevara", 5)
        self.assertIn("YouTube qidiruvi ishlamadi", str(ctx.exception))

    def test_html_search_parses_video_renderers(self):
        with patch("tools.web_search._http_get", return_value=YT_HTML) as get:
            items = music_ops._html_yt_search("sevara", 8)
        self.assertIn("search_query=sevara", get.call_args[0][0])
        self.assertEqual(items[1]["id"], "abc123DEF45")

    def test_html_search_error_wrapped(self):
        with patch("tools.web_search._http_get", side_effect=RuntimeError("blok")):
            with self.assertRaises(RuntimeError) as ctx:
                music_ops._html_yt_search("sevara", 3)
        self.assertIn("YouTube sahifasi o'qilmadi", str(ctx.exception))


class TestWebYtSearch(TestCase):
    """YouTube sahifasi bloklanganda: oddiy onlayn qidiruv zaxira yo'li."""

    HITS = [
        {"title": "Sevara Nazarkhan - Kurgim Kelar - YouTube",
         "url": "https://www.youtube.com/watch?v=MrkmnvtiycY", "snippet": ""},
        {"title": "Konsta & Sevara - Asragin meni - YouTube",
         "url": "https://youtu.be/s07oR6aHrAw", "snippet": ""},
        {"title": "Kanal sahifasi",
         "url": "https://www.youtube.com/channel/UCcvINW0IhxBIrzjC7OEumcQ",
         "snippet": ""},
        {"title": "Takroriy",
         "url": "https://www.youtube.com/watch?v=MrkmnvtiycY", "snippet": ""},
    ]

    def test_watch_urls_are_extracted_and_cleaned(self):
        with patch("tools.web_search.search_items", return_value=self.HITS) as fake:
            items = music_ops._web_yt_search("sevara nazarkhan", 5)
        self.assertIn("sevara nazarkhan youtube", fake.call_args[0][0])
        self.assertEqual([i["id"] for i in items], ["MrkmnvtiycY", "s07oR6aHrAw"])
        self.assertEqual(items[0]["title"], "Sevara Nazarkhan - Kurgim Kelar")
        self.assertEqual(items[0]["url"], "https://www.youtube.com/watch?v=MrkmnvtiycY")

    def test_respects_max_results(self):
        with patch("tools.web_search.search_items", return_value=self.HITS):
            items = music_ops._web_yt_search("sevara", 1)
        self.assertEqual(len(items), 1)

    def test_no_youtube_links_gives_empty(self):
        hits = [{"title": "Oddiy sayt", "url": "https://kun.uz/news", "snippet": ""}]
        with patch("tools.web_search.search_items", return_value=hits):
            self.assertEqual(music_ops._web_yt_search("narsa", 5), [])

    def test_search_failure_raises(self):
        with patch("tools.web_search.search_items",
                   side_effect=RuntimeError("tarmoq yo'q")):
            with self.assertRaises(RuntimeError) as ctx:
                music_ops._web_yt_search("sevara", 5)
        # Matnni yt_search o'zi boshlaydi - bu yerda sabab qoladi
        self.assertIn("onlayn qidiruv", str(ctx.exception))

    def test_yt_search_falls_back_to_web_when_html_empty(self):
        # Bu muhitda haqiqiy holat: yt-dlp bo'sh qaytadi, HTML'da ham
        # videoRenderer yo'q - faqat onlayn qidiruv ishlaydi.
        empty = _FakeYdl(info=_flat_info([]))
        with patch.object(music_ops, "_ydl", return_value=empty), \
             patch.object(music_ops, "_html_yt_search", return_value=[]), \
             patch.object(music_ops, "_web_yt_search",
                          return_value=[{"id": "x", "title": "Y", "url": "u",
                                         "channel": "", "duration": ""}]) as web:
            items = music_ops.yt_search("sevara", 4)
        self.assertEqual(items[0]["title"], "Y")
        self.assertEqual(web.call_args[0][1], 4)

    def test_yt_search_returns_empty_when_all_paths_empty(self):
        # Xato yo'q, shunchaki natija yo'q -> bo'sh ro'yxat (exception emas)
        with patch.object(music_ops, "_ydl", return_value=None), \
             patch.object(music_ops, "_html_yt_search", return_value=[]), \
             patch.object(music_ops, "_web_yt_search", return_value=[]):
            self.assertEqual(music_ops.yt_search("yo'q", 4), [])

    def test_yt_search_raises_with_reasons_when_everything_failed(self):
        with patch.object(music_ops, "_ydl",
                          return_value=_FakeYdl(error=RuntimeError("429"))), \
             patch.object(music_ops, "_html_yt_search",
                          side_effect=RuntimeError("sahifa o'qilmadi")), \
             patch.object(music_ops, "_web_yt_search",
                          side_effect=RuntimeError("qidiruv ishlamadi")):
            with self.assertRaises(RuntimeError) as ctx:
                music_ops.yt_search("sevara", 4)
        text = str(ctx.exception)
        self.assertIn("YouTube qidiruvi ishlamadi", text)
        self.assertIn("429", text)
        self.assertIn("sahifa o'qilmadi", text)


class TestYtDownload(TempLibraryCase):
    def test_returns_reported_filepath(self):
        made = self.make(self.cache, "Trek [dQw4w9WgXcQ].m4a")
        fake = _FakeYdl(downloaded=made)
        with patch.object(music_ops, "_ydl", return_value=fake):
            path = music_ops.yt_download("https://youtu.be/dQw4w9WgXcQ", self.cache)
        self.assertEqual(path, made)
        self.assertTrue(fake.calls[0][1], "download=True bilan chaqirilishi kerak")

    def test_finds_newest_file_when_no_filepath_reported(self):
        fake = _FakeYdl(info={"id": "vid1234567", "title": "Nom",
                              "requested_downloads": []})
        made = self.make(self.cache, "Nom [vid1234567].mp3")
        with patch.object(music_ops, "_ydl", return_value=fake):
            path = music_ops.yt_download("https://youtu.be/vid1234567", self.cache)
        self.assertEqual(path, made)

    def test_no_file_raises(self):
        fake = _FakeYdl(info={"id": "zzz9999999", "title": "Yo'q",
                              "requested_downloads": []})
        with patch.object(music_ops, "_ydl", return_value=fake):
            with self.assertRaises(RuntimeError) as ctx:
                music_ops.yt_download("https://youtu.be/zzz9999999", self.cache)
        self.assertIn("Yuklangan fayl topilmadi", str(ctx.exception))

    def test_missing_yt_dlp_message(self):
        with patch.object(music_ops, "_ydl", return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                music_ops.yt_download("https://youtu.be/x", self.cache)
        self.assertIn("pip install yt-dlp", str(ctx.exception))

    def test_extract_error_becomes_runtime_error(self):
        fake = _FakeYdl(error=RuntimeError("FRF required"))
        with patch.object(music_ops, "_ydl", return_value=fake):
            with self.assertRaises(RuntimeError) as ctx:
                music_ops.yt_download("https://youtu.be/x", self.cache)
        self.assertIn("Yuklab bo'lmadi", str(ctx.exception))

    def test_bot_check_explains_cookie_fix(self):
        """YouTube 'bot emassiz?' deganda - cookie yo'li ko'rsatiladi."""
        fake = _FakeYdl(error=RuntimeError(
            "ERROR: [youtube] abc: Sign in to confirm you're not a bot"))
        with patch.object(music_ops, "_ydl", return_value=fake):
            with self.assertRaises(RuntimeError) as ctx:
                music_ops.yt_download("https://youtu.be/x", self.cache)
        text = str(ctx.exception)
        self.assertIn("bot emassizmi", text)
        self.assertIn("MUSIC_COOKIE_BROWSER", text)
        self.assertIn("MUSIC_COOKIES_FILE", text)

    def test_mp3_postprocessor_only_with_ffmpeg(self):
        fake = _FakeYdl(downloaded=self.make(self.cache, "a [vid1234567].mp3"))
        seen: dict = {}

        def maker(extra=None):
            seen.update(extra or {})
            return fake

        with patch.object(music_ops, "_ydl", side_effect=maker), \
             patch.object(music_ops, "_ffmpeg_location", return_value="C:/ff/ffmpeg.exe"):
            music_ops.yt_download("https://youtu.be/vid1234567", self.cache, as_mp3=True)
        # Sozlamalar YoutubeDL'ga konstruktorda berilishi kerak
        self.assertEqual(seen["postprocessors"][0]["key"], "FFmpegExtractAudio")
        self.assertEqual(seen["postprocessors"][0]["preferredcodec"], "mp3")
        self.assertEqual(seen["format"], "bestaudio/best")

    def test_no_postprocessor_without_ffmpeg(self):
        fake = _FakeYdl(downloaded=self.make(self.cache, "b [vid1234567].m4a"))
        seen: dict = {}

        def maker(extra=None):
            seen.update(extra or {})
            return fake

        with patch.object(music_ops, "_ydl", side_effect=maker), \
             patch.object(music_ops, "_ffmpeg_location", return_value=""):
            music_ops.yt_download("https://youtu.be/vid1234567", self.cache, as_mp3=True)
        self.assertNotIn("postprocessors", seen)
        self.assertEqual(seen["format"], "bestaudio[ext=m4a]/bestaudio/best")


class TestPlayFlow(TempLibraryCase):
    def setUp(self):
        super().setUp()
        self.item = {"id": "dQw4w9WgXcQ", "title": "Sevara - Trek",
                     "url": "https://youtu.be/dQw4w9WgXcQ", "channel": "", "duration": ""}
        music_ops._last_results["5"] = [self.item]

    def test_play_downloads_to_cache_then_plays(self):
        # Yuklangan fayl keshdan TASHQARIDA paydo bo'ladi (shunda
        # _find_cached uni topmaydi va haqiqiy download yo'li sinlanadi)
        outside = self.tmp / "tushgan"
        outside.mkdir()
        made = self.make(outside, "Trek [dQw4w9WgXcQ].m4a")
        with patch.object(music_ops, "yt_download", return_value=made) as dl, \
             patch.object(music_ops, "play_file", return_value="▶ Ijro: Sevara - Trek") as play:
            out = music_ops.music_ops("play", target="1", user_id=5)
        self.assertEqual(out, "▶ Ijro: Sevara - Trek")
        self.assertEqual(dl.call_args[0][1], self.cache)
        self.assertEqual(play.call_args[0][0], str(made))
        self.assertEqual(play.call_args.kwargs["source"], "youtube")

    def test_play_reuses_cache_without_download(self):
        made = self.make(self.cache, "Trek [dQw4w9WgXcQ].mp3")
        with patch.object(music_ops, "yt_download", side_effect=AssertionError("tarmoq!")), \
             patch.object(music_ops, "play_file", return_value="▶") as play:
            out = music_ops.music_ops("play", target="1", user_id=5)
        self.assertIn("▶", out)
        # Keshdagi fayl qayta yuklanmaydi - MCI'ga bor yo'l beriladi
        self.assertEqual(play.call_args[0][0], str(made))

    def test_save_downloads_into_library(self):
        made = self.make(self.lib, "Trek [dQw4w9WgXcQ].mp3")

        def fake_download(url, dest, as_mp3=True):
            return made

        with patch.object(music_ops, "_find_cached", return_value=None), \
             patch.object(music_ops, "yt_download", side_effect=fake_download), \
             patch.object(music_ops, "play_file", return_value="▶ Ijro"):
            out = music_ops.music_ops("save", target="1", user_id=5)
        self.assertIn("💾", out)
        self.assertIn("Kutubxona", out)
        self.assertIn(str(self.lib), out)

    def test_play_uses_query_when_no_target(self):
        made = self.make(self.cache, "Trek [dQw4w9WgXcQ].mp3")
        with patch.object(music_ops, "yt_search", return_value=[self.item]), \
             patch.object(music_ops, "yt_download", return_value=made), \
             patch.object(music_ops, "play_file", return_value="▶ Ijro"):
            out = music_ops.music_ops("play", query="sevara", user_id=5)
        self.assertIn("▶ Ijro", out)

    def test_play_without_target_asks_for_number(self):
        out = music_ops.music_ops("play", target="", user_id=5)
        self.assertIn("Xato", out)
        self.assertIn("raqamni yozing", out)

    def test_play_with_bad_number_explains(self):
        out = music_ops.music_ops("play", target="7", user_id=5)
        self.assertIn("natija topilmadi", out)

    def test_play_download_failure_offers_browser_route(self):
        with patch.object(music_ops, "yt_download",
                          side_effect=RuntimeError("yt-dlp eskirgan")), \
             patch.object(music_ops, "play_file", return_value="▶"):
            out = music_ops.music_ops("play", target="1", user_id=5)
        self.assertIn("⚠️ Yuklab olib bo'lmadi", out)
        self.assertIn("youtubeda", out)
        self.assertIn("pip install -U yt-dlp", out)

    def test_local_source_search_lists_library(self):
        self.make(self.lib, "Mahalliy trek.mp3")
        out = music_ops.music_ops("search", query="mahalliy", source="local", user_id=5)
        self.assertIn("Mahalliy trek", out)
        self.assertEqual(music_ops.results_for(5), [])


class TestCookieOpts(TestCase):
    """.env orqali YouTube cookie'si ulash (bot tekshiruvini yengish uchun)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="aelira-cookie-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _cfg(self, cookies_file="", browser=""):
        return SimpleNamespace(
            music_cookies_file=cookies_file, music_cookie_browser=browser
        )

    def test_nothing_configured(self):
        with patch.object(music_ops, "config", self._cfg()):
            self.assertEqual(music_ops._cookie_opts(), {})

    def test_cookie_file_wins_when_it_exists(self):
        f = self.tmp / "cookies.txt"
        f.write_text("# Netscape HTTP Cookie File")
        with patch.object(music_ops, "config", self._cfg(str(f), "chrome")):
            self.assertEqual(music_ops._cookie_opts(), {"cookiefile": str(f)})

    def test_missing_file_falls_back_to_browser(self):
        with patch.object(music_ops, "config",
                          self._cfg(str(self.tmp / "yoq.txt"), "edge")):
            self.assertEqual(music_ops._cookie_opts(), {"cookiesfrombrowser": ("edge",)})

    def test_ydl_merges_cookie_opts(self):
        class _Mod:
            class YoutubeDL:
                def __init__(self, opts):
                    self.opts = opts

        with patch.dict(sys.modules, {"yt_dlp": _Mod()}), \
             patch.object(music_ops, "_ffmpeg_location", return_value=""), \
             patch.object(music_ops, "_cookie_opts",
                          return_value={"cookiefile": "c.txt"}):
            made = music_ops._ydl({"extract_flat": True})
        self.assertEqual(made.opts["cookiefile"], "c.txt")
        self.assertTrue(made.opts["extract_flat"])


class TestRegistration(TestCase):
    def test_schema_dispatch_and_routing_agree(self):
        from core.tools_registry import DISPATCH, TOOLS_SCHEMA

        names = {s["function"]["name"] for s in TOOLS_SCHEMA}
        self.assertIn("music_ops", names)
        self.assertIn("music_ops", DISPATCH)
        self.assertEqual(set(DISPATCH) - names, set())

    def test_schema_lists_all_actions(self):
        from core.tools_registry import TOOLS_SCHEMA

        schema = next(s for s in TOOLS_SCHEMA if s["function"]["name"] == "music_ops")
        actions = set(schema["function"]["parameters"]["properties"]["action"]["enum"])
        expected = {
            "search", "play", "save", "pause", "stop", "status",
            "library_list", "library_play", "library_add", "open_folder",
        }
        self.assertEqual(actions, expected)
        # Har bir action dispatcher'da ham ishlanishi kerak
        for action in expected:
            with patch.object(music_ops, "_action_search", return_value="x"), \
                 patch.object(music_ops, "_action_play", return_value="x"), \
                 patch.object(music_ops, "pause_resume", return_value="x"), \
                 patch.object(music_ops, "stop", return_value="x"), \
                 patch.object(music_ops, "status_text", return_value="x"), \
                 patch.object(music_ops, "_library_listing", return_value="x"), \
                 patch.object(music_ops, "_action_library_play", return_value="x"), \
                 patch.object(music_ops, "_action_library_add", return_value="x"), \
                 patch.object(music_ops, "open_library_folder", return_value="x"):
                out = music_ops.music_ops(action, query="a", target="1")
            self.assertNotIn("noma'lum action", out, action)

    def test_dispatch_passes_user_id(self):
        from core.tools_registry import DISPATCH

        with patch.object(music_ops, "music_ops", return_value="OK") as fake:
            out = DISPATCH["music_ops"]({"action": "search", "query": "x",
                                         "_user_id": 99})
        self.assertEqual(out, "OK")
        self.assertEqual(fake.call_args.kwargs["user_id"], 99)

    def test_music_keywords_route_music_ops(self):
        from core.orchestrator import _select_tools

        for text in (
            "qoshiq qoyib ber",
            "qo'shiq qo'yib ber",
            "musiqa qo'y",
            "kutubxonadagi treklarni ko'rsat",
            "yutubdan sevara ni qidir",
        ):
            names = {t["function"]["name"] for t in _select_tools(text)}
            self.assertIn("music_ops", names, text)

    def test_plain_chat_gets_no_music_tools(self):
        from core.orchestrator import _select_tools

        names = {t["function"]["name"] for t in _select_tools("salom, qalaysan")}
        self.assertNotIn("music_ops", names)

    def test_music_ops_is_not_dangerous(self):
        """Ijro/qidiruv amallari tasdiq so'ramaydi (ochirish bu yerda yo'q)."""
        from core.safety import is_dangerous

        for action in ("search", "play", "save", "pause", "stop", "status",
                       "library_list", "library_play", "library_add", "open_folder"):
            self.assertFalse(is_dangerous("music_ops", {"action": action}), action)

    def test_config_music_dir_is_absolute(self):
        from core.config import config

        self.assertTrue(Path(config.music_dir).is_absolute())


class TestTelegramMusicFlow(TestCase):
    """🎵 menyusi: tugmalar va matn oqimi (LLM chaqirilmaydi)."""

    def setUp(self):
        try:
            from bot import telegram_handler as th
        except Exception as exc:  # pragma: no cover - telegram o'rnatilmagan bo'lsa
            self.skipTest(f"telegram kutubxonasi yo'q: {exc}")
        self.th = th
        self.item = {"id": "dQw4w9WgXcQ", "title": "Sevara - Trek",
                     "url": "https://youtu.be/dQw4w9WgXcQ", "channel": "", "duration": ""}
        music_ops._last_results["7"] = [self.item]
        self.addCleanup(music_ops._last_results.clear)

    class _Msg:
        def __init__(self):
            self.sent = []

        async def reply_text(self, text, reply_markup=None, parse_mode=None):
            self.sent.append(text)
            return type("M", (), {"chat_id": 1})()

    class _Update:
        def __init__(self, msg):
            self.message = msg
            self.effective_user = type("U", (), {"id": 7})()
            self.effective_chat = type("C", (), {"id": 1})()

    class _Query(_Msg):
        def __init__(self, msg):
            super().__init__()
            self.from_user = type("U", (), {"id": 7})()
            self.message = msg

        async def answer(self, *a, **k):
            return None

    def test_main_menu_has_music_button(self):
        labels = [b.text for row in self.th.MAIN_KEYBOARD.keyboard for b in row]
        self.assertIn(self.th.MUSIC_BUTTON, labels)

    def test_all_callback_data_fits_limit(self):
        files = [Path("a.mp3"), Path("b.flac")]
        keyboards = [
            self.th._music_keyboard(),
            self.th._music_results_keyboard([self.item]),
            self.th._music_library_keyboard(files),
        ]
        for kb in keyboards:
            for row in kb.inline_keyboard:
                for btn in row:
                    self.assertLessEqual(len(btn.callback_data.encode()), 64,
                                         btn.callback_data)

    def test_results_keyboard_has_play_and_save(self):
        kb = self.th._music_results_keyboard([self.item])
        datas = [b.callback_data for row in kb.inline_keyboard for b in row]
        self.assertIn("mu_play:1", datas)
        self.assertIn("mu_save:1", datas)
        self.assertIn("mu_menu", datas)

    def test_empty_results_keyboard_falls_back_to_menu(self):
        kb = self.th._music_results_keyboard([])
        datas = [b.callback_data for row in kb.inline_keyboard for b in row]
        self.assertIn("mu_search", datas)

    def _fake_run(self, value, log=None):
        """_music_run o'rniga: await qilinadigan, argumentlarni yozib boruvchi."""

        async def runner(context, user_id, arguments):
            if log is not None:
                log.append(arguments)
            return value

        return runner

    def test_button_search_then_number_plays(self):
        th = self.th
        ctx = self._ctx()
        update = self._Update(self._Msg())
        query = self._Query(self._Msg())
        calls: list[dict] = []

        with patch.object(th, "_music_run", new=self._fake_run("🎵 1. Sevara - Trek", calls)):
            self._run(th._handle_music_callback(update, ctx, query, "mu_search"))
            self.assertEqual(ctx.user_data[th._PENDING_MUSIC_KEY], "search")
            self._run(th._handle_music_pending(update, ctx, "search", "sevara"))
            self.assertEqual(ctx.user_data[th._PENDING_MUSIC_KEY], "pick")
            self._run(th._handle_music_pending(update, ctx, "pick", "1"))

        self.assertEqual(calls, [
            {"action": "search", "query": "sevara", "source": "youtube"},
            {"action": "play", "target": "1"},
        ])

    def test_cancel_word_leaves_flow(self):
        th = self.th
        ctx = self._ctx()
        ctx.user_data[th._PENDING_MUSIC_KEY] = "search"
        update = self._Update(self._Msg())

        handled = self._run(th._handle_music_pending(update, ctx, "search", "bekor"))
        self.assertTrue(handled)
        self.assertIsNone(ctx.user_data.get(th._PENDING_MUSIC_KEY))
        self.assertIn("Bekor qilindi", update.message.sent[-1])

    def test_non_number_in_pick_falls_back_to_llm_path(self):
        th = self.th
        ctx = self._ctx()
        update = self._Update(self._Msg())

        handled = self._run(th._handle_music_pending(update, ctx, "pick", "salom"))
        self.assertFalse(handled)
        self.assertIsNone(ctx.user_data.get(th._PENDING_MUSIC_KEY))

    def test_unknown_pending_kind_is_ignored(self):
        th = self.th
        ctx = self._ctx()
        update = self._Update(self._Msg())

        handled = self._run(th._handle_music_pending(update, ctx, "noma'lum", "1"))
        self.assertFalse(handled)
        self.assertIsNone(ctx.user_data.get(th._PENDING_MUSIC_KEY))

    def test_stop_button_calls_tool_directly(self):
        th = self.th
        ctx = self._ctx()
        calls: list[dict] = []
        query = self._Query(self._Msg())

        with patch.object(th, "_music_run", new=self._fake_run("⏹ To'xtatildi: X", calls)):
            self._run(th._handle_music_callback(self._Update(self._Msg()), ctx, query,
                                                "mu_stop"))
        self.assertEqual(calls, [{"action": "stop"}])

    def test_play_button_warns_before_download(self):
        th = self.th
        progress = self._Msg()
        query = self._Query(progress)

        with patch.object(th, "_music_run", new=self._fake_run("▶ Ijro etilmoqda")):
            self._run(th._handle_music_callback(self._Update(progress), self._ctx(),
                                                query, "mu_play:1"))
        self.assertIn("⏳ Qo'shiq yuklab olinmoqda", progress.sent[0])
        self.assertIn("▶ Ijro etilmoqda", progress.sent[1])

    def test_save_button_maps_to_save_action(self):
        th = self.th
        calls: list[dict] = []
        query = self._Query(self._Msg())

        with patch.object(th, "_music_run", new=self._fake_run("💾", calls)):
            self._run(th._handle_music_callback(self._Update(self._Msg()),
                                                self._ctx(), query, "mu_save:2"))
        self.assertEqual(calls, [{"action": "save", "target": "2"}])

    def test_libplay_button_maps_to_library_play(self):
        th = self.th
        calls: list[dict] = []
        query = self._Query(self._Msg())

        with patch.object(th, "_music_run", new=self._fake_run("▶", calls)):
            self._run(th._handle_music_callback(self._Update(self._Msg()), self._ctx(),
                                                query, "mu_libplay:3"))
        self.assertEqual(calls, [{"action": "library_play", "target": "3"}])

    def test_lib_button_lists_and_waits_for_number(self):
        th = self.th
        ctx = self._ctx()
        query_msg = self._Msg()
        query = self._Query(query_msg)

        with patch.object(th, "_music_run", new=self._fake_run("📂 1 trek")), \
             patch.object(music_ops, "library_files",
                          return_value=[Path("Trek A.mp3")]):
            self._run(th._handle_music_callback(self._Update(query_msg), ctx, query,
                                                "mu_lib"))
        self.assertEqual(ctx.user_data.get(th._PENDING_MUSIC_KEY), "lib")
        self.assertIn("📂 1 trek", query_msg.sent[0])

    def test_lib_pending_number_plays_from_library(self):
        th = self.th
        ctx = self._ctx()
        calls: list[dict] = []
        update = self._Update(self._Msg())

        with patch.object(th, "_music_run", new=self._fake_run("▶ Ijro", calls)):
            self._run(th._handle_music_pending(update, ctx, "lib", "2"))
        self.assertEqual(calls, [{"action": "library_play", "target": "2"}])

    def test_add_button_asks_path_then_calls_library_add(self):
        th = self.th
        ctx = self._ctx()
        query = self._Query(self._Msg())
        update = self._Update(self._Msg())
        calls: list[dict] = []

        with patch.object(th, "_music_run", new=self._fake_run("✅ qo'shildi", calls)):
            self._run(th._handle_music_callback(update, ctx, query, "mu_add"))
            self.assertEqual(ctx.user_data[th._PENDING_MUSIC_KEY], "add")
            self._run(th._handle_music_pending(update, ctx, "add", "C:/Music/a.mp3"))
        self.assertEqual(calls, [{"action": "library_add", "target": "C:/Music/a.mp3"}])
        self.assertIsNone(ctx.user_data.get(th._PENDING_MUSIC_KEY))

    def test_unknown_callback_data_is_ignored(self):
        th = self.th
        query = self._Query(self._Msg())
        calls: list[dict] = []

        with patch.object(th, "_music_run", new=self._fake_run("x", calls)):
            self._run(th._handle_music_callback(self._Update(self._Msg()), self._ctx(),
                                                query, "mu_nima_dir"))
        self.assertEqual(calls, [])

    def test_menu_button_press_clears_pending(self):
        """Menyu tugmasi bosilsa musiqa oqimi bekor bo'lib, tugma o'z ishini qiladi."""
        th = self.th
        ctx = self._ctx()
        ctx.user_data[th._PENDING_MUSIC_KEY] = "search"
        msg = self._Msg()
        msg.text = th.MUSIC_BUTTON
        update = self._Update(msg)
        opened = []

        async def fake_music_command(update, context):
            opened.append(True)

        with patch.object(th, "_allowed", return_value=True), \
             patch.object(th, "music_command", new=fake_music_command):
            self._run(th.handle_text(update, ctx))

        self.assertEqual(opened, [True])
        self.assertIsNone(ctx.user_data.get(th._PENDING_MUSIC_KEY))

    # ---- yordamchilar ----
    def _ctx(self):
        if not hasattr(self, "_ctx_obj"):
            self._ctx_obj = type("Ctx", (), {"user_data": {}, "bot": None})()
        return self._ctx_obj

    def _run(self, coro):
        import asyncio

        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


if __name__ == "__main__":
    main(verbosity=2)
