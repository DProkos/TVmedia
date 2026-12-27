package com.dprokos.tvmedia

import android.app.Notification
import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.util.UnstableApi
import androidx.media3.common.util.Util
import androidx.media3.database.StandaloneDatabaseProvider
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.datasource.ResolvingDataSource
import androidx.media3.datasource.cache.NoOpCacheEvictor
import androidx.media3.datasource.cache.SimpleCache
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.offline.Download
import androidx.media3.exoplayer.offline.DownloadHelper
import androidx.media3.exoplayer.offline.DownloadManager
import androidx.media3.exoplayer.offline.DownloadNotificationHelper
import androidx.media3.exoplayer.offline.DownloadRequest
import androidx.media3.exoplayer.offline.DownloadService
import androidx.media3.exoplayer.scheduler.Requirements
import androidx.media3.exoplayer.scheduler.Scheduler
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

/**
 * Κατέβασμα ταινιών/επεισοδίων του video club στο κινητό, για να παίζουν χωρίς internet.
 * Το κάνει το Media3 (DownloadManager): HLS (μία ποιότητα, έως 720p για να μη γεμίζει
 * ο χώρος) και κανονικά αρχεία, με συνέχεια αν κοπεί. Ο player διαβάζει πρώτα από εδώ.
 *
 * Το id κάθε λήψης είναι το id της ταινίας στο video club· οι υπότιτλοι κατεβαίνουν
 * ως ξεχωριστές λήψεις με id "<id>#sub<n>".
 */
@androidx.annotation.OptIn(UnstableApi::class)
object Downloads {
    private var database: StandaloneDatabaseProvider? = null
    private var cacheInstance: SimpleCache? = null
    private var managerInstance: DownloadManager? = null
    private var notifications: DownloadNotificationHelper? = null
    /** Headers (Referer/Origin/User-Agent) ανά host, από τις λήψεις που ξεκίνησαν. */
    private val headersByHost = mutableMapOf<String, Map<String, String>>()
    private var lastHeaders: Map<String, String> = emptyMap()
    private val main = Handler(Looper.getMainLooper())

    const val CHANNEL = "downloads"
    private const val SUB_MARK = "#sub"
    private const val MAX_HEIGHT = 720

    /** Μια λήψη όπως τη δείχνουμε (ό,τι χρειάζεται και χωρίς τη βιβλιοθήκη). */
    data class Item(
        val id: String,
        val title: String,
        val poster: String,
        val url: String,
        val state: Int,
        val percent: Float,
        val bytes: Long,
        val failureReason: Int,
    ) {
        val isDone get() = state == Download.STATE_COMPLETED
        val isFailed get() = state == Download.STATE_FAILED
        val isActive get() = state == Download.STATE_DOWNLOADING || state == Download.STATE_QUEUED ||
            state == Download.STATE_RESTARTING
    }

    @Synchronized
    private fun db(context: Context) =
        database ?: StandaloneDatabaseProvider(context.applicationContext).also { database = it }

    private fun dir(context: Context): File {
        val base = context.applicationContext.getExternalFilesDir(null) ?: context.applicationContext.filesDir
        return File(base, "downloads")
    }

    @Synchronized
    fun cache(context: Context): SimpleCache =
        cacheInstance ?: SimpleCache(dir(context), NoOpCacheEvictor(), db(context)).also { cacheInstance = it }

    private fun upstream(): DataSource.Factory {
        // Χωρίς δικό του User-Agent: τον βάζουν τα headers κάθε λήψης (πάντα υπάρχει).
        val http = DefaultHttpDataSource.Factory()
            .setAllowCrossProtocolRedirects(true)
            .setConnectTimeoutMs(15_000)
            .setReadTimeoutMs(30_000)
        return ResolvingDataSource.Factory(http) { spec ->
            val host = spec.uri.host ?: ""
            val headers = synchronized(headersByHost) { headersByHost[host] ?: lastHeaders }
            spec.withAdditionalHeaders(headers.ifEmpty { mapOf("User-Agent" to PlayerActivity.DEFAULT_USER_AGENT) })
        }
    }

    @Synchronized
    fun manager(context: Context): DownloadManager = managerInstance ?: run {
        val app = context.applicationContext
        val manager = DownloadManager(app, db(app), cache(app), upstream(), Executors.newFixedThreadPool(3))
        manager.maxParallelDownloads = 2
        manager.requirements = Requirements(Requirements.NETWORK)
        // Headers των λήψεων που δεν τελείωσαν (μετά από επανεκκίνηση της εφαρμογής).
        runCatching {
            manager.downloadIndex.getDownloads().use { cursor ->
                while (cursor.moveToNext()) rememberHeaders(cursor.download.request)
            }
        }
        managerInstance = manager
        manager
    }

    /**
     * Ο DownloadManager ξεκινά «σε παύση» και τον ξεκινά μόνο το DownloadService.
     * Όταν ανοίγει ξανά η εφαρμογή με λήψεις που δεν τελείωσαν, ξεκινάμε την
     * υπηρεσία ώστε να συνεχίσουν (αλλιώς μένουν για πάντα «σε αναμονή»).
     */
    fun resumePending(context: Context) {
        val app = context.applicationContext
        val pending = runCatching {
            manager(app).downloadIndex.getDownloads(
                Download.STATE_QUEUED, Download.STATE_DOWNLOADING, Download.STATE_RESTARTING,
            ).use { it.count > 0 }
        }.getOrDefault(false)
        if (pending) runCatching {
            DownloadService.sendResumeDownloads(app, TVmediaDownloadService::class.java, true)
        }
    }

    fun notificationHelper(context: Context) =
        notifications ?: DownloadNotificationHelper(context.applicationContext, CHANNEL).also { notifications = it }

    private fun data(request: DownloadRequest): JSONObject =
        runCatching { JSONObject(String(request.data, Charsets.UTF_8)) }.getOrDefault(JSONObject())

    private fun rememberHeaders(request: DownloadRequest) {
        val headers = data(request).optJSONObject("headers") ?: return
        val map = headers.keys().asSequence().associateWith { headers.optString(it) }
        synchronized(headersByHost) {
            request.uri.host?.let { headersByHost[it] = map }
            lastHeaders = map
        }
    }

    // ---------- κατάσταση ----------

    private fun Download.toItem(): Item {
        val d = data(request)
        return Item(
            id = request.id,
            title = d.optString("title").ifBlank { request.uri.lastPathSegment ?: request.id },
            poster = d.optString("poster"),
            url = d.optString("url"),
            state = state,
            percent = percentDownloaded.takeIf { it >= 0 } ?: 0f,
            bytes = bytesDownloaded,
            failureReason = failureReason,
        )
    }

    /** Όλες οι λήψεις (χωρίς τους υπότιτλους), πιο πρόσφατες πρώτα. */
    fun all(context: Context): List<Item> {
        val list = mutableListOf<Pair<Item, Long>>()
        runCatching {
            manager(context).downloadIndex.getDownloads().use { cursor ->
                while (cursor.moveToNext()) {
                    val d = cursor.download
                    if (SUB_MARK !in d.request.id) list += d.toItem() to d.startTimeMs
                }
            }
        }
        val live = manager(context).currentDownloads.associateBy { it.request.id }
        return list.sortedByDescending { it.second }.map { (item, _) -> live[item.id]?.toItem() ?: item }
    }

    fun get(context: Context, id: String): Item? {
        val live = manager(context).currentDownloads.firstOrNull { it.request.id == id }
        if (live != null) return live.toItem()
        return runCatching { manager(context).downloadIndex.getDownload(id)?.toItem() }.getOrNull()
    }

    /** Η ολοκληρωμένη λήψη για αυτό το video club id ή αυτό το link (για τον player). */
    fun completed(context: Context, id: String?, url: String): Download? = runCatching {
        val index = manager(context).downloadIndex
        id?.let { index.getDownload(it) }?.takeIf { it.state == Download.STATE_COMPLETED }?.let { return@runCatching it }
        index.getDownloads(Download.STATE_COMPLETED).use { cursor ->
            while (cursor.moveToNext()) {
                val d = cursor.download
                if (SUB_MARK !in d.request.id && (d.request.uri.toString() == url || data(d.request).optString("url") == url)) {
                    return@runCatching d
                }
            }
        }
        null
    }.getOrNull()

    fun addListener(context: Context, listener: DownloadManager.Listener) = manager(context).addListener(listener)
    fun removeListener(context: Context, listener: DownloadManager.Listener) = manager(context).removeListener(listener)

    /** Ελεύθερος χώρος εκεί που αποθηκεύονται οι λήψεις. */
    fun freeBytes(context: Context): Long = runCatching {
        val d = dir(context)
        d.mkdirs()
        d.usableSpace
    }.getOrDefault(0L)

    // ---------- ενέργειες ----------

    /** Ξεκινά το κατέβασμα. onError: μήνυμα στο main thread αν δεν μπορεί να ξεκινήσει. */
    fun start(context: Context, item: LibraryItem, onError: (String) -> Unit) {
        val app = context.applicationContext
        val headers = buildMap {
            put("User-Agent", item.userAgent.ifBlank { PlayerActivity.DEFAULT_USER_AGENT })
            if (item.referer.isNotBlank()) put("Referer", item.referer)
            if (item.origin.isNotBlank()) put("Origin", item.origin)
        }
        val data = JSONObject()
            .put("title", item.playTitle)
            .put("poster", item.poster.ifBlank { item.still })
            .put("url", item.url)
            .put("headers", JSONObject(headers))
            .put("subtitles", JSONArray(SubtitleTrack.listToJson(item.subtitles)))
        synchronized(headersByHost) {
            Uri.parse(item.url).host?.let { headersByHost[it] = headers }
            lastHeaders = headers
        }
        Thread {
            // Το link δεν λέει πάντα τι είναι (π.χ. /stream?token=…): ρωτάμε τον server, όπως ο player.
            val mime = probeMime(item.url, headers)
            main.post {
                val media = MediaItem.Builder().setUri(item.url).apply { mime?.let { setMimeType(it) } }.build()
                val params = DownloadHelper.getDefaultTrackSelectorParameters(app).buildUpon()
                    .setMaxVideoSize(Int.MAX_VALUE, MAX_HEIGHT)
                    .build()
                val helper = DownloadHelper.forMediaItem(media, params, DefaultRenderersFactory(app), upstream())
                helper.prepare(object : DownloadHelper.Callback {
                    override fun onPrepared(helper: DownloadHelper) {
                        val request = helper.getDownloadRequest(item.id, data.toString().toByteArray(Charsets.UTF_8))
                        helper.release()
                        DownloadService.sendAddDownload(app, TVmediaDownloadService::class.java, request, true)
                        item.subtitles.forEachIndexed { i, sub ->
                            val subRequest = DownloadRequest.Builder("${item.id}$SUB_MARK$i", Uri.parse(sub.url))
                                .setData(data.toString().toByteArray(Charsets.UTF_8))
                                .build()
                            DownloadService.sendAddDownload(app, TVmediaDownloadService::class.java, subRequest, false)
                        }
                    }

                    override fun onPrepareError(helper: DownloadHelper, e: IOException) {
                        helper.release()
                        onError(e.message ?: e.javaClass.simpleName)
                    }
                })
            }
        }.start()
    }

    /** Σβήνει τη λήψη (και τους υπότιτλούς της) από το κινητό. */
    fun remove(context: Context, id: String) {
        val app = context.applicationContext
        DownloadService.sendRemoveDownload(app, TVmediaDownloadService::class.java, id, false)
        runCatching {
            manager(app).downloadIndex.getDownloads().use { cursor ->
                while (cursor.moveToNext()) {
                    val subId = cursor.download.request.id
                    if (subId.startsWith(id + SUB_MARK)) {
                        DownloadService.sendRemoveDownload(app, TVmediaDownloadService::class.java, subId, false)
                    }
                }
            }
        }
    }

    fun probeMime(url: String, headers: Map<String, String>): String? {
        val uri = Uri.parse(url)
        if (Util.inferContentType(uri) != androidx.media3.common.C.CONTENT_TYPE_OTHER) return null
        return try {
            val conn = URL(url).openConnection() as HttpURLConnection
            conn.connectTimeout = 10_000
            conn.readTimeout = 10_000
            headers.forEach { (k, v) -> conn.setRequestProperty(k, v) }
            val type = conn.contentType?.lowercase() ?: ""
            val head = conn.inputStream.use { stream ->
                val buffer = ByteArray(512)
                val n = stream.read(buffer)
                if (n > 0) String(buffer, 0, n, Charsets.UTF_8) else ""
            }
            conn.disconnect()
            when {
                "mpegurl" in type || head.trimStart('\uFEFF', ' ', '\r', '\n', '\t').startsWith("#EXTM3U") ->
                    MimeTypes.APPLICATION_M3U8
                "dash+xml" in type || "<MPD" in head -> MimeTypes.APPLICATION_MPD
                else -> null
            }
        } catch (e: Exception) {
            null
        }
    }
}

/** Η υπηρεσία που κατεβάζει στο παρασκήνιο, με ειδοποίηση προόδου. */
@androidx.annotation.OptIn(UnstableApi::class)
class TVmediaDownloadService : DownloadService(
    2, DEFAULT_FOREGROUND_NOTIFICATION_UPDATE_INTERVAL, Downloads.CHANNEL, R.string.download_channel, 0,
) {
    override fun getDownloadManager(): DownloadManager = Downloads.manager(this)

    override fun getScheduler(): Scheduler? = null

    override fun getForegroundNotification(downloads: MutableList<Download>, notMetRequirements: Int): Notification {
        val open = android.app.PendingIntent.getActivity(
            this, 0,
            android.content.Intent(this, MainActivity::class.java).putExtra(MainActivity.EXTRA_TAB, "downloads"),
            android.app.PendingIntent.FLAG_IMMUTABLE or android.app.PendingIntent.FLAG_UPDATE_CURRENT,
        )
        return Downloads.notificationHelper(this).buildProgressNotification(
            this, R.drawable.ic_download, open, null, downloads, notMetRequirements,
        )
    }
}
