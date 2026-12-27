package com.dprokos.tvmedia

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketTimeoutException
import kotlin.concurrent.thread

/**
 * Δέχεται βίντεο από το TVmedia του υπολογιστή χωρίς ADB: ένας μικρός HTTP server
 * στο τοπικό δίκτυο (θύρα [PORT]).
 *
 *   GET  /info  → {"app":"tvmedia","name":..., "version":...}
 *   POST /play  ← {"url", "title", "referer", "origin", "user_agent", "mime", "live_mirror", "start_over",
 *                  "subtitles": [{"url", "lang", "label"}]}
 *   POST /subtitle ← {"url", "lang", "label", "replace"?}: υπότιτλος στο βίντεο που παίζει ήδη
 *                  ("replace": το URL ενός υποτίτλου που αντικαθίσταται, π.χ. από τη συγχρονισμένη του εκδοχή)
 *   POST /stop  → κλείνει την αναπαραγωγή
 *   POST /channels ← {"version", "categories": [...], "channels": [{"n", "name", "url", "category", "logo",
 *                  "fav", "user_agent", "referer"}]}: η λίστα καναλιών (την κρατάει η TV)
 *   POST /library ← {"version", "items": [{"id", "type": "movie"|"episode", "title", "year", "overview", "poster",
 *                  "backdrop", "rating", "genres", "added", "url", "subtitles", "series", "series_id", "season",
 *                  "episode", "episode_title", "still"}]}: το video club (τα αρχεία είναι στον υπολογιστή)
 *   (στο /play, "channel": n = ο αριθμός του καναλιού, για αλλαγή καναλιού με το τηλεχειριστήριο)
 *
 * Δέχεται μόνο συνδέσεις από το τοπικό δίκτυο. Τρέχει ως foreground service ώστε
 * να μην το κλείνει το σύστημα· ξεκινά με την TV (BootReceiver) και με την εφαρμογή.
 */
class ReceiverService : Service() {
    private var server: ServerSocket? = null
    private val main = Handler(Looper.getMainLooper())

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        // Σε κινητό/tablet τρέχει μόνο όσο η εφαρμογή είναι ανοιχτή (βλ. TVmediaApp): χωρίς ειδοποίηση.
        if (Device.isTv(this)) goForeground()
        thread(name = "tvmedia-receiver", isDaemon = true) { serve() }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int =
        if (Device.isTv(this)) START_STICKY else START_NOT_STICKY

    override fun onDestroy() {
        runCatching { server?.close() }
        server = null
        super.onDestroy()
    }

    private fun goForeground() {
        val builder = if (Build.VERSION.SDK_INT >= 26) {
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, getString(R.string.receiver_channel), NotificationManager.IMPORTANCE_MIN)
            )
            Notification.Builder(this, CHANNEL)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this).setPriority(Notification.PRIORITY_MIN)
        }
        val notification = builder
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(getString(R.string.receiver_running))
            .setOngoing(true)
            .build()
        startForeground(NOTIFICATION_ID, notification)
    }

    private fun serve() {
        var attempt = 0
        while (server == null && attempt++ < 30) {
            try {
                server = ServerSocket(PORT).apply { reuseAddress = true }
            } catch (e: Exception) {
                Log.w(TAG, "Port $PORT busy, retrying", e)
                Thread.sleep(2000)
            }
        }
        val socket = server ?: return
        while (!socket.isClosed) {
            val client = try {
                socket.accept()
            } catch (e: Exception) {
                break
            }
            thread(isDaemon = true) { handle(client) }
        }
    }

    private fun handle(client: Socket) {
        client.use {
            try {
                if (!isLocal(client.inetAddress)) return
                client.soTimeout = 10_000
                val input = BufferedInputStream(client.getInputStream())
                val requestLine = readLine(input) ?: return
                val parts = requestLine.split(" ")
                if (parts.size < 2) return
                val method = parts[0]
                val path = parts[1].substringBefore("?")
                var length = 0
                while (true) {
                    val line = readLine(input) ?: return
                    if (line.isEmpty()) break
                    if (line.startsWith("content-length:", ignoreCase = true)) {
                        length = line.substringAfter(":").trim().toIntOrNull() ?: 0
                    }
                }
                val limit = if (path == "/channels" || path == "/library") MAX_CHANNELS_BODY else MAX_BODY
                if (length !in 0..limit) return reply(client.getOutputStream(), 413, error("too large"))
                val body = ByteArray(length)
                var read = 0
                while (read < length) {
                    val n = input.read(body, read, length - read)
                    if (n < 0) break
                    read += n
                }
                val out = client.getOutputStream()
                when {
                    method == "GET" && path == "/info" -> reply(out, 200, info())
                    method == "GET" && path == "/status" ->
                        reply(out, 200, onMain { PlayerActivity.snapshot() } ?: error("timeout"))
                    method == "POST" && path == "/control" -> {
                        val action = runCatching { JSONObject(String(body, Charsets.UTF_8)).optString("action") }
                            .getOrDefault("")
                        val ok = onMain { PlayerActivity.control(action) } == true
                        reply(out, if (ok) 200 else 409, JSONObject().put("ok", ok))
                    }
                    method == "POST" && path == "/play" -> play(String(body, Charsets.UTF_8)).let { (status, json) -> reply(out, status, json) }
                    method == "POST" && path == "/subtitle" -> {
                        val text = String(body, Charsets.UTF_8)
                        val track = SubtitleTrack.listFromJson("[$text]").firstOrNull()
                        val replace = runCatching { JSONObject(text).optString("replace") }.getOrDefault("")
                        val ok = track != null && onMain { PlayerActivity.addSubtitle(track, replace) } == true
                        reply(out, if (ok) 200 else 409, if (ok) JSONObject().put("ok", true) else error("not playing"))
                    }
                    method == "POST" && path == "/resync" -> {
                        val code = runCatching { JSONObject(String(body, Charsets.UTF_8)).optString("error") }
                            .getOrDefault("")
                        val ok = onMain { PlayerActivity.resyncResult(code) } == true
                        reply(out, if (ok) 200 else 409, JSONObject().put("ok", ok))
                    }
                    method == "POST" && path == "/channels" -> {
                        val ok = ChannelStore.save(applicationContext, String(body, Charsets.UTF_8))
                        reply(out, if (ok) 200 else 400, if (ok) JSONObject().put("ok", true) else error("bad list"))
                    }
                    method == "POST" && path == "/library" -> {
                        val ok = LibraryStore.save(applicationContext, String(body, Charsets.UTF_8))
                        reply(out, if (ok) 200 else 400, if (ok) JSONObject().put("ok", true) else error("bad library"))
                    }
                    method == "POST" && path == "/stop" -> {
                        main.post { PlayerActivity.stopCurrent() }
                        reply(out, 200, JSONObject().put("ok", true))
                    }
                    else -> reply(out, 404, error("not found"))
                }
            } catch (e: SocketTimeoutException) {
                // ο πελάτης δεν έστειλε τίποτα
            } catch (e: Exception) {
                Log.w(TAG, "Request failed", e)
            }
        }
    }

    /** Τρέχει κάτι στο main thread (εκεί ζει ο player) και περιμένει το αποτέλεσμα. */
    private fun <T> onMain(block: () -> T): T? {
        val latch = java.util.concurrent.CountDownLatch(1)
        var result: T? = null
        main.post {
            result = runCatching(block).getOrNull()
            latch.countDown()
        }
        return if (latch.await(2, java.util.concurrent.TimeUnit.SECONDS)) result else null
    }

    private fun info(): JSONObject {
        val version = runCatching {
            @Suppress("DEPRECATION")
            packageManager.getPackageInfo(packageName, 0).versionCode
        }.getOrDefault(0)
        return JSONObject()
            .put("app", "tvmedia")
            .put("name", deviceName())
            .put("device", if (Device.isTv(this)) "tv" else "mobile")
            .put("version", version)
            .put("channels", ChannelStore.get(applicationContext).version)
            .put("library", LibraryStore.get(applicationContext).version)
            // Χωρίς αυτήν (Android 10+) ο player δεν ανοίγει μόνος του από το παρασκήνιο.
            // (σε κινητό ο δέκτης τρέχει μόνο με την εφαρμογή ανοιχτή, οπότε δεν χρειάζεται)
            .put("overlay", Build.VERSION.SDK_INT < 29 || !Device.isTv(this) ||
                android.provider.Settings.canDrawOverlays(this))
    }

    private fun play(body: String): Pair<Int, JSONObject> {
        val json = runCatching { JSONObject(body) }.getOrNull() ?: return 400 to error("bad json")
        val url = json.optString("url").trim()
        if (!url.startsWith("http://", true) && !url.startsWith("https://", true)) {
            return 400 to error("invalid url")
        }
        val intent = Intent(this, PlayerActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            putExtra(PlayerActivity.EXTRA_URL, url)
            for (key in listOf(
                PlayerActivity.EXTRA_TITLE, PlayerActivity.EXTRA_REFERER, PlayerActivity.EXTRA_ORIGIN,
                PlayerActivity.EXTRA_USER_AGENT, PlayerActivity.EXTRA_MIME,
            )) {
                json.optString(key).takeIf { it.isNotBlank() }?.let { putExtra(key, it.take(2000)) }
            }
            json.optJSONArray(PlayerActivity.EXTRA_SUBTITLES)?.let { putExtra(PlayerActivity.EXTRA_SUBTITLES, it.toString().take(20_000)) }
            putExtra(PlayerActivity.EXTRA_LIVE_MIRROR, json.optBoolean(PlayerActivity.EXTRA_LIVE_MIRROR))
            putExtra(PlayerActivity.EXTRA_START_OVER, json.optBoolean(PlayerActivity.EXTRA_START_OVER))
            json.optInt(PlayerActivity.EXTRA_CHANNEL).takeIf { it > 0 }?.let { putExtra(PlayerActivity.EXTRA_CHANNEL, it) }
            json.optLong(PlayerActivity.EXTRA_POSITION).takeIf { it > 0 }?.let { putExtra(PlayerActivity.EXTRA_POSITION, it) }
        }
        wakeScreen()
        return try {
            main.post { startActivity(intent) }
            200 to JSONObject().put("ok", true)
        } catch (e: Exception) {
            500 to error(e.toString())
        }
    }

    /** Ανάβει την οθόνη αν η TV είναι σε αδράνεια (η PlayerActivity την κρατά μετά αναμμένη). */
    private fun wakeScreen() {
        val power = getSystemService(Context.POWER_SERVICE) as PowerManager
        @Suppress("DEPRECATION")
        val lock = power.newWakeLock(
            PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP,
            "tvmedia:play",
        )
        lock.acquire(10_000)
    }

    private fun deviceName(): String {
        val name = runCatching {
            android.provider.Settings.Global.getString(contentResolver, "device_name")
        }.getOrNull()
        return name?.takeIf { it.isNotBlank() } ?: "${Build.MANUFACTURER} ${Build.MODEL}".trim()
    }

    private fun isLocal(address: InetAddress): Boolean =
        address.isSiteLocalAddress || address.isLoopbackAddress || address.isLinkLocalAddress

    private fun error(message: String) = JSONObject().put("ok", false).put("error", message)

    private fun reply(out: OutputStream, status: Int, body: Any) {
        val bytes = body.toString().toByteArray(Charsets.UTF_8)
        val reason = when (status) {
            200 -> "OK"; 400 -> "Bad Request"; 404 -> "Not Found"; 409 -> "Conflict"; 413 -> "Payload Too Large"
            else -> "Error"
        }
        out.write(
            ("HTTP/1.1 $status $reason\r\nContent-Type: application/json; charset=utf-8\r\n" +
                "Content-Length: ${bytes.size}\r\nConnection: close\r\n\r\n").toByteArray(Charsets.US_ASCII)
        )
        out.write(bytes)
        out.flush()
    }

    private fun readLine(input: InputStream): String? {
        val line = StringBuilder()
        while (true) {
            val c = input.read()
            if (c < 0) return if (line.isEmpty()) null else line.toString()
            if (c == '\n'.code) return line.toString().trimEnd('\r')
            if (line.length > 8192) return null
            line.append(c.toChar())
        }
    }

    companion object {
        const val PORT = 8770
        private const val TAG = "TVmediaReceiver"
        private const val CHANNEL = "receiver"
        private const val NOTIFICATION_ID = 1
        private const val MAX_BODY = 64 * 1024
        private const val MAX_CHANNELS_BODY = 8 * 1024 * 1024

        fun start(context: Context) {
            val intent = Intent(context, ReceiverService::class.java)
            try {
                if (Build.VERSION.SDK_INT >= 26 && Device.isTv(context)) context.startForegroundService(intent)
                else context.startService(intent)
            } catch (e: Exception) {
                Log.w(TAG, "Could not start receiver", e)
            }
        }

        fun stop(context: Context) {
            runCatching { context.stopService(Intent(context, ReceiverService::class.java)) }
        }
    }
}
