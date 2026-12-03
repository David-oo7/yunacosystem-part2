package com.yuna.launcher

import com.yuna.launcher.platform.doc.WordDoc
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * WordDoc sof (.docx) yozuvchi/o'quvchining JVM testlari - Android kerak emas.
 * Matnni .docx ga yig'ish va teskari o'qish (round-trip) tekshiriladi.
 */
class WordDocTest {

    @Test
    fun `build then extractText round-trips headings bullets and text`() {
        val source = "# Sarlavha\n\nKirish gap.\n- birinchi band\n- ikkinchi band\nYakun."
        val text = WordDoc.extractText(WordDoc.build(source))
        assertTrue(text.contains("Sarlavha"))
        assertTrue(text.contains("Kirish gap."))
        assertTrue(text.contains("birinchi band"))
        assertTrue(text.contains("ikkinchi band"))
        assertTrue(text.contains("Yakun."))
    }

    @Test
    fun `escapes xml special characters safely`() {
        val text = WordDoc.extractText(WordDoc.build("Matn <teg> va & belgisi"))
        assertTrue(text.contains("<teg>"))
        assertTrue(text.contains("&"))
    }

    @Test
    fun `empty text still yields valid empty docx`() {
        val bytes = WordDoc.build("")
        assertTrue(bytes.isNotEmpty())
        assertEquals("", WordDoc.extractText(bytes))
    }
}
