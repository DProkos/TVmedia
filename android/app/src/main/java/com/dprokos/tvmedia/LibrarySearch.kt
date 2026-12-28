package com.dprokos.tvmedia

import java.text.Normalizer
import java.util.Locale

/** Ό,τι βρέθηκε: ταινίες, σειρές και (όταν ταιριάζει μόνο ο τίτλος τους) επεισόδια. */
class SearchResult(val movies: List<LibraryItem>, val series: List<Series>, val episodes: List<LibraryItem>) {
    val total get() = movies.size + series.size + episodes.size
    val isEmpty get() = total == 0

    /** Το πρώτο που βρέθηκε, για το φόντο της οθόνης αναζήτησης. */
    val firstBackdrop get() = movies.firstOrNull()?.backdrop ?: series.firstOrNull()?.backdrop
        ?: episodes.firstOrNull()?.backdrop
}

/** Αναζήτηση στο video club: με ή χωρίς τόνους, ελληνικά ή greeklish, μέσα σε μία κατηγορία (είδος). */
object LibrarySearch {
    fun find(catalog: LibraryCatalog, query: String, genre: String): SearchResult {
        val words = normalize(query).split(' ').filter { it.isNotBlank() }
        val latin = words.map { greeklish(it) }
        fun matches(vararg texts: String): Boolean {
            if (words.isEmpty()) return true
            val hay = normalize(texts.joinToString(" "))
            if (words.all { hay.contains(it) }) return true
            // Το πληκτρολόγιο της TV είναι συχνά μόνο αγγλικό: το «alfa» βρίσκει το «Άλφα».
            val hayLatin = greeklish(hay)
            return latin.all { hayLatin.contains(it) }
        }
        fun inGenre(genres: List<String>) = genre.isEmpty() || genre in genres
        val movies = catalog.movies.filter {
            inGenre(it.genres) && matches(it.title, it.year.takeIf { y -> y > 0 }?.toString() ?: "")
        }
        val inCategory = catalog.series.filter { inGenre(it.genres) }
        val series = inCategory.filter { matches(it.title) }
        // Επεισόδια μόνο όταν ταιριάζει ο τίτλος τους (όχι όλα τα επεισόδια μιας σειράς που βρέθηκε)·
        // μόνο κατηγορία, χωρίς κείμενο: φτάνουν οι σειρές.
        val episodes = if (words.isEmpty()) emptyList() else inCategory.filter { !matches(it.title) }
            .flatMap { it.episodes }.filter { matches(it.series, it.episodeTitle, it.code) }
        return SearchResult(movies, series, episodes)
    }

    /** Τα είδη του video club με το πόσα έχει το καθένα, τα πιο γεμάτα πρώτα. */
    fun genres(catalog: LibraryCatalog): List<Pair<String, Int>> =
        (catalog.movies.flatMap { it.genres } + catalog.series.flatMap { it.genres })
            .filter { it.isNotBlank() }.groupingBy { it }.eachCount().toList()
            .sortedWith(compareByDescending<Pair<String, Int>> { it.second }.thenBy { it.first })

    /** Ελληνικά και greeklish στην ίδια μορφή (θ/th, ξ/ks/x, η/i, ω/o, β/v/b, ου/ou …). */
    private fun greeklish(text: String): String {
        val out = StringBuilder()
        for (c in text) out.append(GREEK[c] ?: c.toString())
        return out.toString()
            .replace("th", "8").replace("ks", "3").replace("ps", "4").replace("ch", "x")
            .replace("ou", "oi").replace('b', 'v').replace('y', 'i').replace('w', 'o')
            .replace('u', 'i').replace('h', 'i').replace('j', 'g').replace('c', 'k')
    }

    /** Πεζά, χωρίς τόνους: το «αλφα» βρίσκει το «Άλφα». */
    private fun normalize(text: String): String =
        Normalizer.normalize(text.lowercase(Locale.ROOT), Normalizer.Form.NFD)
            .replace(Regex("\\p{Mn}+"), "")
            .replace('ς', 'σ')
            .replace(Regex("[^\\p{L}\\p{N}]+"), " ")

    private val GREEK = mapOf(
        'α' to "a", 'β' to "v", 'γ' to "g", 'δ' to "d", 'ε' to "e", 'ζ' to "z", 'η' to "i", 'θ' to "8",
        'ι' to "i", 'κ' to "k", 'λ' to "l", 'μ' to "m", 'ν' to "n", 'ξ' to "3", 'ο' to "o", 'π' to "p",
        'ρ' to "r", 'σ' to "s", 'τ' to "t", 'υ' to "i", 'φ' to "f", 'χ' to "x", 'ψ' to "4", 'ω' to "o",
    )
}
