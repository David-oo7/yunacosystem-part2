package com.yuna.launcher.platform.doc

import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/**
 * MINIMAL .docx yozuvchi/o'quvchi (og'ir kutubxonasiz - Apache POI shart emas).
 * DOCX aslida ZIP arxiv; biz faqat word/document.xml'ni to'ldiramiz - Word,
 * WPS Office, Google Docs hammasi ochadi.
 *
 * Matn formatlantirish oddiy qoidalar bilan:
 *  - "# " bilan boshlansa 1-darajali sarlavha, "## " -> 2-darajali;
 *  - "- " yoki "* " bilan boshlangan ro'yxat bandi;
 *  - qolgan qatori oddiy paragraf.
 *
 * [extractText] teskari yo'nalish: mavjud .docx ichidan oddiy matn chiqaradi.
 *
 * ANDROIDGA BOGLIQ EMAS - shu sabab JVM unit testlarida tekshiriladi.
 */
object WordDoc {

    /** Matnni (bo'lim-bo'lim) .docx baytlariga aylantiradi. */
    fun build(text: String): ByteArray {
        val body = StringBuilder()
        for (line in text.replace("\r\n", "\n").split("\n")) {
            val t = line.trimEnd()
            when {
                t.startsWith("# ") -> body.append(paragraph(t.removePrefix("# "), "Heading1"))
                t.startsWith("## ") -> body.append(paragraph(t.removePrefix("## "), "Heading2"))
                t.startsWith("### ") -> body.append(paragraph(t.removePrefix("### "), "Heading3"))
                t.startsWith("- ") || t.startsWith("* ") -> body.append(paragraph(t.substring(2), "ListBullet"))
                t.isBlank() -> body.append("<w:p/>")
                else -> body.append(paragraph(t, null))
            }
        }
        val document = XML_DOC_HEAD + body + XML_DOC_TAIL
        val out = ByteArrayOutputStream(8192)
        ZipOutputStream(out.buffered()).use { z ->
            z.putNextEntry(ZipEntry("[Content_Types].xml"))
            z.write(CONTENT_TYPES.toByteArray())
            z.closeEntry()
            z.putNextEntry(ZipEntry("_rels/.rels"))
            z.write(RELS.toByteArray())
            z.closeEntry()
            z.putNextEntry(ZipEntry("word/document.xml"))
            z.write(document.toByteArray())
            z.closeEntry()
        }
        return out.toByteArray()
    }

    private fun paragraph(text: String, style: String?): String {
        val styleRun = if (style != null) "<w:pPr><w:pStyle w:val=\"$style\"/></w:pPr>" else ""
        // \n ichida bo'lsa - <w:br/> bilan qator almashtiramiz.
        val runs = text.split("\n").joinToString("<w:br/>") { esc(it) }
        return "<w:p>$styleRun<w:r><w:t xml:space=\"preserve\">$runs</w:t></w:r></w:p>"
    }

    private fun esc(s: String): String = s
        .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        .replace("\"", "&quot;")

    private const val XML_DOC_HEAD =
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" +
            "<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"><w:body>"
    private const val XML_DOC_TAIL =
        "<w:sectPr><w:pgSz w:w=\"11906\" w:h=\"16838\"/>" +
            "<w:pgMar w:top=\"1134\" w:right=\"1134\" w:bottom=\"1134\" w:left=\"1134\"/></w:sectPr>" +
            "</w:body></w:document>"
    private const val CONTENT_TYPES =
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" +
            "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">" +
            "<Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/>" +
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>" +
            "<Override PartName=\"/word/document.xml\" " +
            "ContentType=\"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml\"/>" +
            "</Types>"
    private const val RELS =
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" +
            "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">" +
            "<Relationship Id=\"rId1\" " +
            "Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" " +
            "Target=\"word/document.xml\"/></Relationships>"

    // ---- O'qish (mavjud hujjatni tushunish uchun) ----

    /**
     * .docx ZIP baytlaridan matnni chiqaradi. Har paragraf yangi qatordan
     * boshlanadi; tablarni saqlaymiz. Katta fayllarda [maxChars] bilan chegaralanadi.
     */
    fun extractText(bytes: ByteArray, maxChars: Int = 60_000): String {
        val xml = readDocumentXml(bytes) ?: return ""
        return xmlToText(xml, maxChars)
    }

    private fun readDocumentXml(bytes: ByteArray): String? {
        return try {
            java.util.zip.ZipInputStream(bytes.inputStream()).use { z ->
                var entry = z.nextEntry
                while (entry != null) {
                    if (entry.name == "word/document.xml") {
                        val bos = ByteArrayOutputStream()
                        z.copyTo(bos)
                        return@use bos.toString("UTF-8")
                    }
                    entry = z.nextEntry
                }
                null
            }
        } catch (_: Exception) {
            null
        }
    }

    /** document.xml matnidan paragraf/runlarni oddiy text'ga aylantiradi. */
    internal fun xmlToText(xml: String, maxChars: Int): String {
        val sb = StringBuilder(xml.length / 2 + 64)
        var i = 0
        var inText = false
        while (i < xml.length && sb.length < maxChars) {
            if (xml[i] == '<') {
                val end = xml.indexOf('>', i)
                if (end < 0) break
                val tag = xml.substring(i + 1, end)
                when {
                    tag == "w:p" || tag.startsWith("w:p ") -> { newline(sb) }
                    tag == "w:t" || tag.startsWith("w:t ") -> inText = true
                    tag == "w:tab" -> sb.append('\t')
                    tag == "w:br" || tag == "w:cr" -> newline(sb)
                    tag.startsWith("/w:t") -> inText = false
                }
                i = end + 1
            } else {
                var end = xml.indexOf('<', i)
                if (end < 0) end = xml.length
                if (inText) sb.append(unescape(xml.substring(i, end)))
                i = end
            }
        }
        return sb.toString().trim()
    }

    private fun newline(sb: StringBuilder) {
        if (sb.isNotEmpty() && sb.last() != '\n') sb.append('\n')
    }

    private fun unescape(s: String): String = s
        .replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", "\"")
        .replace("&apos;", "'")
        .replace("&amp;", "&")
}
