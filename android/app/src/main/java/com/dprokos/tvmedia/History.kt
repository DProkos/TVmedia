package com.dprokos.tvmedia

import android.content.Context
import android.net.Uri
import org.json.JSONArray
import org.json.JSONObject

/** Αρχείο υποτίτλων που παίζει μαζί με το βίντεο (το βρήκε η επέκταση ή το TVmedia του υπολογιστή). */
data class SubtitleTrack(val url: String, val lang: String? = null, val label: String? = null) {
    fun toJson(): JSONObject = JSONObject().put("url", url).putOpt("lang", lang).putOpt("label", label)

    companion object {
        fun listFromJson(text: String?): List<SubtitleTrack> = try {
            val array = JSONArray(text ?: "[]")
            (0 until array.length()).mapNotNull { i ->
                val o = array.optJSONObject(i) ?: return@mapNotNull null
                val url = o.optString("url").trim()
                if (!url.startsWith("http://", true) && !url.startsWith("https://", true)) return@mapNotNull null
                SubtitleTrack(
                    url = url,
                    lang = o.optString("lang").takeIf { it.isNotBlank() },
                    label = o.optString("label").takeIf { it.isNotBlank() },
                )
            }.take(20)
        } catch (e: Exception) {
            emptyList()
        }

        fun listToJson(list: List<SubtitleTrack>): String = JSONArray(list.map { it.toJson() }).toString()
    }
}

/** Ένα βίντεο του ιστορικού, μαζί με ό,τι χρειάζεται για να ξαναπαίξει. */
data class HistoryEntry(
    val url: String,
    val title: String,
    val referer: String? = null,
    val origin: String? = null,
    val userAgent: String? = null,
    val subtitles: List<SubtitleTrack> = emptyList(),
    /** Συγχρονισμός υποτίτλων: θετικό = εμφανίζονται αργότερα. */
    val subtitleOffsetMs: Long = 0,
    val positionMs: Long = 0,
    val durationMs: Long = 0,
    val updatedAt: Long = System.currentTimeMillis(),
) {
    val isLive get() = durationMs <= 0
    val isFinished get() = durationMs > 0 && positionMs >= durationMs * 0.95
    val progress: Float get() = if (durationMs > 0) (positionMs.toFloat() / durationMs).coerceIn(0f, 1f) else 0f

    /** Από πού συνεχίζει: 0 αν μόλις ξεκίνησε ή το τελείωσε. */
    fun resumePositionMs(): Long = if (isLive || isFinished || positionMs < 5_000) 0 else positionMs

    /** Headers που ζητάει ο server του βίντεο (τα στέλνει το TVmedia από τον browser). */
    fun requestHeaders(): Map<String, String> = buildMap {
        referer?.let { put("Referer", it) }
        origin?.let { put("Origin", it) }
    }

    val host: String get() = Uri.parse(url).host ?: ""

    fun toJson(): JSONObject = JSONObject().apply {
        put("url", url)
        put("title", title)
        putOpt("referer", referer)
        putOpt("origin", origin)
        putOpt("userAgent", userAgent)
        if (subtitles.isNotEmpty()) put("subtitles", JSONArray(subtitles.map { it.toJson() }))
        if (subtitleOffsetMs != 0L) put("subtitleOffsetMs", subtitleOffsetMs)
        put("positionMs", positionMs)
        put("durationMs", durationMs)
        put("updatedAt", updatedAt)
    }

    companion object {
        private fun JSONObject.str(key: String): String? =
            if (has(key) && !isNull(key)) getString(key).takeIf { it.isNotBlank() } else null

        fun fromJson(o: JSONObject) = HistoryEntry(
            url = o.getString("url"),
            title = o.str("title") ?: titleFromUrl(o.getString("url")),
            referer = o.str("referer"),
            origin = o.str("origin"),
            userAgent = o.str("userAgent"),
            subtitles = SubtitleTrack.listFromJson(o.optJSONArray("subtitles")?.toString()),
            subtitleOffsetMs = o.optLong("subtitleOffsetMs"),
            positionMs = o.optLong("positionMs"),
            durationMs = o.optLong("durationMs"),
            updatedAt = o.optLong("updatedAt"),
        )
    }
}

/** Το ιστορικό, πιο πρόσφατο πρώτο. Αποθηκεύεται ως JSON στα SharedPreferences. */
class HistoryStore(context: Context) {
    private val prefs = context.getSharedPreferences("history", Context.MODE_PRIVATE)

    @Synchronized
    fun all(): List<HistoryEntry> = try {
        val array = JSONArray(prefs.getString(KEY, "[]"))
        (0 until array.length()).map { HistoryEntry.fromJson(array.getJSONObject(it)) }
    } catch (e: Exception) {
        emptyList()
    }

    fun find(url: String): HistoryEntry? = all().firstOrNull { it.url == url }

    /** Βάζει (ή μετακινεί) το βίντεο στην κορυφή. */
    @Synchronized
    fun put(entry: HistoryEntry) {
        save((listOf(entry) + all().filter { it.url != entry.url }).take(MAX_ITEMS))
    }

    @Synchronized
    fun updateProgress(url: String, positionMs: Long, durationMs: Long) {
        val now = System.currentTimeMillis()
        save(all().map {
            if (it.url == url) {
                it.copy(positionMs = positionMs, durationMs = durationMs, updatedAt = now)
            } else {
                it
            }
        })
    }

    @Synchronized
    fun updateSubtitleOffset(url: String, offsetMs: Long) {
        save(all().map { if (it.url == url) it.copy(subtitleOffsetMs = offsetMs) else it })
    }

    @Synchronized
    fun remove(url: String) = save(all().filter { it.url != url })

    /** Το ίδιο βίντεο με νέο link (π.χ. ταινία του video club από άλλο site): κρατά τη θέση. */
    @Synchronized
    fun moveUrl(oldUrl: String, newUrl: String, referer: String?, origin: String?, userAgent: String?) {
        val list = all()
        if (list.none { it.url == oldUrl } || list.any { it.url == newUrl }) return
        save(list.map {
            if (it.url == oldUrl) it.copy(url = newUrl, referer = referer, origin = origin, userAgent = userAgent) else it
        })
    }

    @Synchronized
    fun clear() = save(emptyList())

    private fun save(list: List<HistoryEntry>) {
        prefs.edit().putString(KEY, JSONArray(list.map { it.toJson() }).toString()).apply()
    }

    private companion object {
        const val KEY = "items"
        const val MAX_ITEMS = 40
    }
}

private val GENERIC_NAMES = setOf("index", "master", "playlist", "video", "stream", "manifest", "media", "chunklist", "play")

/** Τίτλος από το URL όταν δεν δόθηκε άλλος: το όνομα αρχείου, αλλιώς το site. */
fun titleFromUrl(url: String): String {
    val uri = Uri.parse(url)
    val name = (uri.lastPathSegment ?: "")
        .substringBeforeLast('.')
        .replace('_', ' ')
        .replace('.', ' ')
        .trim()
    val looksRandom = name.length > 40 && !name.contains(' ')
    return if (name.isEmpty() || name.lowercase() in GENERIC_NAMES || looksRandom) uri.host ?: url else name
}

/** 1:02:03 ή 4:05 */
fun formatTime(ms: Long): String {
    val total = (ms / 1000).coerceAtLeast(0)
    val h = total / 3600
    val m = (total % 3600) / 60
    val s = total % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%d:%02d".format(m, s)
}
