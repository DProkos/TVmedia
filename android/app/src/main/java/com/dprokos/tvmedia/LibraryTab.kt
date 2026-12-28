package com.dprokos.tvmedia

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Outline
import android.view.KeyEvent
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.ViewOutlineProvider
import android.widget.ImageView
import android.widget.TextView
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import java.util.Locale

/**
 * Η καρτέλα «Video club» της αρχικής οθόνης: πάνω τα στοιχεία της αφίσας που έχει την
 * εστίαση (φόντο, τίτλος, περιγραφή), από κάτω σειρές με αφίσες (Συνέχισε, Πρόσφατα,
 * Ταινίες, Σειρές, είδη).
 */
class LibraryTab(private val activity: Activity, root: View) {
    private val rows: RecyclerView = root.findViewById(R.id.library_rows)
    private val heroTitle: TextView = root.findViewById(R.id.hero_title)
    private val heroMeta: TextView = root.findViewById(R.id.hero_meta)
    private val heroOverview: TextView = root.findViewById(R.id.hero_overview)
    private val heroBackdrop: ImageView = root.findViewById(R.id.hero_backdrop)
    private val store = HistoryStore(activity)
    private val rowsAdapter = RowsAdapter()
    private val pool = RecyclerView.RecycledViewPool()
    private var progress: Map<String, Float> = emptyMap()
    private var pendingHero: Poster? = null
    private val heroTask = Runnable { pendingHero?.let { showHero(it) } }
    /** Κινητό: η μεγάλη εικόνα πάνω δείχνει μια ταινία, με Play· πάτημα ανοίγει τα στοιχεία της. */
    private val heroPlay: TextView? = root.findViewById(R.id.hero_play)
    private var heroPoster: Poster? = null
    /** Κινητό: όσα έχουν κατέβει (κεχριμπαρένιο σημάδι στην αφίσα). */
    private var downloaded: Set<String> = emptySet()

    /** Μια σειρά αφισών: τίτλος, εικονίδιο (είδος/τύπος) και οι αφίσες. */
    private class Row(val title: String, val posters: List<Poster>, val icon: Int)

    init {
        rows.layoutManager = LinearLayoutManager(activity)
        rows.adapter = rowsAdapter
        root.findViewById<View>(R.id.hero)?.setOnClickListener { heroPoster?.let { open(it) } }
        heroPlay?.setOnClickListener {
            when (val p = heroPoster) {
                is Poster.Movie -> activity.startActivity(libraryPlayIntent(activity, p.item))
                is Poster.Episode -> activity.startActivity(libraryPlayIntent(activity, p.item))
                is Poster.Show, null -> p?.let { open(it) }
            }
        }
        rows.itemAnimator = null
        pool.setMaxRecycledViews(0, 40)
        // Η εστίαση έφυγε από τις σειρές (π.χ. στις καρτέλες): όλες ξανά ίδιες.
        rows.viewTreeObserver.addOnGlobalFocusChangeListener { _, _ -> rows.post { highlightRows() } }
    }

    val isEmpty get() = LibraryStore.get(activity).items.isEmpty()

    /** Πάνω από την πρώτη σειρά: η καρτέλα του video club (όχι όποια καρτέλα είναι από πάνω). */
    var onUpFromTop: (() -> Unit)? = null

    /** Η αναζήτηση που ισχύει τώρα («» = όλο το video club). */
    var query: String = ""
        private set

    /** Η κατηγορία (είδος του TMDB) του φίλτρου («» = όλες). */
    var genre: String = ""
        private set

    val isSearching get() = query.isNotBlank() || genre.isNotBlank()

    /** Το κείμενο του κουμπιού της αναζήτησης: «matrix · Δράση». */
    val searchLabel get() = listOf(query, genre).filter { it.isNotBlank() }.joinToString(" · ")

    /**
     * Ψάχνει σε τίτλους ταινιών, σειρών και επεισοδίων, μόνο στην κατηγορία [category] αν δοθεί.
     * false αν δεν βρέθηκε τίποτα (μένει ό,τι ήταν).
     */
    fun search(text: String, category: String = ""): Boolean {
        val q = text.trim()
        val g = category.trim()
        if ((q.isNotEmpty() || g.isNotEmpty()) && searchRows(LibraryStore.get(activity), q, g).isEmpty()) return false
        query = q
        genre = g
        focusRow = 0
        focusColumn = 0
        render()
        rows.scrollToPosition(0)
        return true
    }

    private fun searchRows(catalog: LibraryCatalog, q: String, g: String): List<Row> {
        val found = LibrarySearch.find(catalog, q, g)
        val list = mutableListOf<Row>()
        val head = listOfNotNull(q.takeIf { it.isNotEmpty() }?.let { activity.getString(R.string.library_search_results, it) },
            g.takeIf { it.isNotEmpty() }).joinToString(" · ")
        if (found.movies.isNotEmpty())
            list += Row("$head · " + activity.getString(R.string.library_movies), found.movies.map { Poster.Movie(it) }, R.drawable.ic_cat_movies)
        if (found.series.isNotEmpty())
            list += Row("$head · " + activity.getString(R.string.library_series), found.series.map { Poster.Show(it) }, R.drawable.ic_cat_series)
        if (found.episodes.isNotEmpty())
            list += Row("$head · " + activity.getString(R.string.library_episodes_row), found.episodes.map { Poster.Episode(it) }, R.drawable.ic_cat_series)
        return list
    }

    fun render() {
        val catalog = LibraryStore.get(activity)
        val history = store.all()
        downloaded = if (Device.isTouch(activity)) Downloads.all(activity).filter { it.isDone }.map { it.id }.toSet()
            else emptySet()
        progress = history.associate { it.url to (if (it.isFinished) 1f else it.progress) }
        // Νέα λίστα: ακυρώνεται αλλαγή του φόντου που περίμενε από την προηγούμενη.
        heroTitle.removeCallbacks(heroTask)
        pendingHero = null
        if (isSearching) {
            val found = searchRows(catalog, query, genre)
            if (found.isNotEmpty()) {
                rowsAdapter.submit(found)
                if (focusRow >= found.size) {
                    focusRow = 0
                    focusColumn = 0
                }
                (found.getOrNull(focusRow) ?: found.first()).posters.getOrNull(focusColumn)?.let { showHero(it) }
                return
            }
            query = "" // π.χ. σβήστηκε από τον υπολογιστή: πίσω σε όλο το video club
            genre = ""
        }
        val list = mutableListOf<Row>()
        // Συνέχισε: ό,τι της βιβλιοθήκης έμεινε στη μέση, πιο πρόσφατα πρώτα.
        val resume = history.filter { it.resumePositionMs() > 0 }.mapNotNull { entry ->
            catalog.byUrl(entry.url)?.let { if (it.isEpisode) Poster.Episode(it) else Poster.Movie(it) }
        }
        if (resume.isNotEmpty()) list += Row(activity.getString(R.string.home_title), resume, R.drawable.ic_cat_continue)
        val recent = catalog.recentlyAdded()
        if (recent.size >= 4) list += Row(activity.getString(R.string.library_recent), recent, R.drawable.ic_cat_recent)
        if (catalog.movies.isNotEmpty()) list += Row(activity.getString(R.string.library_movies), catalog.movies.map { Poster.Movie(it) }, R.drawable.ic_cat_movies)
        if (catalog.series.isNotEmpty()) list += Row(activity.getString(R.string.library_series), catalog.series.map { Poster.Show(it) }, R.drawable.ic_cat_series)
        catalog.genres().forEach { (genre, posters) -> list += Row(genre, posters, CategoryIcons.forGenre(genre)) }
        rowsAdapter.submit(list)
        if (focusRow >= list.size) {
            focusRow = 0
            focusColumn = 0
        }
        (list.getOrNull(focusRow) ?: list.firstOrNull())?.posters?.getOrNull(focusColumn)?.let { showHero(it) }
    }

    /** Εστίαση στην αφίσα που είχε την εστίαση πριν (π.χ. μετά την αναπαραγωγή). */
    fun focus(attempt: Int = 0) {
        if (rowsAdapter.itemCount == 0) return
        val row = focusRow.coerceIn(0, rowsAdapter.itemCount - 1)
        if (attempt == 0) rows.scrollToPosition(row)
        rows.postDelayed({
            val holder = rows.findViewHolderForAdapterPosition(row) as? RowsAdapter.Holder
            val list = holder?.list
            if (list == null) {
                if (attempt < 6) focus(attempt + 1)
                return@postDelayed
            }
            val column = focusColumn.coerceIn(0, (list.adapter?.itemCount ?: 1) - 1)
            list.scrollToPosition(column)
            list.post { (list.findViewHolderForAdapterPosition(column)?.itemView ?: list.getChildAt(0))?.requestFocus() }
        }, if (attempt == 0) 0L else 60L)
    }

    fun hasFocus() = rows.hasFocus()

    private fun highlightRows() {
        for (i in 0 until rows.childCount) {
            val holder = rows.getChildViewHolder(rows.getChildAt(i)) as? RowsAdapter.Holder ?: continue
            holder.highlight(holder.bindingAdapterPosition)
        }
    }

    // ---------- στοιχεία πάνω ----------

    private fun showHero(poster: Poster) {
        pendingHero = null
        heroPoster = poster
        heroPlay?.let { button ->
            val resume = when (poster) {
                is Poster.Movie -> store.find(poster.item.url)?.resumePositionMs() ?: 0
                is Poster.Episode -> store.find(poster.item.url)?.resumePositionMs() ?: 0
                is Poster.Show -> 0
            }
            button.text = when {
                poster is Poster.Show -> activity.getString(R.string.library_open_series)
                resume > 0 -> "▶  " + activity.getString(R.string.option_resume, formatTime(resume))
                else -> "▶  " + activity.getString(R.string.option_play)
            }
        }
        val res = activity.resources
        val (title, backdrop, overview, meta) = when (poster) {
            is Poster.Movie -> listOf(poster.item.title, poster.item.backdrop, poster.item.overview,
                meta(poster.item.year, poster.item.rating, poster.item.genres, null))
            is Poster.Episode -> listOf(poster.item.series, poster.item.backdrop, poster.item.overview,
                listOf(poster.item.code, poster.item.episodeTitle).filter { it.isNotBlank() }.joinToString(" · "))
            is Poster.Show -> {
                val seasons = poster.series.seasons.size
                val count = if (seasons == 1) activity.getString(R.string.library_one_season)
                    else activity.getString(R.string.library_seasons, seasons)
                listOf(poster.series.title, poster.series.backdrop, poster.series.overview,
                    meta(poster.series.year, poster.series.rating, poster.series.genres, count))
            }
        }
        heroTitle.text = title
        heroMeta.text = meta
        heroOverview.text = overview
        if (heroBackdrop.tag != backdrop) {
            heroBackdrop.animate().cancel()
            heroBackdrop.alpha = 0f
            val w = (620 * res.displayMetrics.density).toInt()
            ImageLoader.load(heroBackdrop, backdrop, w, w * 9 / 16) { ok ->
                if (ok) heroBackdrop.animate().alpha(1f).setDuration(250).start()
            }
        }
    }

    private fun meta(year: Int, rating: Double, genres: List<String>, extra: String?): String {
        val parts = mutableListOf<String>()
        if (year > 0) parts += year.toString()
        if (rating > 0) parts += "★ " + String.format(Locale.getDefault(), "%.1f", rating)
        extra?.let { parts += it }
        parts += genres.take(3)
        return parts.joinToString("  ·  ")
    }

    // ---------- ενέργειες ----------

    private fun open(poster: Poster) {
        // Κινητό/tablet: πρώτα η οθόνη της ταινίας (Play, Κατέβασμα)· στην TV παίζει αμέσως.
        val touch = Device.isTouch(activity)
        when (poster) {
            is Poster.Movie -> activity.startActivity(
                if (touch) DetailsActivity.intent(activity, poster.item) else libraryPlayIntent(activity, poster.item))
            is Poster.Episode -> activity.startActivity(
                if (touch) DetailsActivity.intent(activity, poster.item) else libraryPlayIntent(activity, poster.item))
            is Poster.Show -> activity.startActivity(
                Intent(activity, SeriesActivity::class.java).putExtra(SeriesActivity.EXTRA_SERIES, poster.series.id)
            )
        }
    }

    private fun options(poster: Poster) {
        val item = when (poster) {
            is Poster.Movie -> poster.item
            is Poster.Episode -> poster.item
            is Poster.Show -> return open(poster)
        }
        val resume = store.find(item.url)?.resumePositionMs() ?: 0
        val choices = mutableListOf<Pair<String, () -> Unit>>()
        if (resume > 0) {
            choices += activity.getString(R.string.option_resume, formatTime(resume)) to
                { activity.startActivity(libraryPlayIntent(activity, item)) }
            choices += activity.getString(R.string.option_start_over) to
                { activity.startActivity(libraryPlayIntent(activity, item, startOver = true)) }
        } else {
            choices += activity.getString(R.string.option_play) to { activity.startActivity(libraryPlayIntent(activity, item)) }
        }
        if (Device.isTouch(activity)) {
            choices += DownloadUi.buttonLabel(activity, Downloads.get(activity, item.id)) to
                { DownloadUi.action(activity, item) { } }
        }
        AlertDialog.Builder(activity, R.style.Theme_TVmedia_Dialog)
            .setTitle(item.playTitle)
            .setItems(choices.map { it.first }.toTypedArray()) { _, which -> choices[which].second() }
            .show()
    }

    // ---------- σειρές ----------

    private inner class RowsAdapter : RecyclerView.Adapter<RowsAdapter.Holder>() {
        private var items: List<Row> = emptyList()

        fun submit(list: List<Row>) {
            items = list
            @Suppress("NotifyDataSetChanged")
            notifyDataSetChanged()
        }

        override fun getItemCount() = items.size

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int) =
            Holder(LayoutInflater.from(parent.context).inflate(R.layout.item_library_row, parent, false))

        override fun onBindViewHolder(holder: Holder, position: Int) = holder.bind(items[position], position)

        inner class Holder(view: View) : RecyclerView.ViewHolder(view) {
            private val title: TextView = view.findViewById(R.id.row_title)
            private val icon: ImageView = view.findViewById(R.id.row_icon)
            private val count: TextView = view.findViewById(R.id.row_count)
            val list: RecyclerView = view.findViewById(R.id.row_list)
            private val posters = PostersAdapter()

            init {
                list.layoutManager = LinearLayoutManager(view.context, LinearLayoutManager.HORIZONTAL, false)
                list.setRecycledViewPool(pool)
                list.adapter = posters
                list.itemAnimator = null
            }

            fun bind(row: Row, position: Int) {
                title.text = row.title
                count.text = row.posters.size.toString()
                icon.setImageResource(row.icon)
                posters.submit(row.posters, position)
                highlight(position)
            }

            /**
             * TV: η σειρά με την εστίαση φωτίζεται (λευκός τίτλος, γαλάζιο εικονίδιο), οι άλλες
             * σβήνουν λίγο, για να ξέρεις πού είσαι με το τηλεχειριστήριο. Κινητό: όλες ίδιες.
             */
            fun highlight(position: Int) {
                val state = if (Device.isTouch(activity) || !rows.hasFocus()) 0
                    else if (position == focusRow) 1 else -1
                val res = activity.resources
                @Suppress("DEPRECATION")
                val iconColor = res.getColor(if (state == -1) R.color.text_muted else R.color.accent_light)
                @Suppress("DEPRECATION")
                title.setTextColor(when (state) {
                    1 -> 0xFFFFFFFF.toInt()
                    -1 -> res.getColor(R.color.text_muted)
                    else -> res.getColor(R.color.text)
                })
                icon.setColorFilter(iconColor, android.graphics.PorterDuff.Mode.SRC_IN)
                icon.alpha = if (state == -1) 0.6f else 1f
                count.alpha = if (state == -1) 0.6f else 1f
            }
        }
    }

    private inner class PostersAdapter : RecyclerView.Adapter<PostersAdapter.Holder>() {
        private var items: List<Poster> = emptyList()
        private var rowIndex = 0

        fun submit(list: List<Poster>, row: Int) {
            items = list
            rowIndex = row
            @Suppress("NotifyDataSetChanged")
            notifyDataSetChanged()
        }

        override fun getItemCount() = items.size

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int) =
            Holder(LayoutInflater.from(parent.context).inflate(R.layout.item_poster, parent, false))

        override fun onBindViewHolder(holder: Holder, position: Int) = holder.bind(items[position])

        inner class Holder(view: View) : RecyclerView.ViewHolder(view) {
            private val image: ImageView = view.findViewById(R.id.poster_image)
            private val title: TextView = view.findViewById(R.id.poster_title)
            private val bar: View = view.findViewById(R.id.poster_progress)
            private val ring: View = view.findViewById(R.id.poster_ring)
            private val offline: View = view.findViewById(R.id.poster_offline)

            // Οι κάρτες ανακυκλώνονται ανάμεσα στις σειρές (κοινό pool): διαβάζουν πάντα
            // τη σειρά όπου βρίσκονται τώρα, όχι εκείνη που τις έφτιαξε.
            private val owner get() = bindingAdapter as? PostersAdapter
            private fun current() = owner?.items?.getOrNull(bindingAdapterPosition)

            init {
                view.outlineProvider = object : ViewOutlineProvider() {
                    override fun getOutline(v: View, outline: Outline) =
                        outline.setRoundRect(0, 0, v.width, v.height, 8 * v.resources.displayMetrics.density)
                }
                view.clipToOutline = true
                view.setOnFocusChangeListener { v, hasFocus ->
                    ring.visibility = if (hasFocus) View.VISIBLE else View.INVISIBLE
                    val scale = if (hasFocus) 1.08f else 1f
                    v.animate().scaleX(scale).scaleY(scale).setDuration(120).start()
                    v.elevation = if (hasFocus) 8f else 0f
                    if (hasFocus) {
                        val row = owner?.rowIndex ?: return@setOnFocusChangeListener
                        focusRow = row
                        focusColumn = bindingAdapterPosition
                        highlightRows()
                        // Η σειρά με την εστίαση ανεβαίνει ολόκληρη στην κορυφή της λίστας.
                        rows.findViewHolderForAdapterPosition(row)?.itemView?.let { rowView ->
                            if (rowView.top != 0) rows.smoothScrollBy(0, rowView.top)
                        }
                        // Λίγο μετά, για να μην αλλάζει το φόντο σε κάθε αφίσα που περνάς γρήγορα.
                        pendingHero = current()
                        heroTitle.removeCallbacks(heroTask)
                        heroTitle.postDelayed(heroTask, 180)
                    }
                }
                view.setOnClickListener { current()?.let { open(it) } }
                view.setOnLongClickListener {
                    current()?.let { options(it) }
                    true
                }
                view.setOnKeyListener { _, keyCode, event ->
                    if (event.action != KeyEvent.ACTION_DOWN) return@setOnKeyListener false
                    when (keyCode) {
                        KeyEvent.KEYCODE_MENU -> {
                            current()?.let { options(it) }
                            true
                        }
                        // Δεξιά από την τελευταία αφίσα: μένει εκεί (πριν πήγαινε σε άλλη καρτέλα).
                        KeyEvent.KEYCODE_DPAD_RIGHT -> bindingAdapterPosition == (owner?.itemCount ?: 0) - 1
                        KeyEvent.KEYCODE_DPAD_UP -> if (owner?.rowIndex == 0 && onUpFromTop != null) {
                            onUpFromTop?.invoke()
                            true
                        } else {
                            false
                        }
                        else -> false
                    }
                }
            }

            fun bind(poster: Poster) {
                val (name, url, playUrl) = when (poster) {
                    is Poster.Movie -> Triple(poster.item.title, poster.item.poster, poster.item.url)
                    is Poster.Episode -> Triple("${poster.item.series}\n${poster.item.code}",
                        poster.item.poster, poster.item.url)
                    is Poster.Show -> Triple(poster.series.title, poster.series.poster, null)
                }
                title.text = name
                val density = itemView.resources.displayMetrics.density
                ImageLoader.load(image, url, (112 * density).toInt(), (168 * density).toInt()) { ok ->
                    title.visibility = if (ok) View.INVISIBLE else View.VISIBLE
                }
                val done = playUrl?.let { progress[it] } ?: 0f
                bar.layoutParams = bar.layoutParams.apply { width = ((112 * density) * done).toInt() }
                bar.visibility = if (done > 0f) View.VISIBLE else View.GONE
                val id = when (poster) {
                    is Poster.Movie -> poster.item.id
                    is Poster.Episode -> poster.item.id
                    is Poster.Show -> null
                }
                val anyEpisode = poster is Poster.Show && poster.series.episodes.any { it.id in downloaded }
                offline.visibility = if (id in downloaded || anyEpisode) View.VISIBLE else View.GONE
            }
        }
    }

    companion object {
        private var focusRow = 0
        private var focusColumn = 0
    }
}
