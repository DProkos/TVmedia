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
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.net.Inet4Address
import java.net.NetworkInterface

/** Αρχική οθόνη: το ιστορικό, για να συνεχίζεις βίντεο από εκεί που σταμάτησες. */
class MainActivity : Activity() {
    private lateinit var store: HistoryStore
    private lateinit var list: LinearLayout
    private lateinit var scroll: ScrollView
    private lateinit var content: View
    private lateinit var empty: View
    private var focusedUrl: String? = null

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
        ReceiverService.start(this)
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
        render()
        askOverlayPermission()
    }

    private fun render() {
        val items = store.all()
        content.visibility = if (items.isEmpty()) View.GONE else View.VISIBLE
        empty.visibility = if (items.isEmpty()) View.VISIBLE else View.GONE

        list.removeAllViews()
        val inflater = LayoutInflater.from(this)
        items.forEach { list.addView(createRow(inflater, it)) }

        // Η εστίαση μένει στο βίντεο που ήταν επιλεγμένο (π.χ. μετά την αναπαραγωγή).
        val index = items.indexOfFirst { it.url == focusedUrl }.coerceAtLeast(0)
        list.getChildAt(index)?.requestFocus()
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
