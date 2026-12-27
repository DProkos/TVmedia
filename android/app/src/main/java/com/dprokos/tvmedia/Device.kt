package com.dprokos.tvmedia

import android.app.Activity
import android.app.Application
import android.app.UiModeManager
import android.content.Context
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.TextView

/** Τι συσκευή είναι: TV (τηλεχειριστήριο) ή κινητό/tablet (αφή). */
object Device {
    private var tv: Boolean? = null

    fun isTv(context: Context): Boolean = tv ?: run {
        val ui = context.getSystemService(Context.UI_MODE_SERVICE) as? UiModeManager
        val result = ui?.currentModeType == Configuration.UI_MODE_TYPE_TELEVISION ||
            context.packageManager.hasSystemFeature(PackageManager.FEATURE_LEANBACK)
        tv = result
        result
    }

    fun isTouch(context: Context) = !isTv(context)

    /** Κινητό (όχι tablet): οι οθόνες λίστας είναι μόνο κάθετες. */
    fun isPhone(context: Context) = isTouch(context) && context.resources.configuration.smallestScreenWidthDp < 600

    /** Στα κινητά οι λίστες είναι κάθετες· TV και tablet όπως είναι. */
    fun lockListOrientation(activity: Activity) {
        if (isPhone(activity)) activity.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        // Στις λίστες φαίνεται η μπάρα κατάστασης (ώρα, μπαταρία)· ο player είναι σε όλη την οθόνη.
        if (isTouch(activity)) {
            activity.window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_FULLSCREEN)
            @Suppress("DEPRECATION")
            activity.window.statusBarColor = activity.resources.getColor(R.color.navy)
            @Suppress("DEPRECATION")
            activity.window.navigationBarColor = activity.resources.getColor(R.color.navy)
        }
    }

    /** Κατηγορία/σεζόν σε οριζόντια σειρά (κάθετη οθόνη): «κουμπάκι» αντί για γραμμή. */
    fun asChip(item: TextView, parent: LinearLayout) {
        if (parent.orientation != LinearLayout.HORIZONTAL) return
        item.layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            .apply { marginEnd = (6 * item.resources.displayMetrics.density).toInt() }
        item.textSize = 15f
    }
}

/**
 * Στην TV ο δέκτης ([ReceiverService]) τρέχει πάντα. Σε κινητό/tablet τρέχει μόνο όσο η
 * εφαρμογή είναι ανοιχτή: τότε ο υπολογιστής τη βρίσκει και της στέλνει το video club και
 * τα κανάλια, χωρίς ειδοποίηση και μπαταρία στο παρασκήνιο.
 */
class TVmediaApp : Application() {
    private var started = 0
    private val handler = Handler(Looper.getMainLooper())
    private val stopReceiver = Runnable {
        if (started == 0) {
            ReceiverService.stop(this)
            Updater.onBackground(this)  // νέα έκδοση από τον υπολογιστή: τώρα που δεν τη βλέπεις
        }
    }

    override fun onCreate() {
        super.onCreate()
        if (Device.isTv(this)) return
        Updater.cleanup(this)
        registerActivityLifecycleCallbacks(object : ActivityLifecycleCallbacks {
            override fun onActivityStarted(activity: Activity) {
                started++
                handler.removeCallbacks(stopReceiver)
                if (started == 1) ReceiverService.start(this@TVmediaApp)
            }

            override fun onActivityStopped(activity: Activity) {
                started = (started - 1).coerceAtLeast(0)
                // Λίγο μετά: η αλλαγή οθόνης μέσα στην εφαρμογή περνά για λίγο από το 0.
                if (started == 0) handler.postDelayed(stopReceiver, 5_000)
            }

            override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {}
            override fun onActivityResumed(activity: Activity) {}
            override fun onActivityPaused(activity: Activity) {}
            override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) {}
            override fun onActivityDestroyed(activity: Activity) {}
        })
    }
}
