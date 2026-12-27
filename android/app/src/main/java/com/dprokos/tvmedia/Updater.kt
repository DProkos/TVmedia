package com.dprokos.tvmedia

import android.app.Activity
import android.app.AlertDialog
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.widget.Toast
import androidx.media3.exoplayer.offline.Download
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * Κινητό/tablet: ενημέρωση του TVmedia Player από το TVmedia του υπολογιστή (που έχει μέσα το
 * νεότερο APK). Όταν ο υπολογιστής πει ότι έχει νεότερη έκδοση, το APK κατεβαίνει στο παρασκήνιο.
 *  - Android 12+ και η προηγούμενη ενημέρωση έγινε από εδώ: εγκαθίσταται χωρίς ερώτηση, μόλις
 *    κλείσεις την εφαρμογή (ώστε να μη σου κλείσει μπροστά σου).
 *  - Αλλιώς: ρωτάει «Ενημέρωση;» και το Android δείχνει το δικό του παράθυρο εγκατάστασης.
 * Ιστορικό, ρυθμίσεις και ταινίες που κατέβηκαν μένουν (είναι ενημέρωση, όχι νέα εγκατάσταση).
 * Οι TV ενημερώνονται από τον υπολογιστή μέσω ADB, οπότε εδώ δεν κάνουμε τίποτα σε TV.
 */
object Updater {
    private const val ACTION_STATUS = "com.dprokos.tvmedia.UPDATE_STATUS"
    private const val EXTRA_INTERACTIVE = "interactive"
    private const val ASK_AGAIN_MS = 24 * 60 * 60 * 1000L
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var downloading = false
    @Volatile private var installing = false
    /** Το APK που κατέβηκε και περιμένει (versionCode), 0 = τίποτα. */
    @Volatile private var readyVersion = 0
    /** Ζητήθηκε η άδεια «εγκατάσταση εφαρμογών»: όταν γυρίσεις, συνεχίζει. */
    private var awaitingPermission = false

    private fun prefs(context: Context) = context.getSharedPreferences("update", Context.MODE_PRIVATE)
    private fun apkFile(context: Context) = File(File(context.filesDir, "update").apply { mkdirs() }, "TVmediaPlayer.apk")

    @Suppress("DEPRECATION")
    fun ownVersion(context: Context): Int = runCatching {
        val info = context.packageManager.getPackageInfo(context.packageName, 0)
        if (Build.VERSION.SDK_INT >= 28) info.longVersionCode.toInt() else info.versionCode
    }.getOrDefault(0)

    @Suppress("DEPRECATION")
    private fun archiveVersion(context: Context, file: File): Int {
        if (!file.isFile) return 0
        val info = context.packageManager.getPackageArchiveInfo(file.path, 0) ?: return 0
        if (info.packageName != context.packageName) return 0
        return if (Build.VERSION.SDK_INT >= 28) info.longVersionCode.toInt() else info.versionCode
    }

    /** Από το MainActivity όταν βρέθηκε ο υπολογιστής. */
    fun check(activity: Activity, pc: PcLink.Pc) {
        if (Device.isTv(activity) || pc.playerVersion <= ownVersion(activity)) {
            readyVersion = 0
            return
        }
        val app = activity.applicationContext
        val file = apkFile(app)
        if (archiveVersion(app, file) == pc.playerVersion) {
            ready(activity, pc.playerVersion)
            return
        }
        if (downloading) return
        downloading = true
        Thread {
            val ok = download("http://${pc.ip}:${PcLink.PORT}/tvmedia/player.apk", file) &&
                archiveVersion(app, file) == pc.playerVersion
            if (!ok) file.delete()
            downloading = false
            if (ok) main.post { ready(activity, pc.playerVersion) }
        }.start()
    }

    private fun download(url: String, target: File): Boolean = try {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.connectTimeout = 5_000
        conn.readTimeout = 20_000
        val tmp = File(target.path + ".part")
        val ok = conn.responseCode == 200 && run {
            conn.inputStream.use { input -> tmp.outputStream().use { input.copyTo(it) } }
            tmp.renameTo(target) || run { tmp.copyTo(target, true); tmp.delete() }
        }
        conn.disconnect()
        ok
    } catch (e: Exception) {
        false
    }

    private fun ready(activity: Activity, version: Int) {
        readyVersion = version
        if (canInstallSilently(activity)) return  // γίνεται μόλις κλείσεις την εφαρμογή (onBackground)
        val p = prefs(activity)
        val asked = p.getInt("asked_version", 0) == version &&
            System.currentTimeMillis() - p.getLong("asked_at", 0) < ASK_AGAIN_MS
        if (!asked) ask(activity)
    }

    private fun ask(activity: Activity) {
        if (activity.isFinishing || activity.isDestroyed || installing) return
        prefs(activity).edit().putInt("asked_version", readyVersion).putLong("asked_at", System.currentTimeMillis()).apply()
        AlertDialog.Builder(activity)
            .setTitle(R.string.update_title)
            .setMessage(R.string.update_message)
            .setPositiveButton(R.string.update_now) { _, _ -> startInteractive(activity) }
            .setNegativeButton(R.string.update_later, null)
            .show()
    }

    private fun startInteractive(activity: Activity) {
        if (Build.VERSION.SDK_INT >= 26 && !activity.packageManager.canRequestPackageInstalls()) {
            // Μία φορά: «Να επιτρέπεται από αυτή την πηγή».
            awaitingPermission = true
            Toast.makeText(activity, R.string.update_permission, Toast.LENGTH_LONG).show()
            val opened = runCatching {
                activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${activity.packageName}")))
            }.isSuccess
            if (!opened) awaitingPermission = false
            return
        }
        install(activity, interactive = true)
    }

    /** Από το MainActivity.onResume: γύρισες από τις ρυθμίσεις της άδειας. */
    fun onResume(activity: Activity) {
        if (!awaitingPermission) return
        awaitingPermission = false
        if (readyVersion > ownVersion(activity) &&
            (Build.VERSION.SDK_INT < 26 || activity.packageManager.canRequestPackageInstalls())) {
            install(activity, interactive = true)
        }
    }

    /** Η εφαρμογή πήγε στο παρασκήνιο: αθόρυβη ενημέρωση αν γίνεται και δεν κατεβαίνει ταινία. */
    fun onBackground(context: Context) {
        if (readyVersion <= ownVersion(context) || !canInstallSilently(context) || downloadsRunning(context)) return
        install(context, interactive = false)
    }

    private fun downloadsRunning(context: Context): Boolean = runCatching {
        Downloads.manager(context).downloadIndex.getDownloads(
            Download.STATE_QUEUED, Download.STATE_DOWNLOADING, Download.STATE_RESTARTING,
        ).use { it.count > 0 }
    }.getOrDefault(true)

    /** Android 12+ αφήνει χωρίς ερώτηση μόνο αν η προηγούμενη εγκατάσταση έγινε από εμάς. */
    private fun canInstallSilently(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < 31 || !context.packageManager.canRequestPackageInstalls()) return false
        if (prefs(context).getInt("silent_refused", 0) == readyVersion) return false
        return runCatching {
            val source = context.packageManager.getInstallSourceInfo(context.packageName)
            val owner = if (Build.VERSION.SDK_INT >= 34) source.updateOwnerPackageName else null
            source.installingPackageName == context.packageName && (owner == null || owner == context.packageName)
        }.getOrDefault(false)
    }

    private fun install(context: Context, interactive: Boolean) {
        if (installing) return
        val app = context.applicationContext
        val file = apkFile(app)
        if (archiveVersion(app, file) != readyVersion) return
        installing = true
        Thread {
            val error = runCatching {
                val installer = app.packageManager.packageInstaller
                val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
                params.setAppPackageName(app.packageName)
                params.setSize(file.length())
                if (Build.VERSION.SDK_INT >= 31) {
                    params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
                }
                val id = installer.createSession(params)
                installer.openSession(id).use { session ->
                    file.inputStream().use { input ->
                        session.openWrite("TVmediaPlayer.apk", 0, file.length()).use { out ->
                            input.copyTo(out)
                            session.fsync(out)
                        }
                    }
                    // Ρητά στον StatusReceiver: χωρίς intent-filter, ένα Intent μόνο με action + package
                    // δεν παραδίδεται, και το «Εγκατάσταση;» του Android δεν άνοιγε ποτέ (1.8.1–1.8.3).
                    val intent = Intent(app, StatusReceiver::class.java).setAction(ACTION_STATUS)
                        .putExtra(EXTRA_INTERACTIVE, interactive)
                    val flags = PendingIntent.FLAG_UPDATE_CURRENT or
                        (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
                    session.commit(PendingIntent.getBroadcast(app, id, intent, flags).intentSender)
                }
            }.exceptionOrNull()
            if (error != null) {
                installing = false
                if (interactive) main.post {
                    Toast.makeText(app, app.getString(R.string.update_failed, error.message ?: ""), Toast.LENGTH_LONG).show()
                }
            }
        }.start()
    }

    /** Αποτέλεσμα της εγκατάστασης (αν πετύχει, η εφαρμογή κλείνει και ξανανοίγει νέα). */
    class StatusReceiver : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            val interactive = intent.getBooleanExtra(EXTRA_INTERACTIVE, false)
            when (val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
                PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                    if (interactive) {
                        @Suppress("DEPRECATION")
                        val confirm = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
                        confirm?.let { context.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                    } else {
                        // Το Android θέλει επιβεβαίωση: δεν ανοίγουμε παράθυρο από το παρασκήνιο,
                        // θα ρωτήσουμε την επόμενη φορά που θα ανοίξεις την εφαρμογή.
                        prefs(context).edit().putInt("silent_refused", readyVersion)
                            .remove("asked_version").apply()
                        runCatching {
                            context.packageManager.packageInstaller.abandonSession(
                                intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1))
                        }
                        installing = false
                    }
                }
                PackageInstaller.STATUS_SUCCESS -> {
                    installing = false
                    apkFile(context).delete()
                }
                else -> {
                    installing = false
                    if (interactive && status != PackageInstaller.STATUS_FAILURE_ABORTED) {
                        val message = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE) ?: status.toString()
                        Toast.makeText(context, context.getString(R.string.update_failed, message), Toast.LENGTH_LONG).show()
                    }
                }
            }
        }
    }

    /** Μετά από ενημέρωση: σβήνει το APK που δεν χρειάζεται πια. */
    fun cleanup(context: Context) {
        val file = apkFile(context)
        if (file.isFile && archiveVersion(context, file) <= ownVersion(context)) file.delete()
    }
}
