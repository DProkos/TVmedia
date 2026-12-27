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
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.exoplayer.offline.Download
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.mediacodec.MediaCodecSelector
import androidx.media3.exoplayer.mediacodec.MediaCodecUtil
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.exoplayer.upstream.DefaultLoadErrorHandlingPolicy
import androidx.media3.ui.PlayerView
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale

/**
 * Αναπαραγωγή βίντεο. Την ανοίγει το TVmedia του υπολογιστή (μέσω ADB) ή η
 * αρχική οθόνη (ιστορικό).
 *
 * - Η οθόνη μένει αναμμένη όσο παίζει, ώστε η TV να μη μπαίνει σε αδράνεια.
 * - Αν πέσει η σύνδεση, ξαναπροσπαθεί μόνη της από το ίδιο σημείο.
 * - Η θέση αποθηκεύεται συνέχεια στο ιστορικό· αν η εφαρμογή κλείσει (Home,
 *   προφύλαξη οθόνης), συνεχίζει από εκεί που ήταν.
 * - Υπότιτλοι: όσους έστειλε ο υπολογιστής (και όσοι υπάρχουν μέσα στο βίντεο)·
 *   ανοίγει μόνη της η γλώσσα της TV, και το CC του τηλεχειριστηρίου τους ανάβει/σβήνει.
 */
@androidx.annotation.OptIn(UnstableApi::class)
class PlayerActivity : Activity() {
    private lateinit var playerView: PlayerView
    private lateinit var messageView: TextView
    private lateinit var titleBar: View
    private lateinit var subtitlesButton: TextView
    private lateinit var store: HistoryStore
    private val handler = Handler(Looper.getMainLooper())

    private var player: ExoPlayer? = null
    private var request: HistoryEntry? = null
    private var mimeType: String? = null
    private var mimeResolved = false
    private var hlsFallbackTried = false
    /** Κατεβασμένο στο κινητό: παίζει από εκεί (και χωρίς internet). */
    private var download: Download? = null
    private var resumePositionMs = 0L
    private var resumePlayWhenReady = true
    private var retryCount = 0
    private var started = false
    /** Live μετάδοση καρτέλας: χωρίς ιστορικό/συνέχεια, με μικρό buffer για λίγη καθυστέρηση. */
    private var liveMirror = false
    private var consumedKeyCode = KeyEvent.KEYCODE_UNKNOWN
    /** Κανάλι της λίστας (ο αριθμός του, 0 = όχι κανάλι) και η κατηγορία από την οποία άνοιξε. */
    private var channelNumber = 0
    private var channelCategory: String? = null
    private var digits = ""
    private val digitsTask = Runnable { goToTypedChannel() }
    /** Ο υπότιτλος που μόλις στάλθηκε: ανοίγει αυτός, όποια γλώσσα κι αν είναι. */
    private var pendingSubtitle: String? = null
    /** Αίτημα αυτόματου συγχρονισμού προς τον υπολογιστή (0 = κανένα)· τον παίρνει από το /status. */
    private var resyncRequest = 0L
    private val resyncTimeoutTask = Runnable {
        if (resyncRequest != 0L) {
            resyncRequest = 0L
            showMessage(getString(R.string.resync_no_reply), autoHideMs = 6_000)
        }
    }

    private val saveProgressTask = object : Runnable {
        override fun run() {
            savePosition()
            handler.postDelayed(this, SAVE_INTERVAL_MS)
        }
    }
    /**
     * Κάποιοι hardware decoders (π.χ. MiTV) παγώνουν την εικόνα σε ορισμένα streams ενώ ο
     * ήχος συνεχίζει. Το βλέπουμε από τα καρέ που δεν προχωρούν και ξαναξεκινάμε από το
     * ίδιο σημείο με τον software decoder του Android.
     */
    private var softwareVideo = false
    private var watchFrames = -1
    private var watchPositionMs = 0L
    private var frozenChecks = 0
    private val codecSelector = MediaCodecSelector { mime, secure, tunneling ->
        val list = MediaCodecUtil.getDecoderInfos(mime, secure, tunneling)
        if (softwareVideo && MimeTypes.isVideo(mime)) list.sortedBy { if (it.softwareOnly) 0 else 1 } else list
    }
    private val frameWatchTask = object : Runnable {
        override fun run() {
            checkFrozenVideo()
            handler.postDelayed(this, FRAME_WATCH_MS)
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
        subtitlesButton = findViewById(R.id.subtitles_button)
        subtitlesButton.isSelected = true
        subtitlesButton.setOnClickListener { showSubtitlesMenu() }
        if (Device.isTouch(this)) {
            findViewById<View>(R.id.back_button).apply {
                visibility = View.VISIBLE
                @Suppress("DEPRECATION")
                setOnClickListener { onBackPressed() }
            }
            findViewById<View>(R.id.cast_button).apply {
                visibility = View.VISIBLE
                setOnClickListener { castToTv() }
            }
            // Λιγότερο περιθώριο στην κορυφή για μικρές οθόνες.
            val d = resources.displayMetrics.density
            titleBar.setPadding((24 * d).toInt(), (12 * d).toInt(), (24 * d).toInt(), (32 * d).toInt())
        }
        playerView.setControllerVisibilityListener(
            PlayerView.ControllerVisibilityListener { visibility ->
                titleBar.visibility = visibility
                if (visibility != View.VISIBLE && subtitlesButton.hasFocus()) playerView.requestFocus()
            }
        )
        playerView.requestFocus()
        if (Device.isTouch(this)) hideSystemBars()
        current = java.lang.ref.WeakReference(this)
        ReceiverService.start(this)
        handleIntent(intent)
    }

    override fun onDestroy() {
        if (current?.get() === this) current = null
        super.onDestroy()
    }

    /** Κινητό/tablet: όλη η οθόνη για το βίντεο (οι μπάρες εμφανίζονται με σύρσιμο από την άκρη). */
    @Suppress("DEPRECATION")
    private fun hideSystemBars() {
        window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY or
            View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or
            View.SYSTEM_UI_FLAG_LAYOUT_STABLE or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION or
            View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus && Device.isTouch(this)) hideSystemBars()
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
        pendingSubtitle = null
        endSyncMode(save = false)
        cancelResync()
        liveMirror = intent.getBooleanExtra(EXTRA_LIVE_MIRROR, false)
        val isChannel = intent.getIntExtra(EXTRA_CHANNEL, 0) > 0
        // Στη μετάδοση καρτέλας και στα κανάλια τα controls δεν χρειάζονται (εμφανίζονται με το OK)·
        // στα κανάλια έτσι τα ▲▼ αλλάζουν αμέσως κανάλι.
        playerView.controllerAutoShow = !liveMirror && !isChannel
        if (liveMirror || isChannel) playerView.hideController()
        channelNumber = intent.getIntExtra(EXTRA_CHANNEL, 0)
        channelCategory = intent.getStringExtra(EXTRA_CHANNEL_CATEGORY)
        // Κανάλια και μετάδοση καρτέλας δεν μπαίνουν στο ιστορικό (είναι live).
        val noHistory = liveMirror || channelNumber > 0
        if (channelNumber > 0) ChannelStore.lastChannel = channelNumber
        val previous = if (noHistory) null else store.find(url)
        val entry = HistoryEntry(
            url = url,
            title = intent.getStringExtra(EXTRA_TITLE)?.takeIf { it.isNotBlank() }
                ?: previous?.title ?: titleFromUrl(url),
            referer = intent.getStringExtra(EXTRA_REFERER) ?: previous?.referer,
            origin = intent.getStringExtra(EXTRA_ORIGIN) ?: previous?.origin,
            userAgent = intent.getStringExtra(EXTRA_USER_AGENT) ?: previous?.userAgent,
            subtitles = intent.getStringExtra(EXTRA_SUBTITLES)?.let { SubtitleTrack.listFromJson(it) }
                ?: previous?.subtitles ?: emptyList(),
            subtitleOffsetMs = previous?.subtitleOffsetMs ?: 0,
            positionMs = previous?.positionMs ?: 0,
            durationMs = previous?.durationMs ?: 0,
        )
        if (!noHistory) store.put(entry)
        request = entry
        mimeType = intent.getStringExtra(EXTRA_MIME)
        download = if (noHistory || Device.isTv(this)) null
            else Downloads.completed(this, intent.getStringExtra(EXTRA_LIBRARY_ID), url)
        mimeResolved = download != null || mimeType != null || !needsProbe(url)
        hlsFallbackTried = false
        softwareVideo = false
        retryCount = 0
        resumePlayWhenReady = true
        val sentPosition = intent.getLongExtra(EXTRA_POSITION, 0)
        resumePositionMs = when {
            sentPosition > 0 -> sentPosition
            noHistory || intent.getBooleanExtra(EXTRA_START_OVER, false) -> 0
            else -> entry.resumePositionMs()
        }

        findViewById<TextView>(R.id.title).text =
            if (channelNumber > 0) "$channelNumber  ${entry.title}" else entry.title
        findViewById<TextView>(R.id.subtitle).text =
            if (channelNumber > 0) categoryLabel(channelCategory) else entry.host
        // Το κουμπί υποτίτλων: όχι σε κανάλια και μετάδοση καρτέλας.
        subtitlesButton.visibility = if (noHistory) View.GONE else View.VISIBLE
        if (channelNumber > 0) {
            showMessage(getString(R.string.channel_banner, channelNumber, entry.title), autoHideMs = 3_000)
        } else if (resumePositionMs > 0) {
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
        // Τα αρχεία υποτίτλων περνούν από τη ρύθμιση συγχρονισμού (βλ. SubtitleShift).
        val network = DefaultDataSource.Factory(this, http)
        // Κινητό/tablet: ό,τι έχει κατέβει διαβάζεται από τη συσκευή (χωρίς να γράφει εδώ ό,τι απλώς παίζει).
        val upstream = if (Device.isTouch(this)) {
            CacheDataSource.Factory()
                .setCache(Downloads.cache(this))
                .setUpstreamDataSourceFactory(network)
                .setCacheWriteDataSinkFactory(null)
        } else {
            network
        }
        val dataSources = SubtitleShiftDataSource.Factory(
            upstream,
            isSubtitle = { uri -> request?.subtitles?.any { it.url == uri.toString() } == true },
            offsetMs = { request?.subtitleOffsetMs ?: 0 },
        )
        val mediaSources = DefaultMediaSourceFactory(dataSources)
            .setLoadErrorHandlingPolicy(DefaultLoadErrorHandlingPolicy(6))
        val renderers = DefaultRenderersFactory(this).setEnableDecoderFallback(true)
            .setMediaCodecSelector(codecSelector)
        val builder = ExoPlayer.Builder(this, renderers).setMediaSourceFactory(mediaSources)
        if (liveMirror) {
            // Ξεκινά με 1 δευτερόλεπτο buffer αντί για 2,5, ώστε η TV να είναι πιο κοντά στον υπολογιστή.
            builder.setLoadControl(DefaultLoadControl.Builder().setBufferDurationsMs(2_000, 8_000, 1_000, 1_000).build())
        }
        val p = builder.build()
        // Υπότιτλοι στη γλώσσα της TV (αλλιώς ελληνικά/αγγλικά), όταν υπάρχουν.
        val languages = listOf(Locale.getDefault().language, "el", "en").distinct()
        p.trackSelectionParameters = p.trackSelectionParameters.buildUpon()
            .setPreferredTextLanguages(*languages.toTypedArray())
            .build()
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
        watchFrames = -1
        frozenChecks = 0
        handler.removeCallbacks(frameWatchTask)
        handler.postDelayed(frameWatchTask, FRAME_WATCH_MS)
    }

    private fun checkFrozenVideo() {
        val p = player ?: return
        if (softwareVideo || liveMirror || p.videoFormat == null) return
        val frames = p.videoDecoderCounters?.renderedOutputBufferCount ?: return
        val position = p.currentPosition
        val frozen = frames == watchFrames && p.playWhenReady && (
            (p.playbackState == Player.STATE_READY && position - watchPositionMs >= 1_500) ||
                (p.playbackState == Player.STATE_BUFFERING && p.totalBufferedDuration > 5_000))
        frozenChecks = if (frozen) frozenChecks + 1 else 0
        watchFrames = frames
        watchPositionMs = position
        if (frozenChecks >= 3) {
            softwareVideo = true
            releasePlayer()
            startPlayer()
        }
    }

    private fun prepare(p: ExoPlayer, req: HistoryEntry) {
        // Κατεβασμένο: η λήψη ξέρει την ποιότητα που κατέβηκε (για HLS) και το αρχικό link.
        val base = download?.request?.toMediaItem()?.buildUpon()
            ?: MediaItem.Builder().setUri(req.url).apply { mimeType?.let { setMimeType(it) } }
        val item = base
            .setMediaMetadata(MediaMetadata.Builder().setTitle(req.title).build())
            .setSubtitleConfigurations(subtitleConfigurations(req.subtitles))
            .build()
        if (resumePositionMs > 0) p.setMediaItem(item, resumePositionMs) else p.setMediaItem(item)
        p.playWhenReady = resumePlayWhenReady
        p.prepare()
    }

    /** Ο υπότιτλος στη γλώσσα της TV ανοίγει μόνος του· αν δεν υπάρχει, ο πρώτος. */
    private fun subtitleConfigurations(list: List<SubtitleTrack>): List<MediaItem.SubtitleConfiguration> {
        if (list.isEmpty()) return emptyList()
        val tvLanguage = Locale.getDefault().language
        val preferred = list.indexOfFirst { it.url == pendingSubtitle }.takeIf { it >= 0 }
            ?: list.indexOfFirst { it.lang == tvLanguage }.takeIf { it >= 0 }
            ?: list.indexOfFirst { it.lang == "el" }.takeIf { it >= 0 } ?: 0
        return list.mapIndexed { index, track ->
            MediaItem.SubtitleConfiguration.Builder(Uri.parse(track.url))
                .setMimeType(subtitleMimeType(track.url))
                .setLanguage(track.lang)
                .setLabel(track.label ?: track.lang)
                .setId("tvmedia-sub-$index")
                .setSelectionFlags(if (index == preferred) C.SELECTION_FLAG_DEFAULT else 0)
                .build()
        }
    }

    private fun subtitleMimeType(url: String): String {
        val path = (Uri.parse(url).path ?: "").lowercase()
        return when {
            path.endsWith(".srt") -> MimeTypes.APPLICATION_SUBRIP
            path.endsWith(".ass") || path.endsWith(".ssa") -> MimeTypes.TEXT_SSA
            path.endsWith(".ttml") || path.endsWith(".dfxp") || path.endsWith(".xml") -> MimeTypes.APPLICATION_TTML
            else -> MimeTypes.TEXT_VTT  // .vtt, και όσα βρήκε η επέκταση χωρίς κατάληξη ("WEBVTT")
        }
    }

    /** Νέος υπότιτλος στο βίντεο που παίζει: συνεχίζει από το ίδιο σημείο και τον ανοίγει. */
    private fun addSubtitleTrack(track: SubtitleTrack, replaceUrl: String = ""): Boolean {
        val req = request ?: return false
        if (liveMirror || channelNumber > 0) return false
        val subtitles = (req.subtitles.filter { it.url != track.url && it.url != replaceUrl } + track).takeLast(20)
        val updated = req.copy(subtitles = subtitles, subtitleOffsetMs = 0)
        request = updated
        store.put(updated.copy(positionMs = store.find(req.url)?.positionMs ?: req.positionMs))
        val p = player
        if (p != null && mimeResolved) {
            resumePositionMs = if (p.isCurrentMediaItemLive) 0 else p.currentPosition.coerceAtLeast(0)
            resumePlayWhenReady = p.playWhenReady
            pendingSubtitle = track.url
            // Ανοίγει ο υπότιτλος που στάλθηκε, ακόμα κι αν είναι σε άλλη γλώσσα από της TV.
            val languages = listOfNotNull(track.lang, Locale.getDefault().language, "el", "en").distinct()
            p.trackSelectionParameters = p.trackSelectionParameters.buildUpon()
                .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, false)
                .setPreferredTextLanguages(*(if (track.lang == null) emptyList() else languages).toTypedArray())
                .setSelectUndeterminedTextLanguage(track.lang == null)
                .build()
            prepare(p, updated)
        }
        val name = track.label ?: track.lang ?: ""
        val replaced = (replaceUrl.isNotEmpty() && req.subtitles.any { it.url == replaceUrl }) || resyncRequest != 0L
        cancelResync()
        showMessage(getString(if (replaced) R.string.subtitle_synced else R.string.subtitle_added, name), autoHideMs = 3_000)
        return true
    }

    // ---------- Συγχρονισμός υποτίτλων ----------
    // Μενού (ή ▲ με κρυφά χειριστήρια): ◀ ▶ ±0,25″, ▲ ▼ ±1″, OK/Πίσω τέλος. Κάθε αλλαγή
    // ξαναφορτώνει τους υπότιτλους από το ίδιο σημείο (λίγο μετά την τελευταία πίεση).

    private var syncMode = false
    private var offsetPending = false
    private val applyOffsetTask = Runnable {
        offsetPending = false
        reloadAtCurrentPosition()
    }
    private val endSyncTask = Runnable { endSyncMode(save = true) }

    private fun hasSubtitles(p: Player) =
        request?.subtitles?.isNotEmpty() == true || p.currentTracks.groups.any { it.type == C.TRACK_TYPE_TEXT }

    private fun startSyncMode(p: ExoPlayer): Boolean {
        if (request?.subtitles.isNullOrEmpty()) {
            showMessage(getString(if (hasSubtitles(p)) R.string.subtitle_sync_external_only else R.string.subtitles_none), autoHideMs = 3_000)
            return true
        }
        syncMode = true
        playerView.hideController()
        showSyncMessage()
        return true
    }

    private fun changeOffset(deltaMs: Long) {
        val req = request ?: return
        request = req.copy(subtitleOffsetMs = (req.subtitleOffsetMs + deltaMs).coerceIn(-600_000, 600_000))
        showSyncMessage()
        handler.removeCallbacks(applyOffsetTask)
        handler.postDelayed(applyOffsetTask, 700)
        offsetPending = true
    }

    private fun showSyncMessage() {
        val offset = request?.subtitleOffsetMs ?: 0
        val value = (if (offset > 0) "+" else if (offset < 0) "−" else "") +
            String.format(Locale.getDefault(), "%.2f″", kotlin.math.abs(offset) / 1000.0)
        showMessage(getString(R.string.subtitle_sync, value))
        handler.removeCallbacks(endSyncTask)
        handler.postDelayed(endSyncTask, 10_000)
    }

    private fun endSyncMode(save: Boolean) {
        if (!syncMode) return
        syncMode = false
        handler.removeCallbacks(endSyncTask)
        if (offsetPending) {
            handler.removeCallbacks(applyOffsetTask)
            offsetPending = false
            reloadAtCurrentPosition()
        }
        val req = request ?: return
        if (save) store.updateSubtitleOffset(req.url, req.subtitleOffsetMs)
        messageView.visibility = View.GONE
    }

    private fun reloadAtCurrentPosition() {
        val p = player ?: return
        val req = request ?: return
        if (!mimeResolved) return
        resumePositionMs = if (p.isCurrentMediaItemLive) 0 else p.currentPosition.coerceAtLeast(0)
        resumePlayWhenReady = p.playWhenReady
        store.updateSubtitleOffset(req.url, req.subtitleOffsetMs)
        prepare(p, req)
    }

    // ---------- Μενού υποτίτλων ----------
    // Κουμπί «Υπότιτλοι» (πάνω δεξιά, μαζί με τα χειριστήρια) ή πλήκτρο Μενού.

    private fun showSubtitlesMenu(): Boolean {
        val p = player ?: return false
        if (liveMirror || channelNumber > 0) return false
        endSyncMode(save = true)
        val disabled = C.TRACK_TYPE_TEXT in p.trackSelectionParameters.disabledTrackTypes
        val items = arrayOf(
            getString(R.string.resync_auto),
            getString(R.string.resync_manual),
            getString(if (disabled) R.string.subtitles_turn_on else R.string.subtitles_turn_off),
        )
        android.app.AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle(R.string.subtitles_button)
            .setItems(items) { _, which ->
                val current = player ?: return@setItems
                when (which) {
                    0 -> requestResync()
                    1 -> startSyncMode(current)
                    2 -> toggleSubtitles(current)
                }
            }
            .show()
        return true
    }

    /** Ο εξωτερικός υπότιτλος που φαίνεται τώρα (ή αυτός που θα άνοιγε). */
    private fun currentSubtitle(): SubtitleTrack? {
        val list = request?.subtitles.orEmpty()
        if (list.isEmpty()) return null
        val p = player
        if (p != null) {
            for (group in p.currentTracks.groups) {
                if (group.type != C.TRACK_TYPE_TEXT) continue
                for (i in 0 until group.length) {
                    if (!group.isTrackSelected(i)) continue
                    val id = group.getTrackFormat(i).id ?: continue
                    val index = Regex("tvmedia-sub-(\\d+)").find(id)?.groupValues?.get(1)?.toIntOrNull()
                    if (index != null && index in list.indices) return list[index]
                }
            }
        }
        list.firstOrNull { it.url == pendingSubtitle }?.let { return it }
        val tvLanguage = Locale.getDefault().language
        return list.firstOrNull { it.lang == tvLanguage } ?: list.firstOrNull { it.lang == "el" } ?: list.first()
    }

    /** Αυτόματος συγχρονισμός με τον ήχο: τον κάνει το TVmedia του υπολογιστή (που έχει το αρχείο). */
    private fun requestResync() {
        val req = request ?: return
        if (req.subtitles.isEmpty()) {
            showMessage(getString(R.string.subtitles_none), autoHideMs = 3_000)
            return
        }
        if (!req.url.contains("/media/")) {  // δεν είναι αρχείο του υπολογιστή
            showMessage(getString(R.string.resync_not_local), autoHideMs = 5_000)
            return
        }
        resyncRequest = System.currentTimeMillis()
        playerView.hideController()
        showMessage(getString(R.string.resync_running))
        handler.removeCallbacks(resyncTimeoutTask)
        handler.postDelayed(resyncTimeoutTask, RESYNC_TIMEOUT_MS)
    }

    private fun cancelResync() {
        resyncRequest = 0L
        handler.removeCallbacks(resyncTimeoutTask)
    }

    /** Απάντηση του υπολογιστή όταν ο συγχρονισμός δεν έγινε. */
    private fun resyncFailed(code: String) {
        if (resyncRequest == 0L) return
        cancelResync()
        val text = when (code) {
            "not_local" -> R.string.resync_not_local
            "no_ffmpeg" -> R.string.resync_no_ffmpeg
            "no_subtitles" -> R.string.resync_no_subtitles
            "unsure" -> R.string.resync_unsure
            else -> R.string.resync_failed
        }
        showMessage(getString(text), autoHideMs = 6_000)
    }

    /** Κουμπί CC: ανάβει/σβήνει τους υπότιτλους. */
    private fun toggleSubtitles(p: ExoPlayer): Boolean {
        val hasText = p.currentTracks.groups.any { it.type == C.TRACK_TYPE_TEXT }
        if (!hasText) {
            showMessage(getString(R.string.subtitles_none), autoHideMs = 2_500)
            return true
        }
        val disabled = C.TRACK_TYPE_TEXT in p.trackSelectionParameters.disabledTrackTypes
        p.trackSelectionParameters = p.trackSelectionParameters.buildUpon()
            .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, !disabled)
            .build()
        showMessage(getString(if (disabled) R.string.subtitles_on else R.string.subtitles_off), autoHideMs = 2_500)
        return true
    }

    private fun releasePlayer() {
        handler.removeCallbacks(saveProgressTask)
        handler.removeCallbacks(frameWatchTask)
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
        if (liveMirror || channelNumber > 0) return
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
        if (syncMode && p != null) {
            if (event.action == KeyEvent.ACTION_DOWN) {
                when (event.keyCode) {
                    KeyEvent.KEYCODE_DPAD_LEFT -> changeOffset(-250)
                    KeyEvent.KEYCODE_DPAD_RIGHT -> changeOffset(250)
                    KeyEvent.KEYCODE_DPAD_UP -> changeOffset(1_000)
                    KeyEvent.KEYCODE_DPAD_DOWN -> changeOffset(-1_000)
                    KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_BACK,
                    KeyEvent.KEYCODE_MENU, KeyEvent.KEYCODE_CAPTIONS -> endSyncMode(save = true)
                    else -> return super.dispatchKeyEvent(event)
                }
            }
            return true
        }
        if (event.action == KeyEvent.ACTION_DOWN) {
            val controllerVisible = playerView.isControllerFullyVisible
            val handled = when (event.keyCode) {
                // TV: το πρώτο Back κρύβει τα χειριστήρια· σε κινητό βγαίνει κατευθείαν.
                KeyEvent.KEYCODE_BACK -> if (controllerVisible && Device.isTv(this)) {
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
                KeyEvent.KEYCODE_CHANNEL_UP, KeyEvent.KEYCODE_PAGE_UP -> zap(1)
                KeyEvent.KEYCODE_CHANNEL_DOWN, KeyEvent.KEYCODE_PAGE_DOWN -> zap(-1)
                in KeyEvent.KEYCODE_0..KeyEvent.KEYCODE_9 -> typeDigit(event.keyCode - KeyEvent.KEYCODE_0)
                in KeyEvent.KEYCODE_NUMPAD_0..KeyEvent.KEYCODE_NUMPAD_9 -> typeDigit(event.keyCode - KeyEvent.KEYCODE_NUMPAD_0)
                KeyEvent.KEYCODE_CAPTIONS -> p != null && toggleSubtitles(p)
                KeyEvent.KEYCODE_MENU -> p != null && !liveMirror && showSubtitlesMenu()
                // Σε κανάλι: ▲▼ (με κρυφά χειριστήρια) αλλάζουν κανάλι.
                KeyEvent.KEYCODE_DPAD_UP -> !controllerVisible && (if (channelNumber > 0) zap(1) else
                    p != null && !liveMirror && request?.subtitles?.isNotEmpty() == true && startSyncMode(p))
                KeyEvent.KEYCODE_DPAD_DOWN -> !controllerVisible && channelNumber > 0 && zap(-1)
                else -> false
            }
            if (handled) {
                consumedKeyCode = event.keyCode
                return true
            }
        }
        return playerView.dispatchKeyEvent(event) || super.dispatchKeyEvent(event)
    }

    // ---------- Κανάλια ----------

    private fun categoryLabel(category: String?) = when (category) {
        ChannelCatalog.FAVORITES -> getString(R.string.channels_favorites)
        null, ChannelCatalog.ALL -> getString(R.string.channels_all)
        else -> category
    }

    /** Επόμενο/προηγούμενο κανάλι της κατηγορίας από την οποία άνοιξε. */
    private fun zap(delta: Int): Boolean {
        if (channelNumber <= 0) return false
        val catalog = ChannelStore.get(this)
        val list = catalog.inCategory(channelCategory).ifEmpty { catalog.channels }
        if (list.isEmpty()) return false
        val index = list.indexOfFirst { it.n == channelNumber }
        val next = list[((if (index < 0) 0 else index + delta) % list.size + list.size) % list.size]
        playChannel(next, channelCategory)
        return true
    }

    /** Αριθμοί: πας κατευθείαν στο κανάλι (λίγο μετά το τελευταίο ψηφίο). */
    private fun typeDigit(digit: Int): Boolean {
        if (ChannelStore.get(this).channels.isEmpty()) return false
        if (digits.length >= 4) digits = ""
        digits += digit
        showMessage(getString(R.string.channel_typing, digits))
        handler.removeCallbacks(digitsTask)
        handler.postDelayed(digitsTask, 1_500)
        return true
    }

    private fun goToTypedChannel() {
        val n = digits.toIntOrNull() ?: 0
        digits = ""
        val catalog = ChannelStore.get(this)
        val channel = catalog.byNumber(n)
        if (channel == null) {
            showMessage(getString(R.string.channel_missing, n), autoHideMs = 2_500)
            return
        }
        val keep = channelCategory.takeIf { cat -> catalog.inCategory(cat).any { it.n == n } }
        playChannel(channel, keep)
    }

    private fun playChannel(channel: Channel, category: String?) {
        val next = channelIntent(this, channel, category)
        setIntent(next)
        handleIntent(next)
    }

    private fun seekBy(p: Player, deltaMs: Long): Boolean {
        if (!p.isCurrentMediaItemSeekable) return false
        val duration = p.duration.takeIf { it != C.TIME_UNSET } ?: Long.MAX_VALUE
        p.seekTo((p.currentPosition + deltaMs).coerceIn(0, duration))
        playerView.showController()
        return true
    }

    /** Κινητό/tablet: στέλνει ό,τι παίζει σε TV, από το ίδιο σημείο, και σταματά εδώ. */
    private fun castToTv() {
        val req = request ?: return
        val p = player
        val live = p?.isCurrentMediaItemLive == true || channelNumber > 0
        val media = Cast.Media(
            url = req.url,
            title = req.title,
            referer = req.referer,
            origin = req.origin,
            userAgent = req.userAgent,
            mime = mimeType,
            subtitles = req.subtitles,
            positionMs = if (live || p == null) 0 else p.currentPosition.coerceAtLeast(0),
            isLive = live,
        )
        Cast.showPicker(this, media) { target ->
            player?.pause()
            showMessage(getString(R.string.cast_sent, target.name), autoHideMs = 6_000)
        }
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
                .apply {
                    activity.currentSubtitle()?.let { sub ->
                        put("subtitle", sub.url)
                        putOpt("subtitle_lang", sub.lang)
                    }
                    if (activity.resyncRequest != 0L) put("resync", activity.resyncRequest)
                }
        }

        /** Μήνυμα από τον υπολογιστή για το αίτημα συγχρονισμού. Στο main thread. */
        fun resyncResult(code: String): Boolean {
            val activity = current?.get() ?: return false
            if (activity.isFinishing) return false
            activity.resyncFailed(code)
            return true
        }

        /** Υπότιτλος από τον υπολογιστή για το βίντεο που παίζει. Στο main thread. */
        fun addSubtitle(track: SubtitleTrack, replaceUrl: String = ""): Boolean {
            val activity = current?.get() ?: return false
            if (activity.isFinishing) return false
            return activity.addSubtitleTrack(track, replaceUrl)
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
        /** Το id της ταινίας στο video club (για να βρει την κατεβασμένη, κι αν άλλαξε το link). */
        const val EXTRA_LIBRARY_ID = "library_id"
        const val EXTRA_TITLE = "title"
        const val EXTRA_REFERER = "referer"
        const val EXTRA_ORIGIN = "origin"
        const val EXTRA_USER_AGENT = "user_agent"
        const val EXTRA_MIME = "mime"
        const val EXTRA_START_OVER = "start_over"
        private const val FRAME_WATCH_MS = 2_000L
        /** Από πού να ξεκινήσει (ms), π.χ. όταν το στέλνει κινητό που το έβλεπε ήδη. */
        const val EXTRA_POSITION = "position_ms"
        const val EXTRA_LIVE_MIRROR = "live_mirror"
        const val EXTRA_SUBTITLES = "subtitles"
        const val EXTRA_CHANNEL = "channel"
        const val EXTRA_CHANNEL_CATEGORY = "channel_category"

        /** Άνοιγμα καναλιού της λίστας (από την αρχική οθόνη ή με αλλαγή καναλιού). */
        fun channelIntent(context: android.content.Context, channel: Channel, category: String?): Intent =
            Intent(context, PlayerActivity::class.java)
                .putExtra(EXTRA_URL, channel.url)
                .putExtra(EXTRA_TITLE, channel.name)
                .putExtra(EXTRA_CHANNEL, channel.n)
                .putExtra(EXTRA_CHANNEL_CATEGORY, category)
                .apply {
                    channel.userAgent?.let { putExtra(EXTRA_USER_AGENT, it) }
                    channel.referer?.let { putExtra(EXTRA_REFERER, it) }
                }

        private const val SAVE_INTERVAL_MS = 10_000L
        private const val RESYNC_TIMEOUT_MS = 120_000L
        private const val SEEK_BACK_MS = 10_000L
        private const val SEEK_FORWARD_MS = 30_000L
        private const val MAX_NETWORK_RETRIES = 12
        const val DEFAULT_USER_AGENT =
            "Mozilla/5.0 (Linux; Android 10; Android TV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
        private val PROGRESSIVE_EXTENSIONS =
            Regex("\\.(mp4|m4v|mkv|webm|mov|avi|ts|m2ts|mp3|aac|flv|wmv|mpg|mpeg|3gp|vob)$", RegexOption.IGNORE_CASE)
    }
}
