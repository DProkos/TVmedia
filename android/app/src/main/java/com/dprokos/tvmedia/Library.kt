package com.dprokos.tvmedia

import android.content.Context
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** Μια ταινία ή ένα επεισόδιο του video club: αρχείο του υπολογιστή ή link από το internet
 *  (αυτά παίζουν και με τον υπολογιστή κλειστό, με τα headers της σελίδας όπου βρέθηκαν). */
data class LibraryItem(
    val id: String,
    val isEpisode: Boolean,
    val title: String,
    val year: Int,
    val overview: String,
    val poster: String,
    val backdrop: String,
    val rating: Double,
    val genres: List<String>,
    val added: Long,
    val url: String,
    val subtitles: List<SubtitleTrack>,
    val series: String,
    val seriesId: String,
    val seriesOverview: String,
    val season: Int,
    val episode: Int,
    val episodeTitle: String,
    val still: String,
    val referer: String = "",
    val origin: String = "",
    val userAgent: String = "",
) {
    val code get() = "S%02dE%02d".format(season, episode)

    /** Ο τίτλος στο ιστορικό και στον player. */
    val playTitle get() = if (isEpisode) listOf(series, code, episodeTitle).filter { it.isNotBlank() }.joinToString(" · ")
        else if (year > 0) "$title ($year)" else title
}

/** Μια σειρά: τα επεισόδιά της ταξινομημένα κατά σεζόν και επεισόδιο. */
class Series(val id: String, val episodes: List<LibraryItem>) {
    private val first get() = episodes.first()
    val title get() = first.series.ifBlank { first.title }
    val poster get() = first.poster
    val backdrop get() = first.backdrop
    val overview get() = first.seriesOverview.ifBlank { first.overview }
    val year get() = first.year
    val rating get() = first.rating
    val genres get() = first.genres
    val added get() = episodes.maxOf { it.added }
    val seasons get() = episodes.map { it.season }.distinct().sorted()
}

/** Κάτι που φαίνεται σαν αφίσα: ταινία, σειρά ή (στο «Συνέχισε») επεισόδιο. */
sealed class Poster {
    data class Movie(val item: LibraryItem) : Poster()
    data class Show(val series: Series) : Poster()
    data class Episode(val item: LibraryItem) : Poster()
}

class LibraryCatalog(val version: String, val items: List<LibraryItem>) {
    val movies: List<LibraryItem> = items.filter { !it.isEpisode }.sortedBy { it.title.lowercase() }
    val series: List<Series> = items.filter { it.isEpisode }.groupBy { it.seriesId }
        .map { (id, list) -> Series(id, list.sortedWith(compareBy({ it.season }, { it.episode }))) }
        .sortedBy { it.title.lowercase() }

    fun byUrl(url: String) = items.firstOrNull { it.url == url }
    fun seriesById(id: String) = series.firstOrNull { it.id == id }

    /** Ταινίες και σειρές μαζί, πιο πρόσφατες πρώτα. */
    fun recentlyAdded(limit: Int = 20): List<Poster> =
        (movies.map { Poster.Movie(it) to it.added } + series.map { Poster.Show(it) to it.added })
            .sortedByDescending { it.second }.take(limit).map { it.first }

    /** Είδη με τουλάχιστον [min] ταινίες ή σειρές, τα πιο γεμάτα πρώτα. */
    fun genres(min: Int = 3): List<Pair<String, List<Poster>>> {
        val map = LinkedHashMap<String, MutableList<Poster>>()
        movies.forEach { m -> m.genres.forEach { map.getOrPut(it) { mutableListOf() } += Poster.Movie(m) } }
        series.forEach { s -> s.genres.forEach { map.getOrPut(it) { mutableListOf() } += Poster.Show(s) } }
        return map.filter { it.value.size >= min }.toList().sortedByDescending { it.second.size }
    }

    companion object {
        val EMPTY = LibraryCatalog("", emptyList())

        fun parse(text: String): LibraryCatalog? = runCatching {
            val json = JSONObject(text)
            val list = json.optJSONArray("items") ?: JSONArray()
            val items = (0 until list.length()).mapNotNull { i ->
                val o = list.optJSONObject(i) ?: return@mapNotNull null
                val url = o.optString("url")
                if (!url.startsWith("http://") && !url.startsWith("https://")) return@mapNotNull null
                val genres = o.optJSONArray("genres")
                LibraryItem(
                    id = o.optString("id", url),
                    isEpisode = o.optString("type") == "episode",
                    title = o.optString("title"),
                    year = o.optInt("year"),
                    overview = o.optString("overview"),
                    poster = o.optString("poster"),
                    backdrop = o.optString("backdrop"),
                    rating = o.optDouble("rating", 0.0).let { if (it.isNaN()) 0.0 else it },
                    genres = if (genres == null) emptyList() else (0 until genres.length()).map { genres.optString(it) },
                    added = o.optLong("added"),
                    url = url,
                    subtitles = o.optJSONArray("subtitles")?.let { SubtitleTrack.listFromJson(it.toString()) } ?: emptyList(),
                    series = o.optString("series"),
                    seriesId = o.optString("series_id"),
                    seriesOverview = o.optString("series_overview"),
                    season = o.optInt("season"),
                    episode = o.optInt("episode"),
                    episodeTitle = o.optString("episode_title"),
                    still = o.optString("still"),
                    referer = o.optString("referer"),
                    origin = o.optString("origin"),
                    userAgent = o.optString("user_agent"),
                )
            }
            LibraryCatalog(json.optString("version"), items)
        }.getOrNull()
    }
}

/** Η βιβλιοθήκη αποθηκεύεται στην TV (files/library.json). Τη στέλνει ο υπολογιστής (POST /library). */
object LibraryStore {
    private var cached: LibraryCatalog? = null
    private val main = Handler(Looper.getMainLooper())

    /** Καλείται (στο main thread) όταν ήρθε νέα βιβλιοθήκη από τον υπολογιστή. */
    var onChanged: (() -> Unit)? = null

    private fun file(context: Context) = File(context.filesDir, "library.json")

    @Synchronized
    fun get(context: Context): LibraryCatalog {
        cached?.let { return it }
        val catalog = runCatching { LibraryCatalog.parse(file(context).readText()) }.getOrNull() ?: LibraryCatalog.EMPTY
        cached = catalog
        return catalog
    }

    @Synchronized
    fun save(context: Context, text: String): Boolean {
        val catalog = LibraryCatalog.parse(text) ?: return false
        // Ταινία από το internet με νέο link (ίδιο id): η θέση στο ιστορικό περνά στο νέο link.
        val previous = get(context).items.associateBy { it.id }
        val history = HistoryStore(context)
        for (item in catalog.items) {
            val old = previous[item.id] ?: continue
            if (old.url != item.url) {
                history.moveUrl(old.url, item.url, item.referer.ifBlank { null }, item.origin.ifBlank { null },
                    item.userAgent.ifBlank { null })
            }
        }
        val target = file(context)
        val tmp = File(context.filesDir, "library.json.tmp")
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

/** Άνοιγμα ταινίας/επεισοδίου στον player (συνεχίζει από το ιστορικό). */
fun libraryPlayIntent(context: Context, item: LibraryItem, startOver: Boolean = false): android.content.Intent =
    android.content.Intent(context, PlayerActivity::class.java)
        .setData(android.net.Uri.parse(item.url))
        .putExtra(PlayerActivity.EXTRA_TITLE, item.playTitle)
        .putExtra(PlayerActivity.EXTRA_START_OVER, startOver)
        .putExtra(PlayerActivity.EXTRA_SUBTITLES, SubtitleTrack.listToJson(item.subtitles))
        .apply {
            if (item.referer.isNotBlank()) putExtra(PlayerActivity.EXTRA_REFERER, item.referer)
            if (item.origin.isNotBlank()) putExtra(PlayerActivity.EXTRA_ORIGIN, item.origin)
            if (item.userAgent.isNotBlank()) putExtra(PlayerActivity.EXTRA_USER_AGENT, item.userAgent)
        }
