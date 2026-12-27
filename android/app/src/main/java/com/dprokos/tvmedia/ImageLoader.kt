package com.dprokos.tvmedia

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.util.LruCache
import android.widget.ImageView
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.Executors

/**
 * Μικρός φορτωτής εικόνων (λογότυπα καναλιών), χωρίς βιβλιοθήκες:
 * μικραίνει την εικόνα στο μέγεθος που φαίνεται, κρατά λίγες στη μνήμη και
 * τις αποθηκεύει στο cache της TV (το σύστημα το αδειάζει όταν χρειαστεί χώρο).
 */
object ImageLoader {
    private val memory = object : LruCache<String, Bitmap>(8 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Bitmap) = value.byteCount
    }
    private val failed = HashSet<String>()
    private val pool = Executors.newFixedThreadPool(3)
    private val main = Handler(Looper.getMainLooper())

    /** Φορτώνει την εικόνα στο view· onResult(true/false) στο main thread. */
    fun load(view: ImageView, url: String, width: Int, height: Int, onResult: (Boolean) -> Unit) {
        view.tag = url
        if (url.isBlank() || synchronized(failed) { url in failed }) {
            view.setImageDrawable(null)
            onResult(false)
            return
        }
        memory.get(url)?.let {
            view.setImageBitmap(it)
            onResult(true)
            return
        }
        view.setImageDrawable(null)
        val context = view.context.applicationContext
        pool.execute {
            val bitmap = runCatching { fetch(context, url, width, height) }.getOrNull()
            if (bitmap != null) memory.put(url, bitmap) else synchronized(failed) { failed += url }
            main.post {
                if (view.tag != url) return@post  // το view δείχνει πια άλλο κανάλι
                if (bitmap != null) view.setImageBitmap(bitmap)
                onResult(bitmap != null)
            }
        }
    }

    private fun fetch(context: Context, url: String, width: Int, height: Int): Bitmap? {
        val dir = File(context.cacheDir, "images").apply { mkdirs() }
        val file = File(dir, sha1(url))
        if (!file.exists()) {
            val conn = URL(url).openConnection() as HttpURLConnection
            conn.connectTimeout = 8_000
            conn.readTimeout = 10_000
            conn.instanceFollowRedirects = true
            conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android TV) TVmedia")
            try {
                if (conn.responseCode >= 400) return null
                val tmp = File(dir, file.name + ".tmp")
                conn.inputStream.use { input ->
                    tmp.outputStream().use { out ->
                        val buffer = ByteArray(16 * 1024)
                        var total = 0
                        while (true) {
                            val n = input.read(buffer)
                            if (n < 0) break
                            total += n
                            if (total > MAX_BYTES) return null
                            out.write(buffer, 0, n)
                        }
                    }
                }
                tmp.renameTo(file)
            } finally {
                conn.disconnect()
            }
        }
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.path, bounds)
        if (bounds.outWidth <= 0) {
            file.delete()
            return null
        }
        var sample = 1
        while (bounds.outWidth / (sample * 2) >= width && bounds.outHeight / (sample * 2) >= height) sample *= 2
        return BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = sample })
    }

    private fun sha1(text: String): String =
        MessageDigest.getInstance("SHA-1").digest(text.toByteArray()).joinToString("") { "%02x".format(it) }

    private const val MAX_BYTES = 3 * 1024 * 1024
}
