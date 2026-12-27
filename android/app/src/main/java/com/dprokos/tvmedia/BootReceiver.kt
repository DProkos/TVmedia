package com.dprokos.tvmedia

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Ξεκινά τον δέκτη ([ReceiverService]) όταν ανοίγει η TV ή ενημερώνεται η εφαρμογή. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        // Σε κινητό/tablet ο δέκτης τρέχει μόνο όσο η εφαρμογή είναι ανοιχτή.
        if (Device.isTv(context)) ReceiverService.start(context)
    }
}
