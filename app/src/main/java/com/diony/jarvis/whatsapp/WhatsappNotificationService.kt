package com.diony.jarvis.whatsapp

import android.app.Notification
import android.content.Intent
import android.os.Bundle
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import android.util.Log
import com.diony.jarvis.telephony.IncomingCallStore
import java.util.UUID

class WhatsappNotificationService : NotificationListenerService() {

    override fun onNotificationPosted(sbn: StatusBarNotification) {
        val notification = sbn.notification ?: return
        if (notification.category == Notification.CATEGORY_CALL) {
            val caller = notification.extras?.getCharSequence(Notification.EXTRA_TITLE)?.toString()?.trim()
            if (!caller.isNullOrBlank()) IncomingCallStore.currentCaller = caller
            return
        }
        if (sbn.packageName !in WHATSAPP_PACKAGES) return
        if ((notification.flags and Notification.FLAG_GROUP_SUMMARY) != 0) return

        val replyAction = findReplyAction(notification) ?: return
        val extras = notification.extras ?: return
        val sender = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()?.trim().orEmpty()
        val text = extras.getCharSequence(Notification.EXTRA_BIG_TEXT)?.toString()?.trim()
            ?: extras.getCharSequence(Notification.EXTRA_TEXT)?.toString()?.trim().orEmpty()

        if (sender.isEmpty() || text.isEmpty()) return

        WhatsappRepository.addOrUpdate(
            WhatsappMessage(
                id = sbn.key ?: UUID.randomUUID().toString(),
                senderName = sender,
                text = text,
                timestampMs = sbn.postTime,
                replyIntent = replyAction.actionIntent,
                remoteInputs = replyAction.remoteInputs,
                packageName = sbn.packageName
            )
        )
    }

    override fun onNotificationRemoved(sbn: StatusBarNotification?) {
        if (sbn?.notification?.category == Notification.CATEGORY_CALL) {
            IncomingCallStore.currentCaller = null
        }
    }

    private fun findReplyAction(notification: Notification): Notification.Action? {
        val actions = notification.actions ?: return null
        return actions.firstOrNull { action ->
            val inputs = action.remoteInputs
            inputs != null && inputs.isNotEmpty() && action.actionIntent != null
        }
    }

    companion object {
        private const val TAG = "WhatsappNotifService"
        private val WHATSAPP_PACKAGES = setOf("com.whatsapp", "com.whatsapp.w4b")

        fun isEnabled(context: android.content.Context): Boolean {
            val flat = android.provider.Settings.Secure.getString(
                context.contentResolver,
                "enabled_notification_listeners"
            ).orEmpty()
            return flat.contains(context.packageName)
        }

        fun sendConfirmedReply(
            context: android.content.Context,
            target: WhatsappMessage,
            replyText: String
        ): Boolean {
            val actionIntent = target.replyIntent ?: return false
            val remoteInputs = target.remoteInputs ?: return false
            if (replyText.isBlank()) return false

            return try {
                val bundle = Bundle()
                for (input in remoteInputs) {
                    bundle.putCharSequence(input.resultKey, replyText.trim())
                }
                val intent = Intent()
                android.app.RemoteInput.addResultsToIntent(remoteInputs, intent, bundle)
                actionIntent.send(context, 0, intent)
                true
            } catch (e: Exception) {
                Log.e(TAG, "Failed to dispatch WhatsApp RemoteInput reply", e)
                false
            }
        }
    }
}
