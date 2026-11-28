package com.diony.jarvis.telephony

import android.accessibilityservice.AccessibilityService
import android.provider.Settings
import android.util.Log
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

class JarvisAccessibilityService : AccessibilityService() {

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (!SpeakerRouteCoordinator.isSpeakerPending()) return
        val root = rootInActiveWindow ?: return
        val clicked = findAndClickSpeakerNode(root)
        if (clicked) {
            Log.i(TAG, "Tapped dialer Speaker button via Accessibility fallback.")
            SpeakerRouteCoordinator.clearPending()
        }
    }

    override fun onInterrupt() = Unit

    private fun findAndClickSpeakerNode(node: AccessibilityNodeInfo): Boolean {
        val text = node.text?.toString().orEmpty()
        val desc = node.contentDescription?.toString().orEmpty()
        val combined = "$text $desc".lowercase()
        val looksLikeSpeaker = combined.contains("hoparlör") ||
            combined.contains("hoparlor") ||
            combined.contains("speaker")

        if (looksLikeSpeaker && node.isClickable && !node.isSelected && !node.isChecked) {
            return node.performAction(AccessibilityNodeInfo.ACTION_CLICK)
        }

        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            if (findAndClickSpeakerNode(child)) return true
        }
        return false
    }

    companion object {
        private const val TAG = "JarvisA11yService"

        fun isEnabled(context: android.content.Context): Boolean {
            val enabled = Settings.Secure.getString(
                context.contentResolver,
                Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES
            ).orEmpty()
            return enabled.contains(context.packageName)
        }
    }
}
