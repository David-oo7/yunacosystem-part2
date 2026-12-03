package com.yuna.launcher

import com.yuna.launcher.assistant.online.JsonMini
import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.YunaState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Oflayn qoidalar + JSON o'quvchi + qahramon holatlari testlari.
 * (Prompt 6-bo'lim: oflayn rejim "AI javobini uydirmasligi" kerak.)
 */
class OfflineRulesTest {

    // 2026-10-23 ga mos sobit soat (test natijasi vaqtdan mustaqil bo'lsin).
    private val offline = OfflineAssistant(clock = { 1_792_700_000_000L })
    private val named = AssistantSettings(userName = "Dilnoza", aiBaseUrl = "https://x.test/v1", aiModel = "m")

    @Test
    fun `greeting rule answers with user name`() {
        val answer = offline.respond("Salom Yuna!", named)
        assertNotNull(answer)
        assertTrue(answer!!.contains("Dilnoza"))
    }

    @Test
    fun `time and date rules use fixed clock`() {
        val time = offline.respond("hozir soat nechchi?", AssistantSettings())
        assertNotNull(time)
        assertTrue(time!!.startsWith("Hozir soat "))
        assertTrue(time.contains("Sana: 2026-"))

        val date = offline.respond("bugun sana necha?", AssistantSettings())
        assertNotNull(date)
    }

    @Test
    fun `help rule lists supported commands`() {
        val help = offline.respond("qanday yordam bera olasiz?", named)
        assertNotNull(help)
        assertTrue(help!!.contains("YouTube'ni och"))
        assertTrue(help.contains("ilovalar ro'yxatini ko'rsat"))
        assertTrue(help.contains("sozlamalarni och"))
    }

    @Test
    fun `unknown question is not answered offline (no invented facts)`() {
        assertNull(offline.respond("Olimpiada rekordlari haqida gapirib ber", AssistantSettings()))
        assertTrue(offline.honestNoAnswer(AssistantSettings(userName = "Sardor")).contains("Internet yo'q"))
    }

    @Test
    fun `normalize keeps apostrophe and question mark but drops other punctuation`() {
        assertEquals("youtube'ni och", offline.normalize("  YouTube’ni OCH!!  "))
        assertEquals("soat nechchi?", offline.normalize("Soat nechchi?"))
        assertEquals("kompyuter 10 tez", offline.normalize("Kompyuter #10 tez!"))
    }

    // ---- Qahramon holatlari (prompt 4-bo'lim: aynan 7 ta) ----
    @Test
    fun `character has exactly the seven required states`() {
        assertEquals(
            listOf("IDLE", "HAPPY", "THINKING", "SPEAKING", "LISTENING", "SLEEPY", "SURPRISED"),
            YunaState.entries.map { it.name },
        )
        assertEquals(YunaState.SLEEPY, YunaState.fromName("sleepy"))
        assertEquals(YunaState.IDLE, YunaState.fromName("not-a-state"))
        assertEquals(YunaState.IDLE, YunaState.fromName(null))
    }

    // ---- Mini JSON o'quvchi (AI javoblari shu orqali o'qiladi) ----
    @Test
    fun `json reader parses nested api response`() {
        val node = JsonMini.parse(
            """{"choices":[{"message":{"content":"Salom \"Yuna\"\n2+2=4"}}],"n":2,"ok":true,"e":null}"""
        )
        assertNotNull(node)
        assertEquals(
            "Salom \"Yuna\"\n2+2=4",
            node!!.dig("choices", 0, "message", "content")?.asText(),
        )
        assertEquals(2.0, (node["n"] as com.yuna.launcher.assistant.online.JsonNode.Num).value, 0.001)
        assertTrue((node["ok"] as com.yuna.launcher.assistant.online.JsonNode.Bool).value)
        assertEquals(
            com.yuna.launcher.assistant.online.JsonNode.NullValue,
            node["e"],
        )
    }

    @Test
    fun `json reader returns null for broken input and escapes strings`() {
        assertNull(JsonMini.parse("{not json"))
        assertNull(JsonMini.parse(""))
        assertNull(JsonMini.parse("""{"a":[1,2"""))
        assertEquals("""a\"b""", JsonMini.escape("a\"b"))
        assertEquals("tab\\t", JsonMini.escape("tab\t"))
    }

    @Test
    fun `json reader reads array of objects`() {
        val node = JsonMini.parse("""{"data":[{"id":1},{"id":2}]}""")
        assertEquals(2.0, node!!.dig("data", 1, "id")?.let { (it as com.yuna.launcher.assistant.online.JsonNode.Num).value } ?: 0.0, 0.001)
    }
}
