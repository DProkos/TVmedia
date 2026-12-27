package com.dprokos.tvmedia

import android.app.PendingIntent
import android.content.Intent
import android.net.Uri
import android.os.Handler
import android.os.Looper
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.datasource.ResolvingDataSource
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.LibraryResult
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaSession
import com.google.common.collect.ImmutableList
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture

/**
 * Android Auto: ο TVmedia Player σαν εφαρμογή ήχου στην οθόνη του αυτοκινήτου.
 * Λίστες: Κανάλια (ανά κατηγορία), Συνέχισε, Ταινίες, Σειρές, Λήψεις. Παίζει μόνο τον ήχο
 * (η Google δεν επιτρέπει βίντεο στο Android Auto) με το χαμηλότερο bitrate, για λίγα δεδομένα.
 * Ό,τι έχει κατέβει παίζει από τη συσκευή, χωρίς internet. Η θέση κρατιέται στο ιστορικό,
 * οπότε μια ταινία συνεχίζει μετά στο κινητό ή στην TV από το ίδιο σημείο.
 */
@UnstableApi
class AutoService : MediaLibraryService() {
    private var session: MediaLibrarySession? = null
    private lateinit var player: ExoPlayer
    private val main = Handler(Looper.getMainLooper())

    /** Headers του βίντεο που παίζει (User-Agent, Referer): μπαίνουν σε κάθε αίτημα. */
    @Volatile private var headers: Map<String, String> = mapOf("User-Agent" to PlayerActivity.DEFAULT_USER_AGENT)
    /** Τι παίζει τώρα (για το ιστορικό). */
    private var current: Playable? = null

    private data class Playable(val item: MediaItem, val url: String, val title: String, val headers: Map<String, String>,
                                val referer: String?, val origin: String?, val userAgent: String?,
                                val resumeMs: Long, val live: Boolean)

    override fun onCreate() {
        super.onCreate()
        val http = DefaultHttpDataSource.Factory()
            .setUserAgent(null)  // έρχεται από τα headers
            .setAllowCrossProtocolRedirects(true)
            .setConnectTimeoutMs(15_000)
            .setReadTimeoutMs(20_000)
        val network = ResolvingDataSource.Factory(DefaultDataSource.Factory(this, http)) { spec ->
            if (spec.uri.scheme?.startsWith("http") == true) spec.withAdditionalHeaders(headers) else spec
        }
        val upstream = CacheDataSource.Factory()
            .setCache(Downloads.cache(this))
            .setUpstreamDataSourceFactory(network)
            .setCacheWriteDataSinkFactory(null)
        player = ExoPlayer.Builder(this)
            .setMediaSourceFactory(DefaultMediaSourceFactory(upstream))
            .setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA)
                .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(), true)
            .setHandleAudioBecomingNoisy(true)
            .build()
        // Μόνο ήχος: χωρίς εικόνα και με το φθηνότερο stream.
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon()
            .setTrackTypeDisabled(C.TRACK_TYPE_VIDEO, true)
            .setForceLowestBitrate(true)
            .build()
        player.addListener(object : Player.Listener {
            override fun onIsPlayingChanged(isPlaying: Boolean) {
                if (!isPlaying) saveProgress()
            }
        })
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        session = MediaLibrarySession.Builder(this, player, Callback()).setSessionActivity(open).build()
        main.postDelayed(progressTask, PROGRESS_MS)
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaLibrarySession? = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        if (!player.playWhenReady || player.mediaItemCount == 0) stopSelf()
    }

    override fun onDestroy() {
        main.removeCallbacks(progressTask)
        saveProgress()
        session?.release()
        player.release()
        session = null
        super.onDestroy()
    }

    // ---------- ιστορικό: η θέση κρατιέται για κινητό και TV ----------

    private val progressTask = object : Runnable {
        override fun run() {
            if (player.isPlaying) saveProgress()
            main.postDelayed(this, PROGRESS_MS)
        }
    }

    private fun saveProgress() {
        val now = current ?: return
        val duration = player.duration
        if (now.live || duration == C.TIME_UNSET || duration <= 0) return
        val store = HistoryStore(this)
        if (store.find(now.url) == null) {
            store.put(HistoryEntry(url = now.url, title = now.title, referer = now.referer, origin = now.origin,
                userAgent = now.userAgent))
        }
        store.updateProgress(now.url, player.currentPosition.coerceAtLeast(0), duration)
    }

    // ---------- λίστες ----------

    private fun folder(id: String, title: String, artwork: String = ""): MediaItem = MediaItem.Builder()
        .setMediaId(id)
        .setMediaMetadata(MediaMetadata.Builder().setTitle(title).setIsBrowsable(true).setIsPlayable(false)
            .setMediaType(MediaMetadata.MEDIA_TYPE_FOLDER_MIXED)
            .apply { if (artwork.isNotBlank()) setArtworkUri(Uri.parse(artwork)) }.build())
        .build()

    private fun playable(id: String, title: String, subtitle: String, artwork: String, type: Int): MediaItem =
        MediaItem.Builder()
            .setMediaId(id)
            .setMediaMetadata(MediaMetadata.Builder().setTitle(title).setArtist(subtitle.ifBlank { null })
                .setIsBrowsable(false).setIsPlayable(true).setMediaType(type)
                .apply { if (artwork.isNotBlank()) setArtworkUri(Uri.parse(artwork)) }.build())
            .build()

    private fun children(parentId: String): List<MediaItem> {
        val channels = ChannelStore.get(this)
        val library = LibraryStore.get(this)
        return when {
            parentId == ROOT -> buildList {
                if (channels.channels.isNotEmpty()) add(folder(CHANNELS, getString(R.string.tab_channels)))
                if (continueList().isNotEmpty()) add(folder(CONTINUE, getString(R.string.auto_continue)))
                if (library.movies.isNotEmpty()) add(folder(MOVIES, getString(R.string.library_movies)))
                if (library.series.isNotEmpty()) add(folder(SERIES, getString(R.string.library_series)))
                if (Downloads.all(this@AutoService).any { it.isDone }) add(folder(DOWNLOADS, getString(R.string.tab_downloads)))
            }
            parentId == CHANNELS -> channels.visibleCategories().map { category ->
                val title = when (category) {
                    ChannelCatalog.FAVORITES -> getString(R.string.channels_favorites)
                    ChannelCatalog.ALL -> getString(R.string.channels_all)
                    else -> category
                }
                folder(CATEGORY + category, title)
            }
            parentId.startsWith(CATEGORY) -> channels.inCategory(parentId.removePrefix(CATEGORY)).map {
                playable(CHANNEL + it.n, it.name, it.category, it.logo, MediaMetadata.MEDIA_TYPE_TV_CHANNEL)
            }
            parentId == CONTINUE -> continueList().map { entry ->
                val item = library.byUrl(entry.url)
                playable(URL + entry.url, item?.playTitle ?: entry.title,
                    "${formatTime(entry.positionMs)} / ${formatTime(entry.durationMs)}", item?.poster ?: "",
                    MediaMetadata.MEDIA_TYPE_MOVIE)
            }
            parentId == MOVIES -> library.movies.map {
                playable(ITEM + it.id, it.title, if (it.year > 0) it.year.toString() else "", it.poster,
                    MediaMetadata.MEDIA_TYPE_MOVIE)
            }
            parentId == SERIES -> library.series.map { folder(SHOW + it.id, it.title, it.poster) }
            parentId.startsWith(SHOW) -> library.seriesById(parentId.removePrefix(SHOW))?.episodes.orEmpty().map {
                playable(ITEM + it.id, "${it.code} ${it.episodeTitle}".trim(), it.series, it.still.ifBlank { it.poster },
                    MediaMetadata.MEDIA_TYPE_TV_SHOW)
            }
            parentId == DOWNLOADS -> Downloads.all(this).filter { it.isDone }.map {
                playable(DOWNLOAD + it.id, it.title, "", it.poster, MediaMetadata.MEDIA_TYPE_MOVIE)
            }
            else -> emptyList()
        }
    }

    /** Ταινίες/επεισόδια που έμειναν στη μέση (όχι ζωντανά κανάλια). */
    private fun continueList(): List<HistoryEntry> =
        HistoryStore(this).all().filter { !it.isLive && !it.isFinished && it.positionMs > 0 }.take(20)

    // ---------- τι παίζει ένα στοιχείο ----------

    private fun resolve(mediaId: String): Playable? {
        val library = LibraryStore.get(this)
        val history = HistoryStore(this)
        fun headersOf(userAgent: String?, referer: String?, origin: String?) = buildMap {
            put("User-Agent", userAgent?.takeIf { it.isNotBlank() } ?: PlayerActivity.DEFAULT_USER_AGENT)
            referer?.takeIf { it.isNotBlank() }?.let { put("Referer", it) }
            origin?.takeIf { it.isNotBlank() }?.let { put("Origin", it) }
        }
        fun fromLibrary(item: LibraryItem, fallbackTitle: String = item.playTitle): Playable {
            val downloaded = Downloads.completed(this, item.id, item.url)
            val media = (downloaded?.request?.toMediaItem() ?: MediaItem.fromUri(item.url)).buildUpon()
                .setMediaId(ITEM + item.id)
                .setMediaMetadata(MediaMetadata.Builder().setTitle(fallbackTitle).setArtist(item.series.ifBlank { null })
                    .apply { if (item.poster.isNotBlank()) setArtworkUri(Uri.parse(item.poster)) }.build())
                .build()
            val resume = history.find(item.url)?.takeIf { !it.isFinished }?.positionMs ?: 0
            return Playable(media, item.url, item.playTitle, headersOf(item.userAgent, item.referer, item.origin),
                item.referer.ifBlank { null }, item.origin.ifBlank { null }, item.userAgent.ifBlank { null }, resume, false)
        }
        return when {
            mediaId.startsWith(CHANNEL) -> {
                val channel = ChannelStore.get(this).byNumber(mediaId.removePrefix(CHANNEL).toIntOrNull() ?: return null)
                    ?: return null
                val media = MediaItem.Builder().setUri(channel.url).setMediaId(mediaId)
                    .setMediaMetadata(MediaMetadata.Builder().setTitle(channel.name).setArtist(channel.category)
                        .apply { if (channel.logo.isNotBlank()) setArtworkUri(Uri.parse(channel.logo)) }.build())
                    .build()
                Playable(media, channel.url, channel.name, headersOf(channel.userAgent, channel.referer, null),
                    channel.referer, null, channel.userAgent, 0, true)
            }
            mediaId.startsWith(ITEM) -> library.items.firstOrNull { it.id == mediaId.removePrefix(ITEM) }?.let { fromLibrary(it) }
            mediaId.startsWith(URL) -> {
                val url = mediaId.removePrefix(URL)
                library.byUrl(url)?.let { return fromLibrary(it) }
                val entry = history.find(url) ?: return null
                val media = MediaItem.Builder().setUri(url).setMediaId(mediaId)
                    .setMediaMetadata(MediaMetadata.Builder().setTitle(entry.title).build()).build()
                Playable(media, url, entry.title, headersOf(entry.userAgent, entry.referer, entry.origin),
                    entry.referer, entry.origin, entry.userAgent, entry.positionMs, entry.isLive)
            }
            mediaId.startsWith(DOWNLOAD) -> {
                val id = mediaId.removePrefix(DOWNLOAD)
                library.items.firstOrNull { it.id == id }?.let { return fromLibrary(it) }
                val info = Downloads.get(this, id) ?: return null
                val download = Downloads.completed(this, id, info.url) ?: return null
                val media = download.request.toMediaItem().buildUpon().setMediaId(mediaId)
                    .setMediaMetadata(MediaMetadata.Builder().setTitle(info.title).build()).build()
                Playable(media, info.url, info.title, headersOf(null, null, null), null, null, null,
                    history.find(info.url)?.positionMs ?: 0, false)
            }
            else -> null
        }
    }

    private inner class Callback : MediaLibrarySession.Callback {
        override fun onGetLibraryRoot(session: MediaLibrarySession, browser: MediaSession.ControllerInfo,
                                      params: LibraryParams?): ListenableFuture<LibraryResult<MediaItem>> =
            Futures.immediateFuture(LibraryResult.ofItem(folder(ROOT, getString(R.string.app_name)), params))

        override fun onGetChildren(session: MediaLibrarySession, browser: MediaSession.ControllerInfo, parentId: String,
                                   page: Int, pageSize: Int, params: LibraryParams?
        ): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> {
            val all = runCatching { children(parentId) }.getOrDefault(emptyList())
            val from = (page * pageSize).coerceAtMost(all.size)
            val to = (from + pageSize).coerceAtMost(all.size)
            return Futures.immediateFuture(LibraryResult.ofItemList(ImmutableList.copyOf(all.subList(from, to)), params))
        }

        override fun onGetItem(session: MediaLibrarySession, browser: MediaSession.ControllerInfo, mediaId: String
        ): ListenableFuture<LibraryResult<MediaItem>> {
            val item = resolve(mediaId)?.item
            return Futures.immediateFuture(
                if (item != null) LibraryResult.ofItem(item, null) else LibraryResult.ofError(LibraryResult.RESULT_ERROR_BAD_VALUE))
        }

        override fun onSetMediaItems(mediaSession: MediaSession, controller: MediaSession.ControllerInfo,
                                     mediaItems: MutableList<MediaItem>, startIndex: Int, startPositionMs: Long
        ): ListenableFuture<MediaSession.MediaItemsWithStartPosition> {
            // Το αυτοκίνητο στέλνει μόνο το id: εδώ γίνεται link, headers και θέση συνέχειας.
            val chosen = mediaItems.getOrNull(startIndex.coerceAtLeast(0)) ?: mediaItems.firstOrNull()
            val playable = chosen?.let { resolve(it.mediaId) }
                ?: return Futures.immediateFuture(MediaSession.MediaItemsWithStartPosition(emptyList(), 0, 0))
            saveProgress()
            current = playable
            headers = playable.headers
            val start = if (startPositionMs != C.TIME_UNSET && startPositionMs > 0) startPositionMs else playable.resumeMs
            return Futures.immediateFuture(MediaSession.MediaItemsWithStartPosition(listOf(playable.item), 0, start))
        }

        override fun onAddMediaItems(mediaSession: MediaSession, controller: MediaSession.ControllerInfo,
                                     mediaItems: MutableList<MediaItem>): ListenableFuture<MutableList<MediaItem>> {
            val resolved = mediaItems.mapNotNull { resolve(it.mediaId) }
            resolved.firstOrNull()?.let { current = it; headers = it.headers }
            return Futures.immediateFuture(resolved.map { it.item }.toMutableList())
        }
    }

    private companion object {
        const val PROGRESS_MS = 15_000L
        const val ROOT = "root"
        const val CHANNELS = "channels"
        const val CONTINUE = "continue"
        const val MOVIES = "movies"
        const val SERIES = "series"
        const val DOWNLOADS = "downloads"
        const val CATEGORY = "cat:"
        const val SHOW = "show:"
        const val CHANNEL = "ch:"
        const val ITEM = "item:"
        const val URL = "url:"
        const val DOWNLOAD = "dl:"
    }
}
