package com.dprokos.tvmedia

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.format.Formatter
import android.view.View
import android.widget.ImageView
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.offline.Download
import androidx.media3.exoplayer.offline.DownloadManager
import java.util.Locale

/** Κινητό/tablet: μια ταινία ή ένα επεισόδιο, με Play / Συνέχεια / Από την αρχή / Κατέβασμα. */
@androidx.annotation.OptIn(UnstableApi::class)
class DetailsActivity : Activity() {
    private lateinit var item: LibraryItem
    private lateinit var store: HistoryStore
    private lateinit var playButton: TextView
    private lateinit var startOverButton: TextView
    private lateinit var downloadButton: TextView
    private lateinit var downloadBar: ProgressBar
    private lateinit var downloadNote: TextView
    private val handler = Handler(Looper.getMainLooper())
    private val tick = object : Runnable {
        override fun run() {
            renderDownload()
            if (Downloads.get(this@DetailsActivity, item.id)?.isActive == true) handler.postDelayed(this, 1_000)
        }
    }
    private val listener = object : DownloadManager.Listener {
        override fun onDownloadChanged(manager: DownloadManager, download: Download, finalException: Exception?) {
            if (download.request.id == item.id) {
                renderDownload()
                handler.removeCallbacks(tick)
                handler.post(tick)
            }
        }

        override fun onDownloadRemoved(manager: DownloadManager, download: Download) {
            if (download.request.id == item.id) renderDownload()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val found = intent.getStringExtra(EXTRA_ID)?.let { id -> LibraryStore.get(this).items.firstOrNull { it.id == id } }
        if (found == null) {
            finish()
            return
        }
        item = found
        Device.lockListOrientation(this)
        setContentView(R.layout.activity_details)
        store = HistoryStore(this)
        playButton = findViewById(R.id.details_play)
        startOverButton = findViewById(R.id.details_start_over)
        downloadButton = findViewById(R.id.details_download)
        downloadBar = findViewById(R.id.details_download_bar)
        downloadNote = findViewById(R.id.details_download_note)

        findViewById<TextView>(R.id.details_title).text = if (item.isEpisode) item.series.ifBlank { item.title } else item.title
        findViewById<TextView>(R.id.details_meta).text = meta()
        findViewById<TextView>(R.id.details_overview).text = item.overview.ifBlank { item.seriesOverview }
        val backdrop = findViewById<ImageView>(R.id.details_backdrop)
        val width = resources.displayMetrics.widthPixels
        ImageLoader.load(backdrop, (if (item.isEpisode) item.still else "").ifBlank { item.backdrop.ifBlank { item.poster } },
            width, width * 9 / 16) { }
        // Tablet: το κείμενο δεν απλώνεται σε όλο το πλάτος.
        val dp = resources.displayMetrics.density
        val maxBody = (640 * dp).toInt()
        if (width > maxBody + (40 * dp).toInt()) {
            val side = (width - maxBody) / 2
            findViewById<View>(R.id.details_body).setPadding(side, 0, side, (28 * dp).toInt())
        }

        playButton.setOnClickListener { play(startOver = false) }
        startOverButton.setOnClickListener { play(startOver = true) }
        downloadButton.setOnClickListener { DownloadUi.action(this, item) { renderDownload() } }
        findViewById<View>(R.id.details_cast).setOnClickListener {
            Cast.showPicker(this, castMedia(item, store.find(item.url)?.resumePositionMs() ?: 0))
        }
    }

    private fun meta(): String {
        val parts = mutableListOf<String>()
        if (item.isEpisode) {
            parts += listOf(item.code, item.episodeTitle).filter { it.isNotBlank() }.joinToString(" · ")
        } else {
            if (item.year > 0) parts += item.year.toString()
            if (item.rating > 0) parts += "★ " + String.format(Locale.getDefault(), "%.1f", item.rating)
            parts += item.genres.take(3)
        }
        return parts.filter { it.isNotBlank() }.joinToString("  ·  ")
    }

    override fun onResume() {
        super.onResume()
        if (!::item.isInitialized) return
        val resume = store.find(item.url)?.resumePositionMs() ?: 0
        playButton.text = if (resume > 0) "▶  " + getString(R.string.option_resume, formatTime(resume))
            else "▶  " + getString(R.string.option_play)
        startOverButton.visibility = if (resume > 0) View.VISIBLE else View.GONE
        Downloads.addListener(this, listener)
        handler.post(tick)
    }

    override fun onPause() {
        if (::item.isInitialized) Downloads.removeListener(this, listener)
        handler.removeCallbacks(tick)
        super.onPause()
    }

    private fun play(startOver: Boolean) = startActivity(libraryPlayIntent(this, item, startOver))

    private fun renderDownload() {
        val d = Downloads.get(this, item.id)
        downloadButton.text = DownloadUi.buttonLabel(this, d)
        downloadBar.visibility = if (d?.isActive == true) View.VISIBLE else View.GONE
        downloadBar.progress = ((d?.percent ?: 0f) * 10).toInt()
        val note = DownloadUi.note(this, d)
        downloadNote.text = note
        @Suppress("DEPRECATION")
        downloadNote.setTextColor(resources.getColor(if (d?.isDone == true) R.color.offline else R.color.text_muted))
        downloadNote.visibility = if (note.isBlank()) View.GONE else View.VISIBLE
    }

    companion object {
        const val EXTRA_ID = "id"

        fun castMedia(item: LibraryItem, positionMs: Long) = Cast.Media(
            url = item.url,
            title = item.playTitle,
            poster = item.backdrop.ifBlank { item.poster },
            referer = item.referer,
            origin = item.origin,
            userAgent = item.userAgent,
            subtitles = item.subtitles,
            positionMs = positionMs,
        )

        fun intent(context: Context, item: LibraryItem): Intent =
            Intent(context, DetailsActivity::class.java).putExtra(EXTRA_ID, item.id)
    }
}

/** Κοινά για το κουμπί «Κατέβασμα» (λεπτομέρειες, επιλογές αφίσας, επεισόδια, λήψεις). */
@androidx.annotation.OptIn(UnstableApi::class)
object DownloadUi {
    private const val LOW_SPACE = 2L * 1024 * 1024 * 1024

    fun buttonLabel(context: Context, d: Downloads.Item?): String = when {
        d == null -> context.getString(R.string.download)
        d.isDone -> context.getString(R.string.download_remove)
        d.isFailed -> context.getString(R.string.download_retry)
        else -> context.getString(R.string.download_cancel)
    }

    /** Η κατάσταση σε μια γραμμή (κάτω από το κουμπί / στη λίστα λήψεων). */
    fun note(context: Context, d: Downloads.Item?): String = when {
        d == null -> context.getString(R.string.download_free, Formatter.formatShortFileSize(context, Downloads.freeBytes(context)))
        d.isDone -> "✓ " + context.getString(R.string.download_done) + " · " + Formatter.formatShortFileSize(context, d.bytes)
        d.isFailed -> context.getString(R.string.download_failed)
        d.state == Download.STATE_QUEUED -> context.getString(R.string.download_queued)
        d.state == Download.STATE_DOWNLOADING -> context.getString(R.string.download_progress, d.percent.toInt()) +
            " · " + Formatter.formatShortFileSize(context, d.bytes)
        else -> context.getString(R.string.download_no_network)
    }

    /** Πάτημα στο κουμπί: κατέβασμα / ακύρωση / διαγραφή / ξανά. */
    fun action(activity: Activity, item: LibraryItem, changed: () -> Unit) {
        val d = Downloads.get(activity, item.id)
        when {
            d == null -> start(activity, item, changed)
            d.isFailed -> {
                Downloads.remove(activity, item.id)
                start(activity, item, changed)
            }
            d.isDone -> confirmRemove(activity, item.id, item.playTitle, changed)
            else -> {
                Downloads.remove(activity, item.id)
                changed()
            }
        }
    }

    fun confirmRemove(activity: Activity, id: String, title: String, changed: () -> Unit) {
        AlertDialog.Builder(activity, R.style.Theme_TVmedia_Dialog)
            .setTitle(activity.getString(R.string.download_remove_q, title))
            .setPositiveButton(R.string.delete) { _, _ ->
                Downloads.remove(activity, id)
                changed()
            }
            .setNegativeButton(R.string.cancel, null)
            .show()
    }

    private fun start(activity: Activity, item: LibraryItem, changed: () -> Unit) {
        val free = Downloads.freeBytes(activity)
        if (free in 1 until LOW_SPACE) {
            AlertDialog.Builder(activity, R.style.Theme_TVmedia_Dialog)
                .setMessage(activity.getString(R.string.download_low_space, Formatter.formatShortFileSize(activity, free)))
                .setPositiveButton(R.string.download_anyway) { _, _ -> begin(activity, item, changed) }
                .setNegativeButton(R.string.cancel, null)
                .show()
        } else {
            begin(activity, item, changed)
        }
    }

    private fun begin(activity: Activity, item: LibraryItem, changed: () -> Unit) {
        // Android 13+: χωρίς την άδεια η λήψη γίνεται κανονικά, απλώς χωρίς ειδοποίηση προόδου.
        if (Build.VERSION.SDK_INT >= 33 &&
            activity.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            activity.requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        Downloads.start(activity, item) { error ->
            if (!activity.isFinishing) {
                Toast.makeText(activity, activity.getString(R.string.download_error, error), Toast.LENGTH_LONG).show()
                changed()
            }
        }
        Toast.makeText(activity, R.string.download_started, Toast.LENGTH_SHORT).show()
        changed()
    }
}
