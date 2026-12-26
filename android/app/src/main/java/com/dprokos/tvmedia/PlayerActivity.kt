package com.dprokos.tvmedia

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.widget.TextView
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.MimeTypes
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.common.util.Util
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.exoplayer.upstream.DefaultLoadErrorHandlingPolicy
import androidx.media3.ui.PlayerView
import java.net.HttpURLConnection
import java.net.URL

/**
 * Αναπαραγωγή βίντεο. Την ανοίγει το TVmedia του υπολογιστή (μέσω ADB) ή η
 * αρχική οθόνη (ιστορικό).
 *
 * - Η οθόνη μένει αναμμένη όσο παίζει, ώστε η TV να μη μπαίνει σε αδράνεια.
 * - Αν πέσει η σύνδεση, ξαναπροσπαθεί μόνη της από το ίδιο σημείο.
 * - Η θέση αποθηκεύεται συνέχεια στο ιστορικό· αν η εφαρμογή κλείσει (Home,
 *   προφύλαξη οθόνης), συνεχίζει από εκεί που ήταν.
 */
@androidx.annotation.OptIn(UnstableApi::class)
class PlayerActivity : Activity() {
    private lateinit var playerView: PlayerView
    private lateinit var messageView: TextView
    private lateinit var titleBar: View
    private lateinit var store: HistoryStore
    private val handler = Handler(Looper.getMainLooper())

    private var player: ExoPlayer? = null
    private var request: HistoryEntry? = null
    private var mimeType: String? = null
    private var mimeResolved = false
    private var hlsFallbackTried = false
    private var resumePositionMs = 0L
    private var resumePlayWhenReady = true
    private var retryCount = 0
    private var started = false
    /** Live μετάδοση καρτέλας: χωρίς ιστορικό/συνέχεια, με μικρό buffer για λίγη καθυστέρηση. */
    private var liveMirror = false
    private var consumedKeyCode = KeyEvent.KEYCODE_UNKNOWN

    private val saveProgressTask = object : Runnable {
        override fun run() {
            savePosition()
            handler.postDelayed(this, SAVE_INTERVAL_MS)
        }
    }
    private var retryPending = false
    private val retryTask = Runnable {
        retryPending = false
        player?.prepare()
    }
    private val hideMessageTask = Runnable { messageView.visibility = View.GONE }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_player)
        turnScreenOn()
        store = HistoryStore(this)
        playerView = findViewById(R.id.player_view)
        messageView = findViewById(R.id.message)
        titleBar = findViewById(R.id.title_bar)
        playerView.setControllerVisibilityListener(
            PlayerView.ControllerVisibilityListener { visibility -> titleBar.visibility = visibility }
        )
        playerView.requestFocus()
        current = java.lang.ref.WeakReference(this)
        ReceiverService.start(this)
        handleIntent(intent)
    }

    override fun onDestroy() {
        if (current?.get() === this) current = null
        super.onDestroy()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    override fun onStart() {
        super.onStart()
        started = true
        startPlayer()
    }

    override fun onStop() {
        started = false
        releasePlayer()
        super.onStop()
    }

    private fun handleIntent(intent: Intent) {
        val url = (intent.dataString ?: intent.getStringExtra(EXTRA_URL))?.trim()
        if (url.isNullOrEmpty()) {
            // Άνοιξε χωρίς βίντεο (π.χ. από το launcher ενώ δεν παίζει τίποτα).
            if (request == null) {
                startActivity(Intent(this, MainActivity::class.java))
                finish()
            }
            return
        }

        releasePlayer()
        turnScreenOn()
        liveMirror = intent.getBooleanExtra(EXTRA_LIVE_MIRROR, false)
        // Στη μετάδοση καρτέλας τα controls δεν χρειάζονται (εμφανίζονται με το OK).
        playerView.controllerAutoShow = !liveMirror
        if (liveMirror) playerView.hideController()
        val previous = if (liveMirror) null else store.find(url)
        val entry = HistoryEntry(
            url = url,
            title = intent.getStringExtra(EXTRA_TITLE)?.takeIf { it.isNotBlank() }
                ?: previous?.title ?: titleFromUrl(url),
            referer = intent.getStringExtra(EXTRA_REFERER) ?: previous?.referer,
            origin = intent.getStringExtra(EXTRA_ORIGIN) ?: previous?.origin,
            userAgent = intent.getStringExtra(EXTRA_USER_AGENT) ?: previous?.userAgent,
            positionMs = previous?.positionMs ?: 0,
            durationMs = previous?.durationMs ?: 0,
        )
        if (!liveMirror) store.put(entry)
        request = entry
        mimeType = intent.getStringExtra(EXTRA_MIME)
        mimeResolved = mimeType != null || !needsProbe(url)
        hlsFallbackTried = false
        retryCount = 0
        resumePlayWhenReady = true
        resumePositionMs =
            if (liveMirror || intent.getBooleanExtra(EXTRA_START_OVER, false)) 0 else entry.resumePositionMs()

        findViewById<TextView>(R.id.title).text = entry.title
        findViewById<TextView>(R.id.subtitle).text = entry.host
        if (resumePositionMs > 0) {
            showMessage(getString(R.string.resuming, formatTime(resumePositionMs)), autoHideMs = 4_000)
        } else {
            messageView.visibility = View.GONE
        }
        if (started) startPlayer()
    }

    private fun startPlayer() {
        val req = request ?: return
        if (player != null) return

        val http = DefaultHttpDataSource.Factory()
            .setUserAgent(req.userAgent ?: DEFAULT_USER_AGENT)
            .setAllowCrossProtocolRedirects(true)
            .setConnectTimeoutMs(15_000)
            .setReadTimeoutMs(20_000)
            .setDefaultRequestProperties(req.requestHeaders())
        val mediaSources = DefaultMediaSourceFactory(DefaultDataSource.Factory(this, http))
            .setLoadErrorHandlingPolicy(DefaultLoadErrorHandlingPolicy(6))
        val renderers = DefaultRenderersFactory(this).setEnableDecoderFallback(true)
        val builder = ExoPlayer.Builder(this, renderers).setMediaSourceFactory(mediaSources)
        if (liveMirror) {
            // Ξεκινά με 1 δευτερόλεπτο buffer αντί για 2,5, ώστε η TV να είναι πιο κοντά στον υπολογιστή.
            builder.setLoadControl(DefaultLoadControl.Builder().setBufferDurationsMs(2_000, 8_000, 1_000, 1_000).build())
        }
        val p = builder.build()
        p.addListener(listener)
        playerView.player = p
        player = p

        if (mimeResolved) {
            prepare(p, req)
        } else {
            // Το URL δεν λέει τι είναι (π.χ. /stream/abc?token=..): ρωτάμε τον server.
            Thread {
                val probed = probeMimeType(req)
                runOnUiThread {
                    mimeType = probed
                    mimeResolved = true
                    if (player === p) prepare(p, req)
                }
            }.start()
        }
        handler.removeCallbacks(saveProgressTask)
        handler.postDelayed(saveProgressTask, SAVE_INTERVAL_MS)
    }

    private fun prepare(p: ExoPlayer, req: HistoryEntry) {
        val item = MediaItem.Builder()
            .setUri(req.url)
            .setMediaMetadata(MediaMetadata.Builder().setTitle(req.title).build())
            .apply { mimeType?.let { setMimeType(it) } }
            .build()
        if (resumePositionMs > 0) p.setMediaItem(item, resumePositionMs) else p.setMediaItem(item)
        p.playWhenReady = resumePlayWhenReady
        p.prepare()
    }

    private fun releasePlayer() {
        handler.removeCallbacks(saveProgressTask)
        handler.removeCallbacks(retryTask)
        retryPending = false
        val p = player ?: return
        savePosition()
        val ended = p.playbackState == Player.STATE_ENDED
        resumePositionMs = if (p.isCurrentMediaItemLive || ended) 0 else p.currentPosition.coerceAtLeast(0)
        resumePlayWhenReady = p.playWhenReady || ended
        p.removeListener(listener)
        p.release()
        player = null
        playerView.player = null
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    private fun savePosition() {
        val p = player ?: return
        val req = request ?: return
        if (liveMirror) return
        if (p.playbackState == Player.STATE_IDLE && p.duration == C.TIME_UNSET) return  // δεν φόρτωσε ακόμα
        if (p.isCurrentMediaItemLive) {
            store.updateProgress(req.url, 0, 0)
            return
        }
        val duration = p.duration.takeIf { it != C.TIME_UNSET } ?: 0
        val position = if (p.playbackState == Player.STATE_ENDED) duration else p.currentPosition
        store.updateProgress(req.url, position.coerceAtLeast(0), duration)
    }

    private val listener = object : Player.Listener {
        override fun onEvents(player: Player, events: Player.Events) {
            updateKeepScreenOn(player)
        }

        override fun onPlaybackStateChanged(state: Int) {
            when (state) {
                Player.STATE_READY -> {
                    if (retryCount > 0) messageView.visibility = View.GONE
                    retryCount = 0
                }
                Player.STATE_ENDED -> {
                    // Η μετάδοση σταμάτησε από τον υπολογιστή: πίσω στην αρχική οθόνη.
                    if (liveMirror) {
                        if (isTaskRoot) startActivity(Intent(this@PlayerActivity, MainActivity::class.java))
                        finish()
                        return
                    }
                    savePosition()
                    playerView.showController()
                }
                else -> Unit
            }
        }

        override fun onPlayerError(error: PlaybackException) {
            handleError(error)
        }
    }

    /** Οθόνη αναμμένη όσο παίζει ή φορτώνει (ή ξαναπροσπαθεί μετά από διακοπή). */
    private fun updateKeepScreenOn(p: Player) {
        val active = p.playWhenReady &&
            (p.playbackState == Player.STATE_BUFFERING || p.playbackState == Player.STATE_READY)
        if (active || retryPending) {
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        } else {
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }

    private fun handleError(error: PlaybackException) {
        val p = player ?: return
        val req = request ?: return
        val code = error.errorCode

        if (code == PlaybackException.ERROR_CODE_BEHIND_LIVE_WINDOW) {
            p.seekToDefaultPosition()
            p.prepare()
            return
        }
        // Άγνωστος τύπος που δεν αναγνωρίστηκε: πολλά playlists HLS κρύβονται πίσω από άσχετα URL.
        if (code in 3000..3999 && mimeType == null && !hlsFallbackTried) {
            hlsFallbackTried = true
            mimeType = MimeTypes.APPLICATION_M3U8
            prepare(p, req)
            return
        }

        val refused = code == PlaybackException.ERROR_CODE_IO_BAD_HTTP_STATUS ||
            code == PlaybackException.ERROR_CODE_IO_FILE_NOT_FOUND ||
            code == PlaybackException.ERROR_CODE_IO_NO_PERMISSION
        val network = code in 2000..2999
        val maxRetries = if (refused) 2 else MAX_NETWORK_RETRIES

        if (network && retryCount < maxRetries) {
            retryCount++
            showMessage(getString(R.string.retrying, retryCount))
            handler.removeCallbacks(retryTask)
            handler.postDelayed(retryTask, minOf(2_000L * retryCount, 10_000L))
            retryPending = true
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            return
        }

        showMessage(
            when {
                refused -> getString(R.string.error_link_expired)
                network -> getString(R.string.error_network)
                else -> getString(R.string.error_format, error.errorCodeName)
            }
        )
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    /** Ανάβει την οθόνη αν η TV ήταν σε αδράνεια όταν ήρθε το βίντεο. */
    private fun turnScreenOn() {
        if (Build.VERSION.SDK_INT >= 27) {
            setTurnScreenOn(true)
            setShowWhenLocked(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON or WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED)
        }
    }

    private fun showMessage(text: String, autoHideMs: Long = 0) {
        handler.removeCallbacks(hideMessageTask)
        messageView.text = text
        messageView.visibility = View.VISIBLE
        if (autoHideMs > 0) handler.postDelayed(hideMessageTask, autoHideMs)
    }

    // ---------- Τηλεχειριστήριο ----------

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        val p = player
        if (event.action == KeyEvent.ACTION_UP && event.keyCode == consumedKeyCode) {
            consumedKeyCode = KeyEvent.KEYCODE_UNKNOWN
            return true
        }
        if (event.action == KeyEvent.ACTION_DOWN) {
            val controllerVisible = playerView.isControllerFullyVisible
            val handled = when (event.keyCode) {
                KeyEvent.KEYCODE_BACK -> if (controllerVisible) {
                    playerView.hideController()
                    true
                } else {
                    false
                }
                // Με κρυφά χειριστήρια: αριστερά/δεξιά = γρήγορο πίσω/μπρος, OK = παύση.
                KeyEvent.KEYCODE_DPAD_LEFT -> !controllerVisible && p != null && seekBy(p, -SEEK_BACK_MS)
                KeyEvent.KEYCODE_DPAD_RIGHT -> !controllerVisible && p != null && seekBy(p, SEEK_FORWARD_MS)
                KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER ->
                    if (!controllerVisible && p != null) {
                        if (p.playbackState == Player.STATE_ENDED) p.seekTo(0)
                        p.playWhenReady = !p.playWhenReady || p.playbackState == Player.STATE_ENDED
                        playerView.showController()
                        true
                    } else {
                        false
                    }
                else -> false
            }
            if (handled) {
                consumedKeyCode = event.keyCode
                return true
            }
        }
        return playerView.dispatchKeyEvent(event) || super.dispatchKeyEvent(event)
    }

    private fun seekBy(p: Player, deltaMs: Long): Boolean {
        if (!p.isCurrentMediaItemSeekable) return false
        val duration = p.duration.takeIf { it != C.TIME_UNSET } ?: Long.MAX_VALUE
        p.seekTo((p.currentPosition + deltaMs).coerceIn(0, duration))
        playerView.showController()
        return true
    }

    @Deprecated("Το Android TV στέλνει ακόμα το Back εδώ")
    override fun onBackPressed() {
        // Αν η αναπαραγωγή ξεκίνησε από τον υπολογιστή, το Back πηγαίνει στο ιστορικό.
        if (isTaskRoot) startActivity(Intent(this, MainActivity::class.java))
        @Suppress("DEPRECATION")
        super.onBackPressed()
    }

    // ---------- Τύπος βίντεο ----------

    private fun needsProbe(url: String): Boolean {
        val uri = Uri.parse(url)
        if (uri.scheme !in listOf("http", "https")) return false
        if (Util.inferContentType(uri) != C.CONTENT_TYPE_OTHER) return false
        return !PROGRESSIVE_EXTENSIONS.containsMatchIn(uri.path ?: "")
    }

    private fun probeMimeType(req: HistoryEntry): String? = try {
        val conn = URL(req.url).openConnection() as HttpURLConnection
        conn.connectTimeout = 10_000
        conn.readTimeout = 10_000
        conn.setRequestProperty("User-Agent", req.userAgent ?: DEFAULT_USER_AGENT)
        req.requestHeaders().forEach { (k, v) -> conn.setRequestProperty(k, v) }
        val type = conn.contentType?.lowercase() ?: ""
        val head = conn.inputStream.use { stream ->
            val buffer = ByteArray(512)
            val n = stream.read(buffer)
            if (n > 0) String(buffer, 0, n, Charsets.UTF_8) else ""
        }
        conn.disconnect()
        when {
            "mpegurl" in type || head.trimStart('﻿', ' ', '\r', '\n', '\t').startsWith("#EXTM3U") ->
                MimeTypes.APPLICATION_M3U8
            "dash+xml" in type || "<MPD" in head -> MimeTypes.APPLICATION_MPD
            else -> null
        }
    } catch (e: Exception) {
        null
    }

    companion object {
        private var current: java.lang.ref.WeakReference<PlayerActivity>? = null

        /** Κλείνει την αναπαραγωγή (εντολή Stop από τον υπολογιστή). Στο main thread. */
        fun stopCurrent() {
            current?.get()?.finish()
        }

        /** Τι παίζει τώρα (για το TVmedia του υπολογιστή). Στο main thread. */
        fun snapshot(): org.json.JSONObject {
            val json = org.json.JSONObject()
            val activity = current?.get()
            val entry = activity?.request
            val player = activity?.player
            if (activity == null || activity.isFinishing || entry == null) return json.put("state", "idle")
            val state = when {
                player == null -> "paused"  // στο παρασκήνιο: ο player έχει αποδεσμευτεί
                player.playbackState == Player.STATE_BUFFERING -> "buffering"
                player.playbackState == Player.STATE_ENDED -> "ended"
                player.isPlaying -> "playing"
                else -> "paused"
            }
            val duration = player?.duration?.takeIf { it != C.TIME_UNSET && it > 0 } ?: entry.durationMs
            return json
                .put("state", state)
                .put("title", entry.title)
                .put("url", entry.url)
                .put("host", entry.host)
                .put("position", player?.currentPosition ?: entry.positionMs)
                .put("duration", duration)
                .put("live", activity.liveMirror || (player?.isCurrentMediaItemLive == true))
                .put("mirror", activity.liveMirror)
        }

        /** Εντολή από τον υπολογιστή: toggle / play / pause. Στο main thread. */
        fun control(action: String): Boolean {
            val player = current?.get()?.player ?: return false
            when (action) {
                "toggle" -> if (player.isPlaying) player.pause() else player.play()
                "play" -> player.play()
                "pause" -> player.pause()
                else -> return false
            }
            return true
        }

        const val EXTRA_URL = "url"
        const val EXTRA_TITLE = "title"
        const val EXTRA_REFERER = "referer"
        const val EXTRA_ORIGIN = "origin"
        const val EXTRA_USER_AGENT = "user_agent"
        const val EXTRA_MIME = "mime"
        const val EXTRA_START_OVER = "start_over"
        const val EXTRA_LIVE_MIRROR = "live_mirror"

        private const val SAVE_INTERVAL_MS = 10_000L
        private const val SEEK_BACK_MS = 10_000L
        private const val SEEK_FORWARD_MS = 30_000L
        private const val MAX_NETWORK_RETRIES = 12
        private const val DEFAULT_USER_AGENT =
            "Mozilla/5.0 (Linux; Android 10; Android TV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
        private val PROGRESSIVE_EXTENSIONS =
            Regex("\\.(mp4|m4v|mkv|webm|mov|avi|ts|m2ts|mp3|aac|flv|wmv|mpg|mpeg|3gp|vob)$", RegexOption.IGNORE_CASE)
    }
}
