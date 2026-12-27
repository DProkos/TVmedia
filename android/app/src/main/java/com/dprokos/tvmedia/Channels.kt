package com.dprokos.tvmedia

import android.content.Context
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** Ένα κανάλι της λίστας που οργανώνεις στο TVmedia του υπολογιστή. n = ο αριθμός του. */
data class Channel(
    val n: Int,
    val name: String,
    val url: String,
    val category: String,
    val logo: String,
    val fav: Boolean,
    val userAgent: String?,
    val referer: String?,
)

class ChannelCatalog(val version: String, val categories: List<String>, val channels: List<Channel>) {
    val hasFavorites get() = channels.any { it.fav }

    /** Οι κατηγορίες όπως φαίνονται στην TV: Αγαπημένα, Όλα, και όσες έχουν κανάλια. */
    fun visibleCategories(): List<String> {
        val used = channels.map { it.category }.toSet()
        return listOfNotNull(FAVORITES.takeIf { hasFavorites }, ALL) + categories.filter { it in used }
    }

    fun inCategory(category: String?): List<Channel> = when (category) {
        FAVORITES -> channels.filter { it.fav }
        null, ALL -> channels
        else -> channels.filter { it.category == category }
    }

    fun byNumber(n: Int) = channels.firstOrNull { it.n == n }

    companion object {
        const val FAVORITES = "\u0000fav"
        const val ALL = "\u0000all"
        val EMPTY = ChannelCatalog("", emptyList(), emptyList())

        fun parse(text: String): ChannelCatalog? = runCatching {
            val json = JSONObject(text)
            val cats = json.optJSONArray("categories") ?: JSONArray()
            val list = json.optJSONArray("channels") ?: JSONArray()
            val channels = (0 until list.length()).mapNotNull { i ->
                val o = list.optJSONObject(i) ?: return@mapNotNull null
                val url = o.optString("url").trim()
                if (!url.startsWith("http://", true) && !url.startsWith("https://", true)) return@mapNotNull null
                Channel(
                    n = o.optInt("n", i + 1),
                    name = o.optString("name").ifBlank { url },
                    url = url,
                    category = o.optString("category"),
                    logo = o.optString("logo"),
                    fav = o.optBoolean("fav"),
                    userAgent = o.optString("user_agent").takeIf { it.isNotBlank() },
                    referer = o.optString("referer").takeIf { it.isNotBlank() },
                )
            }
            ChannelCatalog(
                json.optString("version"),
                (0 until cats.length()).map { cats.optString(it) }.filter { it.isNotBlank() },
                channels,
            )
        }.getOrNull()
    }
}

/**
 * Η λίστα καναλιών αποθηκεύεται στην TV (files/channels.json), ώστε τα κανάλια να παίζουν
 * και με κλειστό υπολογιστή. Τη στέλνει το TVmedia του υπολογιστή (POST /channels).
 */
object ChannelStore {
    private var cached: ChannelCatalog? = null
    private val main = Handler(Looper.getMainLooper())

    /** Καλείται (στο main thread) όταν ήρθε νέα λίστα από τον υπολογιστή. */
    var onChanged: (() -> Unit)? = null

    /** Το τελευταίο κανάλι που άνοιξε, για να μένει επιλεγμένο στη λίστα. */
    var lastChannel = 0

    private fun file(context: Context) = File(context.filesDir, "channels.json")

    @Synchronized
    fun get(context: Context): ChannelCatalog {
        cached?.let { return it }
        val catalog = runCatching { ChannelCatalog.parse(file(context).readText()) }.getOrNull() ?: ChannelCatalog.EMPTY
        cached = catalog
        return catalog
    }

    @Synchronized
    fun save(context: Context, text: String): Boolean {
        val catalog = ChannelCatalog.parse(text) ?: return false
        val target = file(context)
        val tmp = File(context.filesDir, "channels.json.tmp")
        tmp.writeText(text)
        if (!tmp.renameTo(target)) {
            target.delete()
            if (!tmp.renameTo(target)) return false
        }
        cached = catalog
        main.post { onChanged?.invoke() }
        return true
    }
}
