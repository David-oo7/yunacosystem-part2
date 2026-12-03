package com.yuna.launcher.voice.edge

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * EdgeSecMsGec v2 tokeni - OLTIN VEKTORLAR.
 * Qiymatlar shu kompyuterda haqiqiy `edge-tts 7.3.1` (Python) kutubxonasining
 * `edge_tts.drm.generate_sec_ms_gec_v2(unix_timestamp=...)` funksiyasidan
 * olingan. Port shu vektorlar bilan tasdiqlangan.
 */
class EdgeSecMsGecTest {

    @Test
    fun goldenVectorsMatchPythonEdgeTts731() {
        assertEquals(
            "60D9558AD0B40105-C7A0880B407A7D4A0C4F98385B738E78142734E3C034F77E220817DA552F1BEA",
            EdgeSecMsGec.generate(1761465000.0),
        )
        // 5 daqiqalik deraja: 13.5 sekundlik farq tokenni O'ZGARTIRMAYDI.
        assertEquals(
            "60D9558AD0B40105-C7A0880B407A7D4A0C4F98385B738E78142734E3C034F77E220817DA552F1BEA",
            EdgeSecMsGec.generate(1761465013.5),
        )
        assertEquals(
            "52BC7A17B50DFEC9-28C4394775C8751CD2F6859C030C06DB1489ACAB3B3A7651831FC26895177ED6",
            EdgeSecMsGec.generate(0.0),
        )
        assertEquals(
            "BA405D1577B8E0CE-61F01E88539977A1A1E969572D82EECFA45FB1E5DEBD122D6ACBAF0054F959E5",
            EdgeSecMsGec.generate(1234567890.123),
        )
    }

    @Test
    fun tokenShapeIsHex16DashHex64() {
        val token = EdgeSecMsGec.generateNow()
        val parts = token.split("-")
        assertEquals(2, parts.size)
        assertEquals(16, parts[0].length)
        assertEquals(64, parts[1].length)
        assertTrue(parts[0] + parts[1], (parts[0] + parts[1]).all { it in "0123456789ABCDEF" })
    }
}

/** EdgeTts yordamchi funksiyalari (tozalash/escape/bo'lish/sana). */
class EdgeTtsHelpersTest {

    @Test
    fun removesIncompatibleControlCharacters() {
        val dirty = buildString {
            append('A'); append('\u0000'); append('B'); append('\n'); append('C')
            append('\u000B'); append('D'); append('\u001F'); append('E')
        }
        val clean = EdgeTts.removeIncompatibleCharacters(dirty)
        // \n (10) saqlanadi, qolgan nazorat belgilari bo'shliq bilan almashtiriladi.
        assertEquals("A B\nC D E", clean)
    }

    @Test
    fun escapesXmlEntities() {
        assertEquals(
            "&lt;salam&gt; &amp; &quot;qizil&quot; &#x27;ko\u2018k&#x27;",
            EdgeTts.escapeXml("<salam> & \"qizil\" 'ko\u2018k'"),
        )
    }

    @Test
    fun splitsChunksAtWordBoundariesUnderLimit() {
        val word = "salom"
        val text = "$word ".repeat(2000).trim() // ~12000 bayt
        val chunks = EdgeTts.splitChunks(EdgeTts.escapeXml(text), 4096)
        assertTrue("kamida 3 bo'lak bo'lishi kerak", chunks.size >= 3)
        for (chunk in chunks) {
            assertTrue(
                "bo'lak 4096 baytdan oshmasin: ${chunk.toByteArray().size}",
                chunk.toByteArray(Charsets.UTF_8).size <= 4096,
            )
            assertTrue(chunk.isNotEmpty())
        }
        // Bo'shliqlar qayta birlashtirilganda asl matn chiqadi.
        assertEquals(text, chunks.joinToString(" "))
    }

    @Test
    fun blankTextProducesNoChunks() {
        assertEquals(emptyList<String>(), EdgeTts.splitChunks("   ", 4096))
    }

    @Test
    fun javascriptDateLooksLikeEdgeProtocolFormat() {
        // "Mon Oct 26 2026 12:34:56 GMT+0000 (Coordinated Universal Time)"
        val date = EdgeTts.javascriptDate()
        assertTrue(date, Regex("^[A-Z][a-z]{2} [A-Z][a-z]{2} \\d{2} \\d{4} \\d{2}:\\d{2}:\\d{2} GMT\\+0000 \\(Coordinated Universal Time\\)$").matches(date))
    }
}
