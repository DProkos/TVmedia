package com.dprokos.tvmedia

import android.app.Activity
import android.app.AlertDialog
import android.os.Bundle
import android.view.KeyEvent
import android.view.LayoutInflater
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import java.util.Locale

/** Μια σειρά του video club: σεζόν αριστερά, επεισόδια δεξιά (με το πόσο έχεις δει το καθένα). */
class SeriesActivity : Activity() {
    private lateinit var seasonsView: LinearLayout
    private lateinit var episodesView: LinearLayout
    private lateinit var store: HistoryStore
    private var series: Series? = null
    private var season = 0
    private var focusedUrl: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Device.lockListOrientation(this)
        setContentView(R.layout.activity_series)
        store = HistoryStore(this)
        seasonsView = findViewById(R.id.seasons)
        episodesView = findViewById(R.id.episodes)
        val id = intent.getStringExtra(EXTRA_SERIES)
        val found = id?.let { LibraryStore.get(this).seriesById(it) }
        if (found == null) {
            finish()
            return
        }
        series = found
        findViewById<TextView>(R.id.series_title).text = found.title
        findViewById<TextView>(R.id.series_overview).text = found.overview
        val parts = mutableListOf<String>()
        if (found.year > 0) parts += found.year.toString()
        if (found.rating > 0) parts += "★ " + String.format(Locale.getDefault(), "%.1f", found.rating)
        parts += getString(R.string.library_episodes, found.episodes.size)
        parts += found.genres.take(3)
        findViewById<TextView>(R.id.series_meta).text = parts.joinToString("  ·  ")
        val backdrop = findViewById<ImageView>(R.id.backdrop)
        val metrics = resources.displayMetrics
        ImageLoader.load(backdrop, found.backdrop, metrics.widthPixels / 2, metrics.heightPixels / 2) { }
    }

    override fun onResume() {
        super.onResume()
        val s = series ?: return
        // Ξεκινά από τη σεζόν του επεισοδίου που είδες τελευταίο (ή την πρώτη).
        if (season == 0) {
            val history = store.all()
            val last = history.firstNotNullOfOrNull { entry -> s.episodes.firstOrNull { it.url == entry.url } }
            season = last?.season ?: s.seasons.first()
            focusedUrl = last?.url
        }
        renderSeasons(s)
        renderEpisodes(s, focus = true)
    }

    private fun renderSeasons(s: Series) {
        seasonsView.removeAllViews()
        val inflater = LayoutInflater.from(this)
        for (number in s.seasons) {
            val item = inflater.inflate(R.layout.item_category, seasonsView, false) as TextView
            Device.asChip(item, seasonsView)
            item.text = if (number == 0) getString(R.string.library_episodes, s.episodes.count { it.season == 0 })
                else getString(R.string.library_season, number)
            item.isSelected = number == season
            item.tag = number
            val select = {
                if (season != number) {
                    season = number
                    for (i in 0 until seasonsView.childCount) {
                        seasonsView.getChildAt(i).isSelected = seasonsView.getChildAt(i).tag == number
                    }
                    renderEpisodes(s, focus = false)
                }
            }
            item.setOnFocusChangeListener { _, hasFocus -> if (hasFocus) select() }
            item.setOnClickListener { select() }
            item.setOnKeyListener { _, keyCode, event ->
                if (keyCode == KeyEvent.KEYCODE_DPAD_RIGHT && event.action == KeyEvent.ACTION_DOWN) {
                    episodesView.getChildAt(0)?.requestFocus()
                    true
                } else {
                    false
                }
            }
            seasonsView.addView(item)
        }
    }

    private fun renderEpisodes(s: Series, focus: Boolean) {
        episodesView.removeAllViews()
        val inflater = LayoutInflater.from(this)
        val history = store.all().associateBy { it.url }
        val density = resources.displayMetrics.density
        val episodes = s.episodes.filter { it.season == season }
        for (episode in episodes) {
            val row = inflater.inflate(R.layout.item_episode, episodesView, false)
            row.tag = episode
            val name = episode.episodeTitle.ifBlank { getString(R.string.library_episode, episode.episode) }
            row.findViewById<TextView>(R.id.episode_title).text = "${episode.episode}. $name"
            row.findViewById<TextView>(R.id.episode_overview).text = episode.overview
            val still = row.findViewById<ImageView>(R.id.still)
            ImageLoader.load(still, episode.still.ifBlank { episode.backdrop }, (160 * density).toInt(), (90 * density).toInt()) { }
            val entry = history[episode.url]
            val done = when {
                entry == null -> 0f
                entry.isFinished -> 1f
                else -> entry.progress
            }
            val bar = row.findViewById<View>(R.id.progress)
            bar.layoutParams = bar.layoutParams.apply { width = (160 * density * done).toInt() }
            bar.visibility = if (done > 0f) View.VISIBLE else View.GONE
            row.setOnFocusChangeListener { v, hasFocus ->
                val scale = if (hasFocus) 1.02f else 1f
                v.animate().scaleX(scale).scaleY(scale).setDuration(120).start()
                if (hasFocus) focusedUrl = episode.url
            }
            row.setOnClickListener {
                if (Device.isTouch(this)) startActivity(DetailsActivity.intent(this, episode))
                else play(episode, startOver = false)
            }
            // Κατεβασμένο: ένα ✓ δίπλα στον τίτλο (κινητό/tablet).
            if (Device.isTouch(this) && Downloads.get(this, episode.id)?.isDone == true) {
                val mark = android.text.SpannableString("  ●")
                @Suppress("DEPRECATION")
                mark.setSpan(android.text.style.ForegroundColorSpan(resources.getColor(R.color.offline)), 0, mark.length, 0)
                row.findViewById<TextView>(R.id.episode_title).append(mark)
            }
            row.setOnLongClickListener {
                options(episode)
                true
            }
            row.setOnKeyListener { _, keyCode, event ->
                if (event.action != KeyEvent.ACTION_DOWN) return@setOnKeyListener false
                when (keyCode) {
                    KeyEvent.KEYCODE_MENU -> {
                        options(episode)
                        true
                    }
                    KeyEvent.KEYCODE_DPAD_LEFT -> {  // πίσω στη σεζόν που φαίνεται
                        (0 until seasonsView.childCount).map { seasonsView.getChildAt(it) }
                            .firstOrNull { it.tag == season }?.requestFocus()
                        true
                    }
                    else -> false
                }
            }
            episodesView.addView(row)
        }
        if (focus && Device.isTv(this)) {
            val index = episodes.indexOfFirst { it.url == focusedUrl }.coerceAtLeast(0)
            episodesView.post { episodesView.getChildAt(index)?.requestFocus() }
        }
    }

    private fun play(episode: LibraryItem, startOver: Boolean) {
        focusedUrl = episode.url
        startActivity(libraryPlayIntent(this, episode, startOver))
    }

    private fun options(episode: LibraryItem) {
        val resume = store.find(episode.url)?.resumePositionMs() ?: 0
        val choices = mutableListOf<Pair<String, () -> Unit>>()
        if (resume > 0) {
            choices += getString(R.string.option_resume, formatTime(resume)) to { play(episode, false) }
            choices += getString(R.string.option_start_over) to { play(episode, true) }
        } else {
            choices += getString(R.string.option_play) to { play(episode, true) }
        }
        if (Device.isTouch(this)) {
            choices += DownloadUi.buttonLabel(this, Downloads.get(this, episode.id)) to
                { DownloadUi.action(this, episode) { renderEpisodes(series ?: return@action, focus = false) } }
        }
        AlertDialog.Builder(this, R.style.Theme_TVmedia_Dialog)
            .setTitle(episode.playTitle)
            .setItems(choices.map { it.first }.toTypedArray()) { _, which -> choices[which].second() }
            .show()
    }

    companion object {
        const val EXTRA_SERIES = "series"
    }
}
