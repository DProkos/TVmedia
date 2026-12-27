package com.dprokos.tvmedia

import android.content.Context
import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.URL
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/**
 * Κινητό/tablet: βρίσκει το TVmedia του υπολογιστή (μόνο του, ψάχνοντας στο τοπικό δίκτυο,
 * ή στην IP που έδωσες) και του λέει «γεια». Ο υπολογιστής τότε στέλνει αμέσως το video club
 * και τα κανάλια, χωρίς να χρειάζεται ανανέωση στο πρόγραμμα.
 */
object PcLink {
    const val PORT = 8766
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var running = false

    /** Αποτέλεσμα: το όνομα και η IP του υπολογιστή, ή null αν δεν βρέθηκε. */
    data class Pc(val name: String, val ip: String, val playerVersion: Int = 0)

    private fun prefs(context: Context) = context.getSharedPreferences("pc", Context.MODE_PRIVATE)

    fun isManual(context: Context) = prefs(context).getBoolean("manual", false)
    fun manualIp(context: Context) = prefs(context).getString("manual_ip", "") ?: ""
    fun lastPc(context: Context): Pc? {
        val p = prefs(context)
        val ip = p.getString("last_ip", null) ?: return null
        return Pc(p.getString("last_name", null) ?: ip, ip)
    }

    fun save(context: Context, manual: Boolean, ip: String) {
        prefs(context).edit().putBoolean("manual", manual).putString("manual_ip", ip.trim()).apply()
    }

    fun isValidIp(ip: String) = Regex("""^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$""").matches(ip.trim())

    /** Ψάχνει και λέει «γεια». done(pc) στο main thread (null = δεν βρέθηκε). */
    fun connect(context: Context, done: (Pc?) -> Unit = {}) {
        if (running) return
        running = true
        val app = context.applicationContext
        Thread {
            val found = try {
                find(app)
            } catch (e: Exception) {
                null
            }
            if (found != null) {
                prefs(app).edit().putString("last_ip", found.ip).putString("last_name", found.name).apply()
            }
            running = false
            main.post { done(found) }
        }.start()
    }

    private fun find(context: Context): Pc? {
        if (isManual(context)) {
            val ip = manualIp(context)
            return if (isValidIp(ip)) hello(ip, 3_000) else null
        }
        // Πρώτα ο υπολογιστής της προηγούμενης φοράς, μετά όλο το δίκτυο (/24).
        lastPc(context)?.let { last -> hello(last.ip, 1_500)?.let { return it } }
        val own = localIp() ?: return null
        val prefix = own.substringBeforeLast('.')
        val candidates = (1..254).map { "$prefix.$it" }.filter { it != own }
        val result = AtomicReference<String?>(null)
        val pool = Executors.newFixedThreadPool(32)
        for (ip in candidates) {
            pool.execute { if (result.get() == null && identify(ip, 600)) result.compareAndSet(null, ip) }
        }
        pool.shutdown()
        pool.awaitTermination(20, TimeUnit.SECONDS)
        pool.shutdownNow()
        return result.get()?.let { hello(it, 3_000) }
    }

    /** Απαντά εκεί το TVmedia του υπολογιστή; */
    private fun identify(ip: String, timeout: Int): Boolean = try {
        val conn = URL("http://$ip:$PORT/tvmedia").openConnection() as HttpURLConnection
        conn.connectTimeout = timeout
        conn.readTimeout = timeout
        val ok = conn.responseCode == 200 &&
            JSONObject(conn.inputStream.bufferedReader().readText()).optString("app") == "tvmedia-pc"
        conn.disconnect()
        ok
    } catch (e: Exception) {
        false
    }

    private fun hello(ip: String, timeout: Int): Pc? = try {
        val conn = URL("http://$ip:$PORT/tvmedia/hello").openConnection() as HttpURLConnection
        conn.connectTimeout = timeout
        conn.readTimeout = timeout
        conn.requestMethod = "POST"
        conn.doOutput = true
        conn.outputStream.use { it.write("{}".toByteArray()) }
        val json = if (conn.responseCode == 200) JSONObject(conn.inputStream.bufferedReader().readText()) else null
        conn.disconnect()
        json?.takeIf { it.optString("app") == "tvmedia-pc" }
            ?.let { Pc(it.optString("name").ifBlank { ip }, ip, it.optInt("player_version")) }
    } catch (e: Exception) {
        null
    }

    fun localIp(): String? = try {
        NetworkInterface.getNetworkInterfaces().toList()
            .filter { it.isUp && !it.isLoopback }
            .flatMap { it.inetAddresses.toList() }
            .firstOrNull { it is Inet4Address && it.isSiteLocalAddress }
            ?.hostAddress
    } catch (e: Exception) {
        null
    }
}
