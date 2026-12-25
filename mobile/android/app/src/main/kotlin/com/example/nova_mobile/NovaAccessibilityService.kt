package com.example.nova_mobile

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.graphics.Rect
import android.os.Build
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

/**
 * Official Android AccessibilityService giving Nova user-granted, device-wide
 * UI perception and navigation across apps (skipping password fields strictly).
 */
class NovaAccessibilityService : AccessibilityService() {
    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // On-demand perception only; we never upload continuous background events.
    }

    override fun onInterrupt() {}

    override fun onDestroy() {
        if (instance === this) instance = null
        super.onDestroy()
    }

    fun readScreenElements(maxItems: Int = 30): List<Map<String, Any>> {
        val root = rootInActiveWindow ?: return emptyList()
        val out = mutableListOf<Map<String, Any>>()
        val seen = mutableSetOf<String>()
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)
        var visited = 0
        while (queue.isNotEmpty() && visited < 160 && out.size < maxItems) {
            val node = queue.removeFirst()
            visited++
            if (node.isPassword || !node.isVisibleToUser) continue
            val rawLabel = (node.contentDescription ?: node.text)?.toString()?.trim().orEmpty()
            if (rawLabel.isNotEmpty() && seen.add(rawLabel.lowercase())) {
                val rect = Rect()
                node.getBoundsInScreen(rect)
                out.add(
                    mapOf(
                        "label" to rawLabel.take(70),
                        "clickable" to node.isClickable,
                        "class" to (node.className?.toString()?.substringAfterLast('.') ?: "View"),
                        "bounds" to listOf(rect.left, rect.top, rect.right, rect.bottom),
                    ),
                )
            }
            for (i in 0 until node.childCount) {
                val child = node.getChild(i) ?: continue
                if (queue.size < 160) queue.add(child)
            }
        }
        return out
    }

    fun clickByText(query: String): Boolean {
        val clean = query.trim().lowercase()
        if (clean.isEmpty()) return false
        val root = rootInActiveWindow ?: return false
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)
        var visited = 0
        var partialMatch: AccessibilityNodeInfo? = null
        while (queue.isNotEmpty() && visited < 200) {
            val node = queue.removeFirst()
            visited++
            if (node.isPassword || !node.isVisibleToUser) continue
            val label = (node.contentDescription ?: node.text)?.toString()?.trim()?.lowercase().orEmpty()
            if (label == clean) {
                return clickNodeOrParent(node)
            }
            if (partialMatch == null && label.contains(clean)) {
                partialMatch = node
            }
            for (i in 0 until node.childCount) {
                val child = node.getChild(i) ?: continue
                if (queue.size < 200) queue.add(child)
            }
        }
        return partialMatch?.let { clickNodeOrParent(it) } ?: false
    }

    private fun clickNodeOrParent(node: AccessibilityNodeInfo): Boolean {
        var cur: AccessibilityNodeInfo? = node
        var hops = 0
        while (cur != null && hops < 5) {
            if (cur.isClickable) {
                return cur.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            }
            cur = cur.parent
            hops++
        }
        val rect = Rect()
        node.getBoundsInScreen(rect)
        if (!rect.isEmpty) {
            return tap(rect.exactCenterX(), rect.exactCenterY())
        }
        return false
    }

    fun tap(x: Float, y: Float): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) return false
        val path = Path().apply { moveTo(x, y) }
        val stroke = GestureDescription.StrokeDescription(path, 0, 60)
        return dispatchGesture(GestureDescription.Builder().addStroke(stroke).build(), null, null)
    }

    fun swipe(x1: Float, y1: Float, x2: Float, y2: Float, durationMs: Long = 260): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) return false
        val path = Path().apply {
            moveTo(x1, y1)
            lineTo(x2, y2)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0, durationMs.coerceIn(80, 1200))
        return dispatchGesture(GestureDescription.Builder().addStroke(stroke).build(), null, null)
    }

    fun performNamedGlobal(action: String): Boolean = when (action.lowercase()) {
        "back", "kembali" -> performGlobalAction(GLOBAL_ACTION_BACK)
        "home", "beranda" -> performGlobalAction(GLOBAL_ACTION_HOME)
        "recents", "terbaru" -> performGlobalAction(GLOBAL_ACTION_RECENTS)
        "notifications", "notifikasi" -> performGlobalAction(GLOBAL_ACTION_NOTIFICATIONS)
        else -> false
    }

    companion object {
        @Volatile
        var instance: NovaAccessibilityService? = null
    }
}
