package com.dprokos.tvmedia

import android.net.Uri
import androidx.media3.common.C
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSourceUtil
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.TransferListener
import kotlin.math.max
import kotlin.math.min

/**
 * Μετακινεί τους χρόνους ενός αρχείου υποτίτλων (SRT, WebVTT, SSA/ASS) κατά offsetMs.
 * Θετικό = οι υπότιτλοι εμφανίζονται αργότερα.
 */
object SubtitleShift {
    // 01:02:03,456 (SRT) · 01:02:03.456 ή 02:03.456 (WebVTT)
    private val CUE_TIME = Regex("""(?:(\d+):)?(\d{2}):(\d{2})([,.])(\d{3})""")
    // SSA/ASS: Dialogue: 0,0:00:01.23,0:00:03.45,...
    private val ASS_LINE = Regex("""^(Dialogue:\s*[^,]*,)(\d+:\d{2}:\d{2}\.\d{2}),(\d+:\d{2}:\d{2}\.\d{2}),""")

    fun shift(text: String, offsetMs: Long): String {
        if (offsetMs == 0L) return text
        return text.lineSequence().joinToString("\n") { line ->
            when {
                "-->" in line -> CUE_TIME.replace(line) { m ->
                    val (h, mm, ss, sep, ms) = m.destructured
                    val total = max(0, (h.ifEmpty { "0" }.toLong() * 3600 + mm.toLong() * 60 + ss.toLong()) * 1000 + ms.toLong() + offsetMs)
                    "%02d:%02d:%02d%s%03d".format(total / 3_600_000, total / 60_000 % 60, total / 1000 % 60, sep, total % 1000)
                }
                ASS_LINE.containsMatchIn(line) -> ASS_LINE.replace(line) { m ->
                    "${m.groupValues[1]}${assShift(m.groupValues[2], offsetMs)},${assShift(m.groupValues[3], offsetMs)},"
                }
                else -> line
            }
        }
    }

    private fun assShift(time: String, offsetMs: Long): String {
        val (h, m, rest) = time.split(":")
        val (s, cs) = rest.split(".")
        val total = max(0, (h.toLong() * 3600 + m.toLong() * 60 + s.toLong()) * 1000 + cs.toLong() * 10 + offsetMs)
        return "%d:%02d:%02d.%02d".format(total / 3_600_000, total / 60_000 % 60, total / 1000 % 60, total % 1000 / 10)
    }
}

/**
 * DataSource που περνά τα αρχεία υποτίτλων από το [SubtitleShift] (με τη ρύθμιση συγχρονισμού
 * της στιγμής) και όλα τα υπόλοιπα (βίντεο κλπ.) αυτούσια.
 */
@UnstableApi
class SubtitleShiftDataSource(
    private val upstream: DataSource,
    private val isSubtitle: (Uri) -> Boolean,
    private val offsetMs: () -> Long,
) : DataSource {
    private var data: ByteArray? = null
    private var readPosition = 0
    private var bytesRemaining = 0
    private var uri: Uri? = null

    override fun addTransferListener(transferListener: TransferListener) = upstream.addTransferListener(transferListener)

    override fun open(dataSpec: DataSpec): Long {
        val offset = offsetMs()
        if (offset == 0L || !isSubtitle(dataSpec.uri)) {
            data = null
            return upstream.open(dataSpec)
        }
        val raw = try {
            upstream.open(dataSpec.buildUpon().setPosition(0).setLength(C.LENGTH_UNSET.toLong()).build())
            DataSourceUtil.readToEnd(upstream)
        } finally {
            upstream.close()
        }
        val bytes = SubtitleShift.shift(String(raw, Charsets.UTF_8), offset).toByteArray(Charsets.UTF_8)
        data = bytes
        uri = dataSpec.uri
        readPosition = min(dataSpec.position, bytes.size.toLong()).toInt()
        bytesRemaining = bytes.size - readPosition
        if (dataSpec.length != C.LENGTH_UNSET.toLong()) bytesRemaining = min(bytesRemaining.toLong(), dataSpec.length).toInt()
        return bytesRemaining.toLong()
    }

    override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
        val bytes = data ?: return upstream.read(buffer, offset, length)
        if (length == 0) return 0
        if (bytesRemaining == 0) return C.RESULT_END_OF_INPUT
        val n = min(length, bytesRemaining)
        System.arraycopy(bytes, readPosition, buffer, offset, n)
        readPosition += n
        bytesRemaining -= n
        return n
    }

    override fun getUri(): Uri? = if (data != null) uri else upstream.uri

    override fun getResponseHeaders(): Map<String, List<String>> =
        if (data != null) emptyMap() else upstream.responseHeaders

    override fun close() {
        if (data != null) {
            data = null
            uri = null
        } else {
            upstream.close()
        }
    }

    class Factory(
        private val upstream: DataSource.Factory,
        private val isSubtitle: (Uri) -> Boolean,
        private val offsetMs: () -> Long,
    ) : DataSource.Factory {
        override fun createDataSource(): DataSource =
            SubtitleShiftDataSource(upstream.createDataSource(), isSubtitle, offsetMs)
    }
}
