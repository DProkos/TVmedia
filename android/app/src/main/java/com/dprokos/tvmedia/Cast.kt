package com.dprokos.tvmedia

import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.net.Uri
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Handler
import android.os.Looper
import android.widget.ArrayAdapter
import android.widget.Toast
import androidx.media3.common.C
import androidx.media3.common.util.UnstableApi
import androidx.media3.common.util.Util
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.URL
import java.security.SecureRandom
import java.security.cert.X509Certificate
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager

/**
 * «Στείλε στην TV» από κινητό/tablet. Τρεις τρόποι, με αυτή τη σειρά προτίμησης:
 *  1. TV με το TVmedia Player (θύρα 8770): παίζει τα πάντα, με headers και υπότιτλους.
 *  2. Chromecast / Google TV (Google Cast, θύρα 8009): ο ενσωματωμένος player του Google.
 *  3. Έξυπνη TV με DLNA (UPnP AVTransport): Samsung, LG, Sony κ.ά.
 * Χωρίς βιβλιοθήκες του Google, για να δουλεύει και σε Fire tablet.
 */
object Cast {
    enum class Kind { TVMEDIA, CHROMECAST, DLNA }

    data class Target(val kind: Kind, val name: String, val ip: String, val port: Int = 0, val control: String = "")

    data class Media(
        val url: String,
        val title: String,
        val poster: String = "",
        val referer: String? = null,
        val origin: String? = null,
        val userAgent: String? = null,
        val mime: String? = null,
        val subtitles: List<SubtitleTrack> = emptyList(),
        val positionMs: Long = 0,
        val isLive: Boolean = false,
    )

    private const val PLAYER_PORT = 8770
    private const val SEARCH_MS = 6_000L
    private val main = Handler(Looper.getMainLooper())

    // ---------- Επιλογή TV ----------

    /** Παράθυρο που γεμίζει όσο βρίσκονται TV· με το πάτημα στέλνει το βίντεο. */
    fun showPicker(activity: Activity, media: Media, onSent: (Target) -> Unit = {}) {
        val targets = mutableListOf<Target>()
        val adapter = ArrayAdapter<String>(activity, android.R.layout.simple_list_item_1)
        var search: Search? = null
        val dialog = AlertDialog.Builder(activity)
            .setTitle(R.string.cast_searching)
            .setAdapter(adapter) { _, which ->
                val target = targets.getOrNull(which) ?: return@setAdapter
                search?.cancel()
                Toast.makeText(activity, activity.getString(R.string.cast_sending, target.name), Toast.LENGTH_SHORT).show()
                send(activity, target, media) { error ->
                    if (activity.isFinishing) return@send
                    if (error == null) {
                        Toast.makeText(activity, activity.getString(R.string.cast_sent, target.name), Toast.LENGTH_SHORT).show()
                        onSent(target)
                    } else {
                        AlertDialog.Builder(activity)
                            .setTitle(R.string.cast_failed_title)
                            .setMessage(activity.getString(R.string.cast_failed, target.name))
                            .setPositiveButton(android.R.string.ok, null)
                            .show()
                    }
                }
            }
            .setNegativeButton(R.string.pc_close, null)
            .setOnDismissListener { search?.cancel() }
            .create()
        dialog.show()
        search = Search(activity, onChange = { list ->
            targets.clear(); targets += list
            adapter.clear()
            adapter.addAll(list.map { "${it.name}  ·  ${label(activity, it.kind)}" })
            adapter.notifyDataSetChanged()
        }, onDone = {
            dialog.setTitle(if (targets.isEmpty()) R.string.cast_none else R.string.cast_title)
        }).also { it.start() }
    }

    private fun label(context: Context, kind: Kind) = context.getString(
        when (kind) {
            Kind.TVMEDIA -> R.string.cast_kind_tvmedia
            Kind.CHROMECAST -> R.string.cast_kind_chromecast
            Kind.DLNA -> R.string.cast_kind_dlna
        }
    )

    // ---------- Εύρεση ----------

    /** Ψάχνει ταυτόχρονα και με τους τρεις τρόπους για [SEARCH_MS]. Μία εγγραφή ανά IP. */
    class Search(context: Context, private val onChange: (List<Target>) -> Unit, private val onDone: () -> Unit) {
        private val app = context.applicationContext
        private val found = LinkedHashMap<String, Target>()
        @Volatile private var cancelled = false
        private var nsd: NsdManager? = null
        private var nsdListener: NsdManager.DiscoveryListener? = null

        fun start() {
            Thread { scanPlayers() }.start()
            Thread { ssdp() }.start()
            startNsd()
            main.postDelayed({ finish() }, SEARCH_MS)
        }

        fun cancel() {
            cancelled = true
            stopNsd()
        }

        private fun finish() {
            stopNsd()
            if (!cancelled) onDone()
        }

        private fun add(target: Target) = main.post {
            if (cancelled) return@post
            val old = found[target.ip]
            // Η TV με τον δικό μας player έχει συνήθως και Chromecast: κρατάμε τον player.
            if (old != null && old.kind.ordinal <= target.kind.ordinal) return@post
            found[target.ip] = target
            onChange(found.values.sortedBy { it.kind.ordinal })
        }

        private fun scanPlayers() {
            val self = PcLink.localIp() ?: return
            val prefix = self.substringBeforeLast('.')
            val pool = Executors.newFixedThreadPool(32)
            for (i in 1..254) {
                val ip = "$prefix.$i"
                if (ip == self) continue
                pool.execute { if (!cancelled) player(ip, 700)?.let { add(it) } }
            }
            pool.shutdown()
            pool.awaitTermination(SEARCH_MS, TimeUnit.MILLISECONDS)
        }

        /** Ο δικός μας player σε αυτή την IP, αν υπάρχει. */
        private fun player(ip: String, timeout: Int): Target? = runCatching {
            val conn = URL("http://$ip:$PLAYER_PORT/info").openConnection() as HttpURLConnection
            conn.connectTimeout = timeout
            conn.readTimeout = 1500
            val json = conn.inputStream.use { JSONObject(it.readBytes().toString(Charsets.UTF_8)) }
            conn.disconnect()
            // Τα παλιά player δεν στέλνουν "device" (ήταν μόνο για TV).
            if (json.optString("app") == "tvmedia" && json.optString("device", "tv") != "mobile") {
                Target(Kind.TVMEDIA, json.optString("name").ifBlank { ip }, ip, PLAYER_PORT)
            } else null
        }.getOrNull()

        /** Chromecast/DLNA: αν η ίδια TV έχει και τον δικό μας player, δείχνουμε μόνο αυτόν. */
        private fun addChecked(target: Target) = Thread { add(player(target.ip, 1200) ?: target) }.start()

        private fun ssdp() = runCatching {
            DatagramSocket().use { socket ->
                socket.soTimeout = 800
                val msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\n" +
                    "ST: urn:schemas-upnp-org:service:AVTransport:1\r\n\r\n").toByteArray()
                val group = InetAddress.getByName("239.255.255.250")
                repeat(2) { socket.send(DatagramPacket(msg, msg.size, group, 1900)) }
                val seen = mutableSetOf<String>()
                val end = System.currentTimeMillis() + SEARCH_MS - 1500
                val buffer = ByteArray(2048)
                while (!cancelled && System.currentTimeMillis() < end) {
                    val packet = DatagramPacket(buffer, buffer.size)
                    try { socket.receive(packet) } catch (e: java.net.SocketTimeoutException) { continue }
                    val text = String(packet.data, 0, packet.length)
                    val location = Regex("(?im)^location:\\s*(\\S+)").find(text)?.groupValues?.get(1) ?: continue
                    if (seen.add(location)) Thread { describe(location) }.start()
                }
            }
        }

        private fun describe(location: String) = runCatching {
            val conn = URL(location).openConnection() as HttpURLConnection
            conn.connectTimeout = 2000
            conn.readTimeout = 3000
            val xml = conn.inputStream.use { it.readBytes().toString(Charsets.UTF_8) }
            conn.disconnect()
            val name = tag(xml, "friendlyName") ?: return@runCatching
            val service = Regex("(?s)<service>(.*?)</service>").findAll(xml).map { it.groupValues[1] }
                .firstOrNull { "AVTransport" in (tag(it, "serviceType") ?: "") } ?: return@runCatching
            val control = tag(service, "controlURL") ?: return@runCatching
            val base = tag(xml, "URLBase")?.takeIf { it.startsWith("http") } ?: location
            addChecked(Target(Kind.DLNA, unescape(name), URL(location).host, control = URL(URL(base), control).toString()))
        }

        private fun startNsd() {
            val manager = app.getSystemService(Context.NSD_SERVICE) as? NsdManager ?: return
            val queue = ArrayDeque<NsdServiceInfo>()
            var resolving = false
            fun next() {
                if (resolving || cancelled) return
                val info = queue.removeFirstOrNull() ?: return
                resolving = true
                @Suppress("DEPRECATION")
                manager.resolveService(info, object : NsdManager.ResolveListener {
                    override fun onResolveFailed(s: NsdServiceInfo, code: Int) {
                        main.post { resolving = false; next() }
                    }
                    override fun onServiceResolved(s: NsdServiceInfo) {
                        @Suppress("DEPRECATION")
                        val ip = s.host?.hostAddress
                        val fn = s.attributes["fn"]?.toString(Charsets.UTF_8)
                        if (ip != null && !ip.contains(':')) {
                            addChecked(Target(Kind.CHROMECAST, fn?.ifBlank { null } ?: s.serviceName, ip, s.port))
                        }
                        main.post { resolving = false; next() }
                    }
                })
            }
            val listener = object : NsdManager.DiscoveryListener {
                override fun onStartDiscoveryFailed(type: String, code: Int) {}
                override fun onStopDiscoveryFailed(type: String, code: Int) {}
                override fun onDiscoveryStarted(type: String) {}
                override fun onDiscoveryStopped(type: String) {}
                override fun onServiceLost(info: NsdServiceInfo) {}
                override fun onServiceFound(info: NsdServiceInfo) {
                    main.post { queue.addLast(info); next() }
                }
            }
            runCatching {
                manager.discoverServices("_googlecast._tcp", NsdManager.PROTOCOL_DNS_SD, listener)
                nsd = manager
                nsdListener = listener
            }
        }

        private fun stopNsd() {
            val listener = nsdListener ?: return
            nsdListener = null
            runCatching { nsd?.stopServiceDiscovery(listener) }
        }
    }

    private fun tag(xml: String, name: String): String? =
        Regex("(?s)<(?:\\w+:)?$name>(.*?)</(?:\\w+:)?$name>").find(xml)?.groupValues?.get(1)?.trim()

    private fun unescape(s: String) =
        s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", "\"").replace("&apos;", "'").replace("&amp;", "&")

    private fun escape(s: String) =
        s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;")

    // ---------- Αποστολή ----------

    /** Στέλνει στο παρασκήνιο· το [done] (στο main thread) παίρνει null αν πέτυχε. */
    fun send(context: Context, target: Target, media: Media, done: (String?) -> Unit) {
        Thread {
            val error = runCatching {
                when (target.kind) {
                    Kind.TVMEDIA -> sendToPlayer(target, media)
                    Kind.CHROMECAST -> sendToChromecast(target, media, mimeOf(media))
                    Kind.DLNA -> sendToDlna(target, media, mimeOf(media))
                }
            }.exceptionOrNull()
            main.post { done(error?.let { it.message ?: it.toString() }) }
        }.start()
    }

    @androidx.annotation.OptIn(UnstableApi::class)
    private fun mimeOf(media: Media): String {
        media.mime?.let { return it }
        return when (Util.inferContentType(Uri.parse(media.url))) {
            C.CONTENT_TYPE_HLS -> "application/x-mpegURL"
            C.CONTENT_TYPE_DASH -> "application/dash+xml"
            else -> Downloads.probeMime(media.url, headers(media))?.let {
                if ("mpegurl" in it.lowercase()) "application/x-mpegURL" else it
            } ?: when (media.url.substringBefore('?').substringAfterLast('.', "").lowercase()) {
                "mkv" -> "video/x-matroska"
                "webm" -> "video/webm"
                "ts" -> "video/mp2t"
                else -> "video/mp4"
            }
        }
    }

    private fun headers(media: Media) = buildMap {
        media.referer?.takeIf { it.isNotBlank() }?.let { put("Referer", it) }
        media.origin?.takeIf { it.isNotBlank() }?.let { put("Origin", it) }
        put("User-Agent", media.userAgent?.takeIf { it.isNotBlank() } ?: PlayerActivity.DEFAULT_USER_AGENT)
    }

    private fun sendToPlayer(target: Target, media: Media) {
        val body = JSONObject()
            .put(PlayerActivity.EXTRA_URL, media.url)
            .put(PlayerActivity.EXTRA_TITLE, media.title)
            .putOpt(PlayerActivity.EXTRA_REFERER, media.referer?.ifBlank { null })
            .putOpt(PlayerActivity.EXTRA_ORIGIN, media.origin?.ifBlank { null })
            .putOpt(PlayerActivity.EXTRA_USER_AGENT, media.userAgent?.ifBlank { null })
            .putOpt(PlayerActivity.EXTRA_MIME, media.mime)
            .put(PlayerActivity.EXTRA_SUBTITLES, JSONArray(SubtitleTrack.listToJson(media.subtitles)))
            .put(PlayerActivity.EXTRA_POSITION, media.positionMs)
        val conn = URL("http://${target.ip}:${target.port}/play").openConnection() as HttpURLConnection
        conn.connectTimeout = 4000
        conn.readTimeout = 8000
        conn.requestMethod = "POST"
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", "application/json")
        conn.outputStream.use { it.write(body.toString().toByteArray()) }
        val code = conn.responseCode
        conn.disconnect()
        if (code != 200) error("HTTP $code")
    }

    // ----- DLNA -----

    private fun sendToDlna(target: Target, media: Media, mime: String) {
        val dlnaMime = if (mime == "application/x-mpegURL") "application/vnd.apple.mpegurl" else mime
        val didl = "<DIDL-Lite xmlns=\"urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/\" " +
            "xmlns:dc=\"http://purl.org/dc/elements/1.1/\" xmlns:upnp=\"urn:schemas-upnp-org:metadata-1-0/upnp/\">" +
            "<item id=\"1\" parentID=\"0\" restricted=\"1\"><dc:title>${escape(media.title)}</dc:title>" +
            "<upnp:class>object.item.videoItem</upnp:class>" +
            "<res protocolInfo=\"http-get:*:$dlnaMime:*\">${escape(media.url)}</res></item></DIDL-Lite>"
        soap(target, "Stop", "<InstanceID>0</InstanceID>", ignoreError = true)
        soap(target, "SetAVTransportURI",
            "<InstanceID>0</InstanceID><CurrentURI>${escape(media.url)}</CurrentURI>" +
                "<CurrentURIMetaData>${escape(didl)}</CurrentURIMetaData>")
        soap(target, "Play", "<InstanceID>0</InstanceID><Speed>1</Speed>")
        if (media.positionMs > 10_000 && !media.isLive) {
            Thread.sleep(2500)
            val s = media.positionMs / 1000
            soap(target, "Seek", "<InstanceID>0</InstanceID><Unit>REL_TIME</Unit>" +
                "<Target>%d:%02d:%02d</Target>".format(s / 3600, s / 60 % 60, s % 60), ignoreError = true)
        }
    }

    private fun soap(target: Target, action: String, args: String, ignoreError: Boolean = false) {
        val service = "urn:schemas-upnp-org:service:AVTransport:1"
        val body = "<?xml version=\"1.0\" encoding=\"utf-8\"?><s:Envelope xmlns:s=\"http://schemas.xmlsoap.org/soap/envelope/\" " +
            "s:encodingStyle=\"http://schemas.xmlsoap.org/soap/encoding/\"><s:Body>" +
            "<u:$action xmlns:u=\"$service\">$args</u:$action></s:Body></s:Envelope>"
        val conn = URL(target.control).openConnection() as HttpURLConnection
        conn.connectTimeout = 4000
        conn.readTimeout = 8000
        conn.requestMethod = "POST"
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", "text/xml; charset=\"utf-8\"")
        conn.setRequestProperty("SOAPACTION", "\"$service#$action\"")
        conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
        val code = conn.responseCode
        conn.disconnect()
        if (code != 200 && !ignoreError) error("$action: HTTP $code")
    }

    // ----- Google Cast (CASTV2) -----

    private const val MEDIA_APP = "CC1AD845" // Default Media Receiver
    private const val NS_CONNECTION = "urn:x-cast:com.google.cast.tp.connection"
    private const val NS_HEARTBEAT = "urn:x-cast:com.google.cast.tp.heartbeat"
    private const val NS_RECEIVER = "urn:x-cast:com.google.cast.receiver"
    private const val NS_MEDIA = "urn:x-cast:com.google.cast.media"

    /** Τα Chromecast έχουν δικό τους (αυτο-υπογεγραμμένο) πιστοποιητικό· μόνο για αυτή τη σύνδεση. */
    private val trustAll = object : X509TrustManager {
        override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
        override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }

    private fun sendToChromecast(target: Target, media: Media, mime: String) {
        val ssl = SSLContext.getInstance("TLS").apply { init(null, arrayOf(trustAll), SecureRandom()) }
        val socket = ssl.socketFactory.createSocket() as SSLSocket
        socket.connect(InetSocketAddress(target.ip, target.port.takeIf { it > 0 } ?: 8009), 5000)
        socket.soTimeout = 15_000
        socket.use { s ->
            val out = DataOutputStream(s.outputStream)
            val input = DataInputStream(s.inputStream)
            fun send(dest: String, ns: String, payload: JSONObject) {
                val bytes = castMessage("sender-0", dest, ns, payload.toString())
                out.writeInt(bytes.size); out.write(bytes); out.flush()
            }
            send("receiver-0", NS_CONNECTION, JSONObject().put("type", "CONNECT"))
            send("receiver-0", NS_RECEIVER, JSONObject().put("type", "LAUNCH").put("appId", MEDIA_APP).put("requestId", 1))
            var transport: String? = null
            val end = System.currentTimeMillis() + 25_000
            while (System.currentTimeMillis() < end) {
                val length = input.readInt()
                if (length <= 0 || length > 1_000_000) error("bad message")
                val data = ByteArray(length).also { input.readFully(it) }
                val (source, ns, payload) = parseCastMessage(data)
                val json = runCatching { JSONObject(payload) }.getOrNull() ?: continue
                val type = json.optString("type")
                when {
                    ns == NS_HEARTBEAT && type == "PING" -> send(source, NS_HEARTBEAT, JSONObject().put("type", "PONG"))
                    ns == NS_RECEIVER && type == "LAUNCH_ERROR" -> error("launch: ${json.optString("reason")}")
                    ns == NS_RECEIVER && type == "RECEIVER_STATUS" && transport == null -> {
                        val apps = json.optJSONObject("status")?.optJSONArray("applications") ?: continue
                        val app = (0 until apps.length()).map { apps.getJSONObject(it) }
                            .firstOrNull { it.optString("appId") == MEDIA_APP } ?: continue
                        val id = app.optString("transportId")
                        if (id.isBlank()) continue
                        transport = id
                        send(id, NS_CONNECTION, JSONObject().put("type", "CONNECT"))
                        send(id, NS_MEDIA, loadRequest(media, mime))
                    }
                    ns == NS_MEDIA && type in setOf("LOAD_FAILED", "LOAD_CANCELLED", "INVALID_REQUEST") ->
                        error("load: $type ${json.optString("reason")}")
                    ns == NS_MEDIA && type == "MEDIA_STATUS" && transport != null -> {
                        val status = json.optJSONArray("status")
                        if (json.optInt("requestId") == 2 || (status != null && status.length() > 0)) return
                    }
                }
            }
            error("timeout")
        }
    }

    private fun loadRequest(media: Media, mime: String): JSONObject {
        val metadata = JSONObject().put("metadataType", 0).put("title", media.title)
        if (media.poster.isNotBlank()) metadata.put("images", JSONArray().put(JSONObject().put("url", media.poster)))
        val mediaJson = JSONObject()
            .put("contentId", media.url)
            .put("contentUrl", media.url)
            .put("streamType", if (media.isLive) "LIVE" else "BUFFERED")
            .put("contentType", mime)
            .put("metadata", metadata)
        // Υπότιτλοι: το Chromecast θέλει WebVTT· ο υπολογιστής μετατρέπει τα .srt με ?vtt=1.
        val subs = media.subtitles.take(5)
        if (subs.isNotEmpty()) {
            val tracks = JSONArray()
            subs.forEachIndexed { i, sub ->
                val url = if (sub.url.contains("/sub/")) sub.url + (if ('?' in sub.url) "&" else "?") + "vtt=1" else sub.url
                tracks.put(JSONObject().put("trackId", i + 1).put("type", "TEXT").put("subtype", "SUBTITLES")
                    .put("trackContentId", url).put("trackContentType", "text/vtt")
                    .put("name", sub.label ?: sub.lang ?: "Subtitles").putOpt("language", sub.lang))
            }
            mediaJson.put("tracks", tracks)
        }
        return JSONObject().put("type", "LOAD").put("requestId", 2).put("autoplay", true)
            .put("currentTime", if (media.isLive) 0.0 else media.positionMs / 1000.0)
            .put("media", mediaJson)
            .apply { if (subs.isNotEmpty()) put("activeTrackIds", JSONArray().put(1)) }
    }

    /** CastMessage (protobuf) με το χέρι: λίγα πεδία, όλα string εκτός από δύο enum = 0. */
    private fun castMessage(source: String, dest: String, ns: String, payload: String): ByteArray {
        val out = ByteArrayOutputStream()
        fun varint(value: Int) {
            var v = value
            while (v and 0x7F.inv() != 0) { out.write((v and 0x7F) or 0x80); v = v ushr 7 }
            out.write(v)
        }
        fun string(field: Int, s: String) {
            val bytes = s.toByteArray(Charsets.UTF_8)
            varint(field shl 3 or 2); varint(bytes.size); out.write(bytes)
        }
        varint(1 shl 3); varint(0)          // protocol_version = CASTV2_1_0
        string(2, source)
        string(3, dest)
        string(4, ns)
        varint(5 shl 3); varint(0)          // payload_type = STRING
        string(6, payload)
        return out.toByteArray()
    }

    /** Επιστρέφει (source_id, namespace, payload_utf8). */
    private fun parseCastMessage(data: ByteArray): Triple<String, String, String> {
        var i = 0
        fun varint(): Long {
            var result = 0L; var shift = 0
            while (true) {
                val b = data[i++].toInt() and 0xFF
                result = result or ((b and 0x7F).toLong() shl shift)
                if (b and 0x80 == 0) return result
                shift += 7
            }
        }
        var source = ""; var ns = ""; var payload = ""
        while (i < data.size) {
            val key = varint().toInt()
            val field = key ushr 3
            when (key and 7) {
                0 -> varint()
                2 -> {
                    val len = varint().toInt()
                    val s = String(data, i, len, Charsets.UTF_8)
                    i += len
                    when (field) { 2 -> source = s; 4 -> ns = s; 6 -> payload = s }
                }
                else -> return Triple(source, ns, payload)
            }
        }
        return Triple(source, ns, payload)
    }
}
