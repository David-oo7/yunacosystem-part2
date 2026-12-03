package com.yuna.launcher.platform

import android.content.ActivityNotFoundException
import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import com.yuna.launcher.domain.model.DocFile
import com.yuna.launcher.domain.model.DocKind
import java.io.File
import java.io.FileOutputStream
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Telefon xotirasidagi hujjatlarni (Word/Excel/PDF/PowerPoint) MediaStore orqali
 * topadi va tashqi ko'ruvchi ilovada ACTION_VIEW bilan ochadi.
 *
 * DIQQAT: qo'shimcha og'ir kutubxona (POI/PdfBox) TALAB QILINMAYDI - biz faqat
 * faylni TOPAMIZ va ochishni tegishli ilovaga (WPS/Office/PDF reader) yuklaymiz.
 * MediaStore so'rovi ruxsat talab qilmaydi va scoped storage'ga mos.
 */
class DocumentsSource(context: Context) {

    private val appContext = context.applicationContext
    private val cr = appContext.contentResolver

    private val extsByKind: Map<DocKind, List<String>> = mapOf(
        DocKind.WORD to listOf("doc", "docx", "odt", "rtf"),
        DocKind.EXCEL to listOf("xls", "xlsx", "ods", "csv"),
        DocKind.PDF to listOf("pdf"),
        DocKind.PRESENTATION to listOf("ppt", "pptx", "odp"),
    )

    /** [kind] turidagi (va [nameHint] qismiga mos) fayllarni eng yangidan topadi. */
    suspend fun find(kind: DocKind, nameHint: String?, limit: Int): List<DocFile> =
        withContext(Dispatchers.IO) { runCatching { query(kind, nameHint, limit) }.getOrDefault(emptyList()) }

    private fun query(kind: DocKind, nameHint: String?, limit: Int): List<DocFile> {
        val exts = if (kind == DocKind.ALL) extsByKind.values.flatten() else extsByKind[kind] ?: return emptyList()
        val base = MediaStore.Files.getContentUri("external")
        val proj = arrayOf(
            MediaStore.MediaColumns._ID,
            MediaStore.MediaColumns.DISPLAY_NAME,
            MediaStore.MediaColumns.SIZE,
            MediaStore.MediaColumns.DATE_MODIFIED,
            MediaStore.MediaColumns.MIME_TYPE,
        )
        val nameCol = MediaStore.MediaColumns.DISPLAY_NAME
        val selection = StringBuilder(
            exts.joinToString(" OR ") { "$nameCol LIKE ?" },
        )
        val args = exts.map { "%.$it" }.toMutableList()
        if (!nameHint.isNullOrBlank()) {
            selection.append(" AND $nameCol LIKE ?")
            args += "%$nameHint%"
        }
        val sortOrder = "${MediaStore.MediaColumns.DATE_MODIFIED} DESC"

        val out = ArrayList<DocFile>()
        cr.query(base, proj, selection.toString(), args.toTypedArray(), sortOrder)?.use { c ->
            val idIdx = c.getColumnIndexOrThrow(MediaStore.MediaColumns._ID)
            val nameIdx = c.getColumnIndexOrThrow(MediaStore.MediaColumns.DISPLAY_NAME)
            val sizeIdx = c.getColumnIndexOrThrow(MediaStore.MediaColumns.SIZE)
            val dateIdx = c.getColumnIndexOrThrow(MediaStore.MediaColumns.DATE_MODIFIED)
            val mimeIdx = c.getColumnIndexOrThrow(MediaStore.MediaColumns.MIME_TYPE)
            while (c.moveToNext() && out.size < limit) {
                val id = c.getLong(idIdx)
                val name = c.getString(nameIdx) ?: continue
                val uri = ContentUris.withAppendedId(base, id).toString()
                out += DocFile(
                    name = name,
                    uri = uri,
                    mime = c.getString(mimeIdx) ?: mimeForName(name),
                    sizeBytes = if (c.isNull(sizeIdx)) 0L else c.getLong(sizeIdx),
                    lastModified = (if (c.isNull(dateIdx)) 0L else c.getLong(dateIdx)) * 1000L,
                )
            }
        }
        return out
    }

    /** Hujjatni mos tashqi ilovada ochadi. Handler bo'lmasa NOT_FOUND. */
    fun open(doc: DocFile): LaunchResult {
        val uri = Uri.parse(doc.uri)
        val mime = doc.mime.takeIf { it.isNotBlank() } ?: mimeForName(doc.name)
        val intent = Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, mime)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        return try {
            appContext.startActivity(intent)
            LaunchResult.OK
        } catch (exc: SecurityException) {
            LaunchResult.BLOCKED
        } catch (exc: ActivityNotFoundException) {
            LaunchResult.NOT_FOUND
        } catch (exc: Exception) {
            LaunchResult.NOT_FOUND
        }
    }

    /**
     * Matnni .docx (Word) fayliga aylantirib, telefon xotirasiga
     * `Documents/Yuna` papkasiga saqlaydi. Javob: foydalanuvchiga ko'rsatiladigan
     * xabar (saqlangan manzil bilan). API 29+ scoped MediaStore, undan oldin
     * legacy public Directory + MediaScanner. Blokllovchi IO - shu sabab [withContext].
     */
    suspend fun saveDocx(name: String, bytes: ByteArray): String =
        withContext(Dispatchers.IO) {
            val mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            runCatching {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) saveScoped(name, bytes, mime)
                else saveLegacy(name, bytes, mime)
            }.getOrElse { "Fayl saqlanmadi: ${it.message ?: it.javaClass.simpleName}" }
        }

    private fun saveScoped(name: String, bytes: ByteArray, mime: String): String {
        val values = ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, name)
            put(MediaStore.Downloads.MIME_TYPE, mime)
            put(MediaStore.Downloads.RELATIVE_PATH, "Documents/Yuna")
            put(MediaStore.Downloads.IS_PENDING, 1)
        }
        val collection = MediaStore.Downloads.EXTERNAL_CONTENT_URI
        val item = cr.insert(collection, values)
            ?: return "Fayl saqlanmadi (MediaStore)."
        cr.openOutputStream(item)?.use { it.write(bytes) }
        values.clear()
        values.put(MediaStore.Downloads.IS_PENDING, 0)
        cr.update(item, values, null, null)
        return "Saqlandi: $name (Documents/Yuna). Endi WPS/Office'da ochsa bo'ladi."
    }

    private fun saveLegacy(name: String, bytes: ByteArray, mime: String): String {
        return try {
            val dir = File(
                Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS),
                "Yuna",
            ).apply { mkdirs() }
            val f = File(dir, name)
            FileOutputStream(f).use { it.write(bytes) }
            MediaScannerConnection.scanFile(appContext, arrayOf(f.absolutePath), arrayOf(mime), null)
            "Saqlandi: ${f.absolutePath}"
        } catch (exc: Exception) {
            // Public dir yozib bo'lmasa - ilovaning o'z xotirasiga.
            try {
                val f = File(appContext.getExternalFilesDir(null), name)
                FileOutputStream(f).use { it.write(bytes) }
                "Saqlandi: ${f.absolutePath}"
            } catch (exc2: Exception) {
                "Saqlash xatosi: ${exc2.message}"
            }
        }
    }

    private fun mimeForName(name: String): String = when (name.substringAfterLast('.', "").lowercase()) {
        "pdf" -> "application/pdf"
        "doc" -> "application/msword"
        "docx" -> "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        "xls" -> "application/vnd.ms-excel"
        "xlsx" -> "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        "csv" -> "text/csv"
        "ppt" -> "application/vnd.ms-powerpoint"
        "pptx" -> "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        "odt" -> "application/vnd.oasis.opendocument.text"
        "ods" -> "application/vnd.oasis.opendocument.spreadsheet"
        "odp" -> "application/vnd.oasis.opendocument.presentation"
        "rtf" -> "application/rtf"
        else -> "*/*"
    }
}
