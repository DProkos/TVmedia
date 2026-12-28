package com.dprokos.tvmedia

import java.text.Normalizer
import java.util.Locale

/**
 * Εικονίδιο για κάθε κατηγορία: είδη του TMDB (ελληνικά ή αγγλικά) και κατηγορίες καναλιών
 * (όπως τις ονομάζεις στον υπολογιστή). Όλα στο ίδιο στυλ λεπτής γραμμής (res/drawable/ic_cat_*).
 */
object CategoryIcons {
    /** Η σειρά μετράει: π.χ. η «Επιστημονική φαντασία» πριν από τη «Φαντασία». */
    private val GENRES = listOf(
        listOf("επιστημονικ", "science", "sci-fi", "sci fi") to R.drawable.ic_cat_scifi,
        listOf("κινουμεν", "animation", "παιδικ", "kids") to R.drawable.ic_cat_animation,
        listOf("δραση", "action") to R.drawable.ic_cat_action,
        listOf("περιπετει", "adventure") to R.drawable.ic_cat_adventure,
        listOf("κωμωδι", "comedy") to R.drawable.ic_cat_comedy,
        listOf("εγκλημ", "αστυνομικ", "crime") to R.drawable.ic_cat_crime,
        listOf("ντοκιμαντερ", "documentary", "reality", "ειδησ", "news") to R.drawable.ic_cat_documentary,
        listOf("οικογενει", "family") to R.drawable.ic_cat_family,
        listOf("φαντασι", "fantasy") to R.drawable.ic_cat_fantasy,
        listOf("ιστορι", "history") to R.drawable.ic_cat_history,
        listOf("τρομου", "τρομος", "horror") to R.drawable.ic_cat_horror,
        listOf("μουσικ", "music") to R.drawable.ic_cat_music,
        listOf("μυστηρι", "mystery") to R.drawable.ic_cat_mystery,
        listOf("ρομαντ", "romance", "soap", "σαπουνοπερ") to R.drawable.ic_cat_romance,
        listOf("θριλερ", "thriller") to R.drawable.ic_cat_thriller,
        listOf("πολεμ", "war") to R.drawable.ic_cat_war,
        listOf("γουεστερν", "western") to R.drawable.ic_cat_western,
        listOf("δραμα", "drama") to R.drawable.ic_cat_drama,
        listOf("τηλεορασ", "tv movie", "talk") to R.drawable.ic_cat_series,
    )

    private val CHANNELS = listOf(
        listOf("αθλητ", "σπορ", "sport", "football", "ποδοσφ", "μπασκετ") to R.drawable.ic_cat_sports,
        listOf("ειδησ", "ενημερ", "news") to R.drawable.ic_cat_news,
        listOf("παιδ", "kids", "cartoon", "κινουμεν") to R.drawable.ic_cat_kids,
        listOf("μουσικ", "music", "radio", "ραδιο") to R.drawable.ic_cat_music,
        listOf("ταινι", "σινεμα", "κινηματογρ", "movie", "cinema", "film") to R.drawable.ic_cat_movies,
        listOf("σειρ", "series") to R.drawable.ic_cat_series,
        listOf("ντοκιμαντερ", "documentar", "φυσ", "nature") to R.drawable.ic_cat_documentary,
        listOf("εκτος λειτουργ", "offline") to R.drawable.ic_cat_offline,
        listOf("ελληνικ", "greek", "διεθν", "international", "ξεν", "world") to R.drawable.ic_cat_globe,
        listOf("μαγειρ", "cook", "food", "life", "lifestyle", "ψυχαγωγ") to R.drawable.ic_cat_family,
    )

    fun forGenre(name: String): Int = match(name, GENRES) ?: R.drawable.ic_cat_tag

    fun forChannelCategory(name: String): Int = when (name) {
        ChannelCatalog.FAVORITES -> R.drawable.ic_cat_favorites
        ChannelCatalog.ALL -> R.drawable.ic_cat_all
        else -> match(name, CHANNELS) ?: match(name, GENRES) ?: R.drawable.ic_cat_series
    }

    private fun match(name: String, table: List<Pair<List<String>, Int>>): Int? {
        val text = normalize(name)
        return table.firstOrNull { (words, _) -> words.any { text.contains(it) } }?.second
    }

    private fun normalize(text: String): String =
        Normalizer.normalize(text.lowercase(Locale.ROOT), Normalizer.Form.NFD)
            .replace(Regex("\\p{Mn}+"), "").replace('ς', 'σ')
}
