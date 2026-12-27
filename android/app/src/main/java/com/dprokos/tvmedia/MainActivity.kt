package com.dprokos.tvmedia

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.ClipDrawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.LayerDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.text.format.DateUtils
import android.view.Gravity
import android.view.KeyEvent
import android.view.LayoutInflater
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.recyclerview.widget.GridLayoutManager
import androidx.recyclerview.widget.RecyclerView
import java.net.Inet4Address
import java.net.NetworkInterface

/**
 * Αρχική οθόνη, με δύο καρτέλες: το ιστορικό (για να συνεχίζεις βίντεο από εκεί που
 * σταμάτησες) και τα κανάλια που οργανώνεις στο TVmedia του υπολογιστή.
 */
class MainActivity : Activity() {
    private lateinit var store: HistoryStore
    private lateinit var list: LinearLayout
    private lateinit var scroll: ScrollView
    private lateinit var content: View
    private lateinit var empty: View
    private var focusedUrl: String? = null

    private lateinit var tabHistory: TextView
    private lateinit var tabChannels: TextView
    private lateinit var tabLibrary: TextView
    private lateinit var librarySection: View
    private lateinit var libraryEmpty: View
    private lateinit var libraryTab: LibraryTab
    private lateinit var channelsSection: View
    private lateinit var channelsEmpty: View
    private lateinit var categoriesView: LinearLayout
    private lateinit var grid: RecyclerView
    private val adapter = ChannelAdapter()
    private var catalog = ChannelCatalog.EMPTY
    private var category: String = ChannelCatalog.ALL
    private var historyCount = 0
    private var tab = TAB_HISTORY
    private val prefs by lazy { getSharedPreferences("home", MODE_PRIVATE) }
    private var pendingCategory: String? = null
    /** Η καρτέλα αλλάζει με την εστίαση μόνο αφού πατήσεις κουμπί: όταν ανοίγει η οθόνη,
     *  το Android δίνει μόνο του την εστίαση στην πρώτη καρτέλα. */
    private var keyPressed = false
    private val selectCategoryTask = Runnable { pendingCategory?.let { showCategory(it) } }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        store = HistoryStore(this)
        list = findViewById(R.id.list)
        scroll = findViewById(R.id.scroll)
        content = findViewById(R.id.content)
        empty = findViewById(R.id.empty)
        findViewById<TextView>(R.id.tv_address).text =
            localIpAddress()?.let { getString(R.string.tv_address, it) } ?: ""

        tabHistory = findViewById(R.id.tab_history)
        tabChannels = findViewById(R.id.tab_channels)
        tabLibrary = findViewById(R.id.tab_library)
        librarySection = findViewById(R.id.library_section)
        libraryEmpty = findViewById(R.id.library_empty)
        libraryTab = LibraryTab(this, librarySection)
        channelsSection = findViewById(R.id.channels_section)
        channelsEmpty = findViewById(R.id.channels_empty)
        categoriesView = findViewById(R.id.categories)
        grid = findViewById(R.id.channel_grid)
        grid.layoutManager = GridLayoutManager(this, COLUMNS)
        grid.adapter = adapter
        grid.itemAnimator = null
        for ((view, which) in listOf(tabHistory to TAB_HISTORY, tabLibrary to TAB_LIBRARY, tabChannels to TAB_CHANNELS)) {
            view.setOnFocusChangeListener { _, hasFocus -> if (hasFocus && keyPressed) showTab(which) }
            view.setOnClickListener { showTab(which) }
        }
        category = prefs.getString("category", null) ?: ChannelCatalog.ALL
        tab = prefs.getString("tab", null) ?: TAB_HISTORY
        ReceiverService.start(this)
    }

    override fun onPause() {
        ChannelStore.onChanged = null
        LibraryStore.onChanged = null
        super.onPause()
    }

    // ---------- Καρτέλες ----------

    private fun showTab(which: String) {
        tab = which
        prefs.edit().putString("tab", which).apply()
        tabHistory.isSelected = which == TAB_HISTORY
        tabChannels.isSelected = which == TAB_CHANNELS
        tabLibrary.isSelected = which == TAB_LIBRARY
        applyVisibility()
    }

    private fun applyVisibility() {
        val history = tab == TAB_HISTORY
        val hasChannels = catalog.channels.isNotEmpty()
        content.visibility = if (history && historyCount > 0) View.VISIBLE else View.GONE
        empty.visibility = if (history && historyCount == 0) View.VISIBLE else View.GONE
        val channels = tab == TAB_CHANNELS
        val library = tab == TAB_LIBRARY
        channelsSection.visibility = if (channels && hasChannels) View.VISIBLE else View.GONE
        channelsEmpty.visibility = if (channels && !hasChannels) View.VISIBLE else View.GONE
        librarySection.visibility = if (library && !libraryTab.isEmpty) View.VISIBLE else View.GONE
        libraryEmpty.visibility = if (library && libraryTab.isEmpty) View.VISIBLE else View.GONE
    }

    // ---------- Κανάλια ----------

    private fun renderChannels() {
        catalog = ChannelStore.get(this)
        val categories = catalog.visibleCategories()
        if (category !in categories) category = ChannelCatalog.ALL
        categoriesView.removeAllViews()
        val inflater = LayoutInflater.from(this)
        for (name in categories) {
            val item = inflater.inflate(R.layout.item_category, categoriesView, false) as TextView
            item.tag = name
            item.text = when (name) {
                ChannelCatalog.FAVORITES -> getString(R.string.channels_favorites)
                ChannelCatalog.ALL -> getString(R.string.channels_all)
                else -> name
            }
            item.isSelected = name == category
            item.setOnFocusChangeListener { _, hasFocus ->
                if (!hasFocus) return@setOnFocusChangeListener
                // Λίγο μετά, για να μην ξαναφτιάχνεται η λίστα σε κάθε κατηγορία που περνάς.
                pendingCategory = name
                categoriesView.removeCallbacks(selectCategoryTask)
                categoriesView.postDelayed(selectCategoryTask, 150)
            }
            item.setOnKeyListener { _, keyCode, event ->
                if (keyCode == KeyEvent.KEYCODE_DPAD_RIGHT && event.action == KeyEvent.ACTION_DOWN) {
                    if (pendingCategory == name) {
                        categoriesView.removeCallbacks(selectCategoryTask)
                        showCategory(name)
                    }
                    focusGrid(adapter.positionOf(ChannelStore.lastChannel))
                    true
                } else {
                    false
                }
            }
            categoriesView.addView(item)
        }
        adapter.submit(catalog.inCategory(category))
    }

    private fun showCategory(name: String) {
        pendingCategory = null
        if (name == category && adapter.itemCount > 0) return
        category = name
        prefs.edit().putString("category", name).apply()
        for (i in 0 until categoriesView.childCount) {
            val child = categoriesView.getChildAt(i)
            child.isSelected = child.tag == name
        }
        adapter.submit(catalog.inCategory(name))
        grid.scrollToPosition(0)
    }

    private fun focusGrid(position: Int, attempt: Int = 0) {
        if (adapter.itemCount == 0) return
        val target = position.coerceIn(0, adapter.itemCount - 1)
        if (attempt == 0) grid.scrollToPosition(target)
        // Οι κάρτες υπάρχουν μόνο αφού στηθεί η λίστα: ξαναδοκιμάζει λίγο αργότερα.
        grid.postDelayed({
            val view = grid.findViewHolderForAdapterPosition(target)?.itemView
            if (view != null) view.requestFocus()
            else if (attempt < 6) focusGrid(target, attempt + 1)
            else grid.getChildAt(0)?.requestFocus()
        }, if (attempt == 0) 0L else 60L)
    }

    private fun focusSelectedCategory() {
        for (i in 0 until categoriesView.childCount) {
            val child = categoriesView.getChildAt(i)
            if (child.tag == category) {
                child.requestFocus()
                return
            }
        }
    }

    private fun openChannel(channel: Channel) {
        startActivity(PlayerActivity.channelIntent(this, channel, category))
    }

    private inner class ChannelAdapter : RecyclerView.Adapter<ChannelAdapter.Holder>() {
        private var items: List<Channel> = emptyList()

        fun submit(list: List<Channel>) {
            items = list
            @Suppress("NotifyDataSetChanged")
            notifyDataSetChanged()
        }

        fun positionOf(n: Int) = items.indexOfFirst { it.n == n }.coerceAtLeast(0)

        override fun getItemCount() = items.size

        override fun onCreateViewHolder(parent: android.view.ViewGroup, viewType: Int) =
            Holder(LayoutInflater.from(parent.context).inflate(R.layout.item_channel, parent, false))

        override fun onBindViewHolder(holder: Holder, position: Int) = holder.bind(items[position])

        inner class Holder(view: View) : RecyclerView.ViewHolder(view) {
            private val logo = view.findViewById<ImageView>(R.id.logo)
            private val initials = view.findViewById<TextView>(R.id.initials)
            private val number = view.findViewById<TextView>(R.id.number)
            private val name = view.findViewById<TextView>(R.id.name)

            init {
                view.setOnFocusChangeListener { v, hasFocus ->
                    val scale = if (hasFocus) 1.06f else 1f
                    v.animate().scaleX(scale).scaleY(scale).setDuration(120).start()
                    if (hasFocus) items.getOrNull(bindingAdapterPosition)?.let { ChannelStore.lastChannel = it.n }
                }
                view.setOnClickListener { items.getOrNull(bindingAdapterPosition)?.let { openChannel(it) } }
                view.setOnKeyListener { _, keyCode, event ->
                    // Αριστερά από την πρώτη στήλη: πίσω στην κατηγορία (όχι σε όποια είναι δίπλα).
                    if (keyCode == KeyEvent.KEYCODE_DPAD_LEFT && event.action == KeyEvent.ACTION_DOWN &&
                        bindingAdapterPosition % COLUMNS == 0
                    ) {
                        focusSelectedCategory()
                        true
                    } else {
                        false
                    }
                }
            }

            fun bind(channel: Channel) {
                number.text = channel.n.toString()
                name.text = if (channel.fav) "★ ${channel.name}" else channel.name
                initials.text = channel.name.split(' ', '-', '_').filter { it.isNotBlank() }.take(2)
                    .joinToString("") { it.take(1).uppercase() }
                initials.visibility = View.VISIBLE
                ImageLoader.load(logo, channel.logo, 240, 144) { ok ->
                    initials.visibility = if (ok) View.GONE else View.VISIBLE
                }
            }
        }
    }

    /**
     * Από το Android 10 μια εφαρμογή στο παρασκήνιο ανοίγει οθόνη μόνο αν έχει την άδεια
     * «Εμφάνιση πάνω από άλλες εφαρμογές». Χωρίς αυτήν τα βίντεο από τον υπολογιστή
     * παίζουν μόνο όσο το TVmedia είναι ανοιχτό. Ρωτάμε μία φορά σε κάθε εκκίνηση της
     * εφαρμογής, μέχρι να δοθεί.
     */
    private fun askOverlayPermission() {
        if (Build.VERSION.SDK_INT < 29 || overlayAsked || Settings.canDrawOverlays(this)) return
        overlayAsked = true
        val intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName"))
        if (intent.resolveActivity(packageManager) == null) return
        AlertDialog.Builder(this, R.style.Theme_TVmedia_Dialog)
            .setTitle(R.string.overlay_title)
            .setMessage(R.string.overlay_body)
            .setPositiveButton(R.string.overlay_open) { _, _ ->
                runCatching { startActivity(intent) }
            }
            .setNegativeButton(R.string.overlay_later, null)
            .show()
    }

    override fun onResume() {
        super.onResume()
        keyPressed = false
        renderChannels()
        libraryTab.render()
        render()
        // Άδειο ιστορικό: ανοίγει το video club ή τα κανάλια, αν υπάρχουν.
        if (!prefs.contains("tab") || (tab == TAB_HISTORY && historyCount == 0)) {
            tab = when {
                historyCount > 0 -> TAB_HISTORY
                !libraryTab.isEmpty -> TAB_LIBRARY
                catalog.channels.isNotEmpty() -> TAB_CHANNELS
                else -> TAB_HISTORY
            }
        }
        showTab(tab)
        if (tab == TAB_LIBRARY) {
            if (!libraryTab.isEmpty) libraryTab.focus() else tabLibrary.requestFocus()
        } else if (tab == TAB_CHANNELS) {
            if (catalog.channels.isNotEmpty()) focusGrid(adapter.positionOf(ChannelStore.lastChannel))
            else tabChannels.requestFocus()
        } else if (historyCount == 0) {
            tabHistory.requestFocus()
        }
        LibraryStore.onChanged = {
            val focused = libraryTab.hasFocus()
            libraryTab.render()
            showTab(tab)
            if (focused) libraryTab.focus()
        }
        ChannelStore.onChanged = {
            // Νέα λίστα από τον υπολογιστή: ανανέωση, χωρίς να χάνεται η θέση σου.
            val focusInGrid = grid.hasFocus()
            renderChannels()
            showTab(tab)
            if (focusInGrid) focusGrid(adapter.positionOf(ChannelStore.lastChannel))
        }
        askOverlayPermission()
    }

    private fun render() {
        val items = store.all()
        historyCount = items.size

        list.removeAllViews()
        val inflater = LayoutInflater.from(this)
        items.forEach { list.addView(createRow(inflater, it)) }

        // Η εστίαση μένει στο βίντεο που ήταν επιλεγμένο (π.χ. μετά την αναπαραγωγή).
        applyVisibility()
        if (tab == TAB_HISTORY) {
            val index = items.indexOfFirst { it.url == focusedUrl }.coerceAtLeast(0)
            list.getChildAt(index)?.requestFocus()
        }
    }

    private fun createRow(inflater: LayoutInflater, entry: HistoryEntry): View {
        val row = inflater.inflate(R.layout.item_history, list, false)
        row.tag = entry
        row.findViewById<TextView>(R.id.title).text = entry.title
        row.findViewById<TextView>(R.id.host).text = entry.host
        val now = System.currentTimeMillis()
        row.findViewById<TextView>(R.id.`when`).text =
            if (now - entry.updatedAt < DateUtils.MINUTE_IN_MILLIS) {
                getString(R.string.just_now)
            } else {
                DateUtils.getRelativeTimeSpanString(entry.updatedAt, now, DateUtils.MINUTE_IN_MILLIS)
            }
        row.findViewById<TextView>(R.id.position).text = when {
            entry.isLive -> getString(R.string.live)
            entry.isFinished -> getString(R.string.watched)
            else -> "${formatTime(entry.positionMs)} / ${formatTime(entry.durationMs)}"
        }

        val background = RowBackground(this, if (entry.isFinished) 1f else entry.progress)
        row.background = background.drawable
        row.setOnFocusChangeListener { view, hasFocus ->
            background.setFocused(hasFocus)
            if (hasFocus) focusedUrl = entry.url
            val scale = if (hasFocus) 1.025f else 1f
            view.animate().scaleX(scale).scaleY(scale).setDuration(150).start()
        }
        row.setOnClickListener { play(entry, startOver = false) }
        row.setOnLongClickListener {
            showOptions(entry)
            true
        }
        return row
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        keyPressed = true
        return super.dispatchKeyEvent(event)
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_MENU) {
            (currentFocus?.tag as? HistoryEntry)?.let {
                showOptions(it)
                return true
            }
        }
        return super.onKeyDown(keyCode, event)
    }

    private fun play(entry: HistoryEntry, startOver: Boolean) {
        focusedUrl = entry.url
        startActivity(
            Intent(this, PlayerActivity::class.java)
                .setData(Uri.parse(entry.url))
                .putExtra(PlayerActivity.EXTRA_TITLE, entry.title)
                .putExtra(PlayerActivity.EXTRA_START_OVER, startOver)
        )
    }

    private fun showOptions(entry: HistoryEntry) {
        val resume = entry.resumePositionMs()
        val options = mutableListOf<Pair<String, () -> Unit>>()
        if (resume > 0) {
            options += getString(R.string.option_resume, formatTime(resume)) to { play(entry, startOver = false) }
            options += getString(R.string.option_start_over) to { play(entry, startOver = true) }
        } else {
            options += getString(R.string.option_play) to { play(entry, startOver = true) }
        }
        options += getString(R.string.option_remove) to {
            store.remove(entry.url)
            render()
        }
        options += getString(R.string.option_clear) to { confirmClear() }

        AlertDialog.Builder(this, R.style.Theme_TVmedia_Dialog)
            .setTitle(entry.title)
            .setItems(options.map { it.first }.toTypedArray()) { _, which -> options[which].second() }
            .show()
    }

    private fun confirmClear() {
        AlertDialog.Builder(this, R.style.Theme_TVmedia_Dialog)
            .setTitle(R.string.clear_confirm)
            .setPositiveButton(R.string.clear) { _, _ ->
                store.clear()
                render()
            }
            .setNegativeButton(R.string.cancel, null)
            .show()
    }

    /** Η IP της TV στο τοπικό δίκτυο, για όποιον στήνει το TVmedia στον υπολογιστή. */
    private fun localIpAddress(): String? = try {
        NetworkInterface.getNetworkInterfaces().toList()
            .filter { it.isUp && !it.isLoopback }
            .flatMap { it.inetAddresses.toList() }
            .firstOrNull { it is Inet4Address && it.isSiteLocalAddress }
            ?.hostAddress
    } catch (e: Exception) {
        null
    }

    private companion object {
        var overlayAsked = false
        const val TAB_HISTORY = "history"
        const val TAB_CHANNELS = "channels"
        const val TAB_LIBRARY = "library"
        const val COLUMNS = 4
    }
}

/**
 * Φόντο γραμμής ιστορικού: η κάρτα γεμίζει μπλε από αριστερά όσο έχεις δει το
 * βίντεο. Η επιλεγμένη γραμμή φωτίζεται και παίρνει μπλε περίγραμμα.
 */
private class RowBackground(activity: Activity, progress: Float) {
    private val density = activity.resources.displayMetrics.density
    private val radius = 12 * density
    // getColor(Context) θέλει Android 6+· το παλιό API δουλεύει και στο 5.
    @Suppress("DEPRECATION")
    private val surface = activity.resources.getColor(R.color.surface)
    @Suppress("DEPRECATION")
    private val surfaceFocus = activity.resources.getColor(R.color.surface_focus)
    @Suppress("DEPRECATION")
    private val accent = activity.resources.getColor(R.color.accent)

    private val base = GradientDrawable().apply {
        cornerRadius = radius
        setColor(surface)
    }
    private val fill = GradientDrawable().apply {
        cornerRadius = radius
        setColor(withAlpha(accent, 0.22f))
    }
    private val outline = GradientDrawable().apply {
        cornerRadius = radius
        setColor(Color.TRANSPARENT)
    }

    val drawable = LayerDrawable(
        arrayOf(
            base,
            ClipDrawable(fill, Gravity.START, ClipDrawable.HORIZONTAL).apply { level = (progress * 10_000).toInt() },
            outline,
        )
    )

    fun setFocused(focused: Boolean) {
        base.setColor(if (focused) surfaceFocus else surface)
        fill.setColor(withAlpha(accent, if (focused) 0.45f else 0.22f))
        outline.setStroke(if (focused) (3 * density).toInt() else 0, if (focused) accent else Color.TRANSPARENT)
    }

    private fun withAlpha(color: Int, alpha: Float) =
        Color.argb((alpha * 255).toInt(), Color.red(color), Color.green(color), Color.blue(color))
}
