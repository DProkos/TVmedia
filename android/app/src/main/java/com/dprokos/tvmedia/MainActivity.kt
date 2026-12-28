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
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import android.text.format.Formatter
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.offline.Download
import androidx.media3.exoplayer.offline.DownloadManager
import androidx.recyclerview.widget.GridLayoutManager
import androidx.recyclerview.widget.RecyclerView
import java.net.Inet4Address
import java.net.NetworkInterface

/**
 * Αρχική οθόνη, με δύο καρτέλες: το ιστορικό (για να συνεχίζεις βίντεο από εκεί που
 * σταμάτησες) και τα κανάλια που οργανώνεις στο TVmedia του υπολογιστή.
 */
@androidx.annotation.OptIn(UnstableApi::class)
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
    private lateinit var tabDownloads: TextView
    private lateinit var downloadsSection: View
    private lateinit var downloadsEmpty: View
    private lateinit var downloadsList: LinearLayout
    private var downloadsCount = 0
    private val downloadsTick = object : Runnable {
        override fun run() {
            if (tab != TAB_DOWNLOADS) return
            renderDownloads()
            if (Downloads.all(this@MainActivity).any { it.isActive }) grid.postDelayed(this, 1_000)
        }
    }
    private val downloadsListener = object : DownloadManager.Listener {
        override fun onDownloadChanged(manager: DownloadManager, download: Download, finalException: Exception?) {
            grid.removeCallbacks(downloadsTick)
            grid.post(downloadsTick)
        }

        override fun onDownloadRemoved(manager: DownloadManager, download: Download) {
            grid.removeCallbacks(downloadsTick)
            grid.post(downloadsTick)
        }
    }
    private lateinit var librarySection: View
    private lateinit var libraryEmpty: View
    private lateinit var libraryTab: LibraryTab
    private lateinit var searchButton: TextView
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
        Device.lockListOrientation(this)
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
        tabDownloads = findViewById(R.id.tab_downloads)
        downloadsSection = findViewById(R.id.downloads_section)
        downloadsEmpty = findViewById(R.id.downloads_empty)
        downloadsList = findViewById(R.id.downloads_list)
        librarySection = findViewById(R.id.library_section)
        libraryEmpty = findViewById(R.id.library_empty)
        libraryTab = LibraryTab(this, librarySection)
        searchButton = findViewById(R.id.search_button)
        searchButton.setOnClickListener { showSearch() }
        if (!Device.isTouch(this)) {
            // TV: αφίσες ↑ καρτέλα «Video club» ↑ Αναζήτηση (και ↓ πίσω), χωρίς άλλαγμα καρτέλας στη διαδρομή.
            libraryTab.onUpFromTop = { tabLibrary.requestFocus() }
            tabLibrary.nextFocusUpId = R.id.search_button
            searchButton.nextFocusDownId = R.id.tab_library
            searchButton.nextFocusLeftId = R.id.search_button
            searchButton.nextFocusRightId = R.id.search_button
        }
        channelsSection = findViewById(R.id.channels_section)
        channelsEmpty = findViewById(R.id.channels_empty)
        categoriesView = findViewById(R.id.categories)
        grid = findViewById(R.id.channel_grid)
        grid.layoutManager = GridLayoutManager(this, columns())
        grid.adapter = adapter
        grid.itemAnimator = null
        val touch = Device.isTouch(this)
        if (touch) {
            // Κινητό/tablet: καρτέλα λήψεων, οδηγίες για αφή (όχι για τηλεχειριστήριο).
            tabDownloads.visibility = View.VISIBLE
            // Εικονίδια της κάτω μπάρας στο χρώμα του κειμένου (μπλε η τρέχουσα).
            if (Build.VERSION.SDK_INT >= 23) {
                for (t in listOf(tabHistory, tabLibrary, tabChannels, tabDownloads)) {
                    t.compoundDrawableTintList = resources.getColorStateList(R.color.bottom_tab, theme)
                }
            }
            findViewById<TextView>(R.id.tv_address).visibility = View.GONE
            // Tablet οριζόντια: το κείμενο πάνω από τις αφίσες παίρνει όσο ύψος χρειάζεται
            // (με σταθερό ύψος, μεγάλα γράμματα έπεφταν πάνω στην πρώτη σειρά).
            findViewById<View>(R.id.hero_text)?.let { box ->
                box.layoutParams = box.layoutParams.apply { height = ViewGroup.LayoutParams.WRAP_CONTENT }
                box.setPadding(0, 0, 0, (12 * resources.displayMetrics.density).toInt())
                findViewById<TextView>(R.id.hero_overview)?.setLines(2) // σταθερό ύψος: δεν «χοροπηδούν» οι σειρές
            }
            findViewById<View>(R.id.settings_button).apply {
                visibility = View.VISIBLE
                setOnClickListener { showPcDialog() }
            }
            findViewById<TextView>(R.id.keys_hint_view).setText(R.string.touch_hint)
            findViewById<TextView>(R.id.channels_hint_view).setText(R.string.channels_touch_hint)
            findViewById<TextView>(R.id.library_empty_body).setText(R.string.library_touch_empty_body)
        }
        val tabs = listOf(tabHistory to TAB_HISTORY, tabLibrary to TAB_LIBRARY, tabChannels to TAB_CHANNELS) +
            (if (touch) listOf(tabDownloads to TAB_DOWNLOADS) else emptyList())
        for ((view, which) in tabs) {
            view.setOnFocusChangeListener { _, hasFocus -> if (hasFocus && keyPressed) showTab(which) }
            view.setOnClickListener { showTab(which) }
        }
        category = prefs.getString("category", null) ?: ChannelCatalog.ALL
        tab = prefs.getString("tab", null) ?: TAB_HISTORY
        if (tab == TAB_DOWNLOADS && !touch) tab = TAB_HISTORY
        intent.getStringExtra(EXTRA_TAB)?.let { if (touch) tab = it }
        ReceiverService.start(this)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        // Από την ειδοποίηση λήψης: ανοίγει τις λήψεις.
        intent.getStringExtra(EXTRA_TAB)?.let { if (Device.isTouch(this)) showTab(it) }
    }

    /** Στήλες καναλιών: 4 στην TV, όσες χωρούν (κάρτες ~160dp) σε κινητό/tablet. */
    private fun columns(): Int {
        if (Device.isTv(this)) return COLUMNS
        val metrics = resources.displayMetrics
        val widthDp = metrics.widthPixels / metrics.density
        val portrait = metrics.heightPixels > metrics.widthPixels
        val available = widthDp - (if (portrait) 24 else 96 + 230)
        return (available / 165).toInt().coerceIn(2, 8)
    }

    override fun onPause() {
        ChannelStore.onChanged = null
        LibraryStore.onChanged = null
        if (Device.isTouch(this)) Downloads.removeListener(this, downloadsListener)
        grid.removeCallbacks(downloadsTick)
        super.onPause()
    }

    // ---------- Καρτέλες ----------

    private fun showTab(which: String) {
        tab = which
        prefs.edit().putString("tab", which).apply()
        tabHistory.isSelected = which == TAB_HISTORY
        tabChannels.isSelected = which == TAB_CHANNELS
        tabLibrary.isSelected = which == TAB_LIBRARY
        tabDownloads.isSelected = which == TAB_DOWNLOADS
        if (which == TAB_DOWNLOADS) {
            grid.removeCallbacks(downloadsTick)
            grid.post(downloadsTick)
        }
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
        searchButton.visibility = librarySection.visibility
        updateSearchButton()
        libraryEmpty.visibility = if (library && libraryTab.isEmpty) View.VISIBLE else View.GONE
        val downloads = tab == TAB_DOWNLOADS
        downloadsSection.visibility = if (downloads && downloadsCount > 0) View.VISIBLE else View.GONE
        downloadsEmpty.visibility = if (downloads && downloadsCount == 0) View.VISIBLE else View.GONE
    }

    // ---------- Αναζήτηση στο video club ----------

    private fun updateSearchButton() {
        val searching = libraryTab.isSearching
        searchButton.isSelected = searching
        // TV: το κουμπί δείχνει τι ψάχνεις· στο κινητό είναι μόνο εικονίδιο.
        if (!Device.isTouch(this) || resources.configuration.orientation != android.content.res.Configuration.ORIENTATION_PORTRAIT) {
            searchButton.text = if (searching) libraryTab.searchLabel else getString(R.string.library_search)
        } else if (Build.VERSION.SDK_INT >= 23) {
            // Κινητό όρθιο: μπλε εικονίδιο όσο ισχύει μια αναζήτηση.
            searchButton.compoundDrawableTintList = android.content.res.ColorStateList.valueOf(
                getColor(if (searching) R.color.accent else R.color.text_muted))
        }
    }

    private fun showSearch() {
        if (libraryTab.isEmpty) return
        if (tab != TAB_LIBRARY) showTab(TAB_LIBRARY)
        val density = resources.displayMetrics.density
        val field = android.widget.EditText(this).apply {
            setSingleLine()
            hint = getString(R.string.library_search_hint)
            setText(libraryTab.query)
            setSelection(text.length)
            imeOptions = android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH
            inputType = android.text.InputType.TYPE_CLASS_TEXT
        }
        // Κατηγορία: κουμπί που ανοίγει λίστα (με το τηλεχειριστήριο πιο εύκολο από dropdown).
        val genres = libraryTab.allGenres()
        var genre = libraryTab.genre.takeIf { it in genres } ?: ""
        val categoryButton = android.widget.Button(this).apply {
            isAllCaps = false
            fun label() {
                text = getString(R.string.library_category,
                    genre.ifEmpty { getString(R.string.library_category_all) })
            }
            label()
            setOnClickListener {
                val names = listOf(getString(R.string.library_category_all)) + genres
                AlertDialog.Builder(this@MainActivity, R.style.Theme_TVmedia_Dialog)
                    .setTitle(R.string.library_category_title)
                    .setSingleChoiceItems(names.toTypedArray(), genres.indexOf(genre) + 1) { picker, which ->
                        genre = if (which == 0) "" else genres[which - 1]
                        label()
                        picker.dismiss()
                        // Τηλεχειριστήριο: αμέσως στο «Αναζήτηση», ένα OK και φεύγει.
                        rootView.findViewById<View>(android.R.id.button1)?.requestFocus()
                    }
                    .show()
            }
            visibility = if (genres.isEmpty()) View.GONE else View.VISIBLE
            nextFocusDownId = android.R.id.button1 // κάτω: «Αναζήτηση», όχι «Άκυρο»
        }
        val box = android.widget.LinearLayout(this).apply {
            orientation = android.widget.LinearLayout.VERTICAL
            val pad = (20 * density).toInt()
            setPadding(pad, (8 * density).toInt(), pad, 0)
            addView(field)
            addView(categoryButton, android.widget.LinearLayout.LayoutParams(
                android.widget.LinearLayout.LayoutParams.MATCH_PARENT,
                android.widget.LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = (8 * density).toInt() })
        }
        val builder = AlertDialog.Builder(this, R.style.Theme_TVmedia_Dialog)
            .setTitle(R.string.library_search)
            .setView(box)
            .setPositiveButton(R.string.library_search, null)
            .setNegativeButton(android.R.string.cancel, null)
        if (libraryTab.isSearching) builder.setNeutralButton(R.string.library_search_clear) { _, _ -> applySearch("", "") }
        val dialog = builder.create()
        fun submit() {
            val text = field.text.toString().trim()
            if ((text.isNotEmpty() || genre.isNotEmpty()) && !applySearch(text, genre)) {
                val what = listOf(text, genre).filter { it.isNotEmpty() }.joinToString(" · ")
                Toast.makeText(this, getString(R.string.library_search_none, what), Toast.LENGTH_SHORT).show()
                return
            }
            dialog.dismiss()
            if (text.isEmpty() && genre.isEmpty()) applySearch("", "")
        }
        field.setOnEditorActionListener { _, _, _ -> submit(); true }
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener { submit() }
            field.requestFocus()
        }
        dialog.window?.setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE)
        dialog.show()
    }

    private fun applySearch(text: String, genre: String): Boolean {
        if (!libraryTab.search(text, genre)) return false
        updateSearchButton()
        libraryTab.focus()
        return true
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        // Πίσω με ενεργή αναζήτηση: ξανά όλο το video club (όχι έξοδος).
        if (tab == TAB_LIBRARY && libraryTab.isSearching) {
            applySearch("", "")
            return
        }
        @Suppress("DEPRECATION")
        super.onBackPressed()
    }

    // ---------- Υπολογιστής (κινητό/tablet) ----------

    private fun showPcDialog() {
        val view = LayoutInflater.from(this).inflate(R.layout.dialog_pc, null)
        val mode = view.findViewById<android.widget.RadioGroup>(R.id.pc_mode)
        val ipField = view.findViewById<android.widget.EditText>(R.id.pc_ip)
        val status = view.findViewById<TextView>(R.id.pc_status)
        mode.check(if (PcLink.isManual(this)) R.id.pc_manual else R.id.pc_auto)
        ipField.setText(PcLink.manualIp(this).ifBlank { PcLink.lastPc(this)?.ip ?: "" })
        ipField.isEnabled = PcLink.isManual(this)
        mode.setOnCheckedChangeListener { _, id -> ipField.isEnabled = id == R.id.pc_manual }
        status.text = PcLink.lastPc(this)?.let { getString(R.string.pc_last, it.name, it.ip) } ?: getString(R.string.pc_never)
        val dialog = AlertDialog.Builder(this, R.style.Theme_TVmedia_Dialog)
            .setTitle(R.string.pc_title)
            .setView(view)
            .setPositiveButton(R.string.pc_connect, null)
            .setNegativeButton(R.string.pc_close, null)
            .create()
        dialog.setOnShowListener {
            val connect = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
            connect.setOnClickListener {
                val manual = mode.checkedRadioButtonId == R.id.pc_manual
                val ip = ipField.text.toString().trim()
                if (manual && !PcLink.isValidIp(ip)) {
                    status.setText(R.string.pc_bad_ip)
                    return@setOnClickListener
                }
                PcLink.save(this, manual, ip)
                status.setText(R.string.pc_searching)
                connect.isEnabled = false
                PcLink.connect(this) { pc ->
                    connect.isEnabled = true
                    status.text = when {
                        pc != null -> getString(R.string.pc_connected, pc.name, pc.ip)
                        manual -> getString(R.string.pc_not_found_manual, ip)
                        else -> getString(R.string.pc_not_found)
                    }
                }
            }
        }
        dialog.show()
    }

    // ---------- Λήψεις (κινητό/tablet) ----------

    private fun renderDownloads() {
        val items = Downloads.all(this)
        val changed = items.size != downloadsCount || downloadsList.childCount != items.size
        downloadsCount = items.size
        findViewById<TextView>(R.id.downloads_free).text =
            getString(R.string.download_free, Formatter.formatShortFileSize(this, Downloads.freeBytes(this)))
        if (changed) {
            downloadsList.removeAllViews()
            val inflater = LayoutInflater.from(this)
            items.forEach { downloadsList.addView(inflater.inflate(R.layout.item_download, downloadsList, false)) }
        }
        val density = resources.displayMetrics.density
        items.forEachIndexed { i, d ->
            val row = downloadsList.getChildAt(i) ?: return@forEachIndexed
            row.findViewById<TextView>(R.id.download_title).text = d.title
            row.findViewById<TextView>(R.id.download_note).apply {
                text = DownloadUi.note(this@MainActivity, d)
                @Suppress("DEPRECATION")
                setTextColor(resources.getColor(if (d.isDone) R.color.offline else R.color.text_muted))
            }
            val bar = row.findViewById<android.widget.ProgressBar>(R.id.download_bar)
            bar.visibility = if (d.isActive) View.VISIBLE else View.GONE
            bar.progress = (d.percent * 10).toInt()
            val poster = row.findViewById<ImageView>(R.id.download_poster)
            if (poster.tag != d.poster) {
                poster.tag = d.poster
                ImageLoader.load(poster, d.poster, (54 * density).toInt(), (81 * density).toInt()) { }
            }
            row.setOnClickListener { openDownload(d) }
            row.setOnLongClickListener {
                downloadOptions(d)
                true
            }
        }
        applyVisibility()
    }

    private fun openDownload(d: Downloads.Item) {
        if (!d.isDone) return downloadOptions(d)
        val item = LibraryStore.get(this).items.firstOrNull { it.id == d.id }
        startActivity(
            if (item != null) libraryPlayIntent(this, item)
            else Intent(this, PlayerActivity::class.java).setData(Uri.parse(d.url))
                .putExtra(PlayerActivity.EXTRA_TITLE, d.title)
                .putExtra(PlayerActivity.EXTRA_LIBRARY_ID, d.id)
        )
    }

    private fun downloadOptions(d: Downloads.Item) {
        val options = mutableListOf<Pair<String, () -> Unit>>()
        if (d.isDone) options += getString(R.string.option_play) to { openDownload(d) }
        val item = LibraryStore.get(this).items.firstOrNull { it.id == d.id }
        if (d.isFailed && item != null) {
            options += getString(R.string.download_retry) to { DownloadUi.action(this, item) { renderDownloads() } }
        }
        options += (if (d.isActive) getString(R.string.download_cancel) else getString(R.string.download_remove)) to {
            if (d.isDone) DownloadUi.confirmRemove(this, d.id, d.title) { renderDownloads() }
            else {
                Downloads.remove(this, d.id)
                renderDownloads()
            }
        }
        AlertDialog.Builder(this, R.style.Theme_TVmedia_Dialog)
            .setTitle(d.title)
            .setItems(options.map { it.first }.toTypedArray()) { _, which -> options[which].second() }
            .show()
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
            Device.asChip(item, categoriesView)
            item.setOnClickListener { showCategory(name) }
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
                        bindingAdapterPosition % ((grid.layoutManager as GridLayoutManager).spanCount) == 0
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
        if (Device.isTouch(this)) {
            Downloads.addListener(this, downloadsListener)
            renderDownloads()
            // Λέει «γεια» στον υπολογιστή: στέλνει αμέσως ό,τι νέο έχει (video club, κανάλια).
            PcLink.connect(this) { pc -> if (pc != null && !isFinishing) Updater.check(this, pc) }
            Downloads.resumePending(this)
            Updater.onResume(this)
        }
        // Άδειο ιστορικό: ανοίγει το video club ή τα κανάλια, αν υπάρχουν.
        if (!prefs.contains("tab") || (tab == TAB_HISTORY && historyCount == 0)) {
            tab = when {
                historyCount > 0 -> TAB_HISTORY
                !libraryTab.isEmpty -> TAB_LIBRARY
                catalog.channels.isNotEmpty() -> TAB_CHANNELS
                Device.isTouch(this) && downloadsCount > 0 -> TAB_DOWNLOADS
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
        // Σε κινητό ο δέκτης τρέχει μόνο με την εφαρμογή ανοιχτή: δεν χρειάζεται η άδεια.
        if (Device.isTv(this)) askOverlayPermission()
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
        if (keyCode == KeyEvent.KEYCODE_SEARCH && !libraryTab.isEmpty) {
            showSearch()
            return true
        }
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

    companion object {
        const val EXTRA_TAB = "tab"
        private var overlayAsked = false
        const val TAB_HISTORY = "history"
        const val TAB_CHANNELS = "channels"
        const val TAB_LIBRARY = "library"
        const val TAB_DOWNLOADS = "downloads"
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
