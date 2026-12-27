package com.dprokos.tvmedia

import android.content.ComponentName
import android.content.Context
import android.util.Log
import androidx.media3.common.Player
import androidx.media3.session.MediaBrowser
import androidx.media3.session.SessionToken
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.TimeUnit

/** Android Auto: συνδέεται στο AutoService όπως το αυτοκίνητο, διαβάζει τις λίστες και παίζει κανάλι. */
@RunWith(AndroidJUnit4::class)
class AutoServiceTest {
    private val channels = """{"version":"t1","categories":["General","Entertainment"],"channels":[
        {"n":1,"name":"Alpha TV","url":"https://alphatvlive2.siliconweb.com/alphatvlive/live_abr/playlist.m3u8","category":"General","logo":"","fav":true},
        {"n":2,"name":"ANT1","url":"https://mcdn.antennaplus.gr/live/media0/Ant1/HLS/Ant1.m3u8","category":"Entertainment","logo":"","fav":false,"user_agent":"Chrome","referer":"http://watch.antennaplus.gr"}]}"""

    @Test
    fun browseAndPlay() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        assertTrue(ChannelStore.save(context, channels))
        val token = SessionToken(context, ComponentName(context, AutoService::class.java))
        val browser = onMain { MediaBrowser.Builder(context, token).buildAsync() }.get(15, TimeUnit.SECONDS)
        val root = onMain { browser.getLibraryRoot(null) }.get(10, TimeUnit.SECONDS).value!!
        val top = onMain { browser.getChildren(root.mediaId, 0, 100, null) }.get(10, TimeUnit.SECONDS).value!!
        Log.i(TAG, "root: " + top.map { "${it.mediaId}=${it.mediaMetadata.title}" })
        assertTrue(top.any { it.mediaId == "channels" })
        val categories = onMain { browser.getChildren("channels", 0, 100, null) }.get(10, TimeUnit.SECONDS).value!!
        Log.i(TAG, "categories: " + categories.map { it.mediaMetadata.title })
        val allId = categories.first { it.mediaMetadata.title.toString().contains("Όλα") ||
            it.mediaMetadata.title.toString().contains("All") }.mediaId
        val inAll = onMain { browser.getChildren(allId, 0, 100, null) }.get(10, TimeUnit.SECONDS).value!!
        Log.i(TAG, "channels: " + inAll.map { "${it.mediaId}=${it.mediaMetadata.title} playable=${it.mediaMetadata.isPlayable}" })
        for (channel in inAll) {
            val main = InstrumentationRegistry.getInstrumentation()
            main.runOnMainSync {
                browser.setMediaItem(channel)
                browser.prepare()
                browser.play()
            }
            var playing = false
            var state = 0
            val until = System.currentTimeMillis() + 25_000
            while (System.currentTimeMillis() < until && !playing) {
                Thread.sleep(500)
                main.runOnMainSync {
                    state = browser.playbackState
                    playing = browser.isPlaying && browser.playbackState == Player.STATE_READY
                }
            }
            var title = ""
            main.runOnMainSync { title = browser.mediaMetadata.title.toString() }
            Log.i(TAG, "play ${channel.mediaMetadata.title}: playing=$playing state=$state now='$title'")
            assertTrue("${channel.mediaMetadata.title} did not play", playing)
        }
        InstrumentationRegistry.getInstrumentation().runOnMainSync { browser.stop(); browser.release() }
    }

    private fun <T> onMain(block: () -> T): T {
        var result: T? = null
        InstrumentationRegistry.getInstrumentation().runOnMainSync { result = block() }
        @Suppress("UNCHECKED_CAST")
        return result as T
    }

    private companion object { const val TAG = "AutoServiceTest" }
}
