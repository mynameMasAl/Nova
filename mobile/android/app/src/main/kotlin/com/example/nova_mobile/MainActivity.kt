package com.example.nova_mobile

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.Settings
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/**
 * Hosts Flutter, provides in-app Android SpeechRecognizer (`nova/voice`),
 * and manages overlay/storage/mic permissions + floating Nova Pill service (`nova/system`).
 */
class MainActivity : FlutterActivity() {
    private var voiceChannel: MethodChannel? = null
    private var systemChannel: MethodChannel? = null
    private var speechRecognizer: SpeechRecognizer? = null
    private var pendingVoiceResult: MethodChannel.Result? = null
    private var cancelled = false
    private var overlayPillPrefEnabled = true

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val messenger = flutterEngine.dartExecutor.binaryMessenger

        voiceChannel = MethodChannel(messenger, "nova/voice").also { ch ->
            ch.setMethodCallHandler { call, result ->
                when (call.method) {
                    "listen" -> startListening(result)
                    "stop" -> {
                        cancelRecognition()
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            }
        }

        systemChannel = MethodChannel(messenger, "nova/system").also { ch ->
            ch.setMethodCallHandler { call, result ->
                when (call.method) {
                    "checkPermissions" -> result.success(permissionSnapshot())
                    "requestOverlayPermission" -> {
                        openOverlaySettings()
                        result.success(hasOverlayPermission())
                    }
                    "openAppInfoSettings" -> {
                        openAppInfoSettings()
                        result.success(true)
                    }
                    "requestStoragePermission" -> {
                        requestStorageAccess()
                        result.success(hasStoragePermission())
                    }
                    "requestMicPermission" -> {
                        requestMicAndNotifAccess()
                        result.success(hasMicPermission())
                    }
                    "launchPhoneApp" -> {
                        val query = call.arguments as? String ?: ""
                        result.success(launchInstalledApp(query))
                    }
                    "setOverlayPillEnabled" -> {
                        val enabled = call.arguments as? Boolean ?: false
                        overlayPillPrefEnabled = enabled
                        if (!enabled) {
                            stopOverlayService()
                        }
                        result.success(enabled)
                    }
                    "showOverlayPillNow" -> {
                        overlayPillPrefEnabled = true
                        startOverlayServiceIfAllowed()
                        result.success(NovaPillOverlayService.isRunning)
                    }
                    "isOverlayPillRunning" -> result.success(NovaPillOverlayService.isRunning)
                    else -> result.notImplemented()
                }
            }
        }

        if (intent?.getBooleanExtra(NovaPillOverlayService.EXTRA_START_VOICE, false) == true) {
            intent?.removeExtra(NovaPillOverlayService.EXTRA_START_VOICE)
            window.decorView.post {
                systemChannel?.invokeMethod("openVoice", null)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (intent.getBooleanExtra(NovaPillOverlayService.EXTRA_START_VOICE, false)) {
            intent.removeExtra(NovaPillOverlayService.EXTRA_START_VOICE)
            systemChannel?.invokeMethod("openVoice", null)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableHighRefreshRate()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) enableHighRefreshRate()
    }

    override fun onResume() {
        super.onResume()
        enableHighRefreshRate()
        // Inside the app, Flutter renders the full interactive Liquid Glass Nova Pill.
        stopOverlayService()
    }

    private fun enableHighRefreshRate() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return
        try {
            val activeDisplay = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                display
            } else {
                @Suppress("DEPRECATION")
                windowManager.defaultDisplay
            } ?: return
            val currentMode = activeDisplay.mode
            val bestMode = activeDisplay.supportedModes
                .filter {
                    it.physicalWidth == currentMode.physicalWidth &&
                        it.physicalHeight == currentMode.physicalHeight
                }
                .maxByOrNull { it.refreshRate }
                ?: activeDisplay.supportedModes.maxByOrNull { it.refreshRate }
                ?: return
            val lp = window.attributes
            if (lp.preferredDisplayModeId != bestMode.modeId ||
                lp.preferredRefreshRate != bestMode.refreshRate
            ) {
                lp.preferredDisplayModeId = bestMode.modeId
                lp.preferredRefreshRate = bestMode.refreshRate
                window.attributes = lp
            }
        } catch (_: Exception) {
        }
    }

    override fun onStop() {
        super.onStop()
        // Outside the app, launch the native floating Nova Pill over other apps.
        if (overlayPillPrefEnabled && hasOverlayPermission()) {
            startOverlayServiceIfAllowed()
        }
    }

    override fun onUserLeaveHint() {
        super.onUserLeaveHint()
        if (overlayPillPrefEnabled && hasOverlayPermission()) startOverlayServiceIfAllowed()
    }

    private fun hasOverlayPermission(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return true
        return Settings.canDrawOverlays(this)
    }

    private fun hasStoragePermission(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            checkSelfPermission(Manifest.permission.READ_MEDIA_IMAGES) == PackageManager.PERMISSION_GRANTED ||
                checkSelfPermission(Manifest.permission.READ_MEDIA_AUDIO) == PackageManager.PERMISSION_GRANTED ||
                checkSelfPermission(Manifest.permission.READ_MEDIA_VIDEO) == PackageManager.PERMISSION_GRANTED
        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            checkSelfPermission(Manifest.permission.READ_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED
        } else {
            true
        }
    }

    private fun hasMicPermission(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return true
        return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
    }

    private fun hasNotificationPermission(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return true
        return checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
    }

    private fun permissionSnapshot(): Map<String, Boolean> = mapOf(
        "overlay" to hasOverlayPermission(),
        "storage" to hasStoragePermission(),
        "mic" to hasMicPermission(),
        "notifications" to hasNotificationPermission(),
    )

    private fun launchInstalledApp(query: String): Boolean {
        val clean = query.trim().lowercase()
        if (clean.isEmpty()) return false
        val pm = packageManager
        val direct = pm.getLaunchIntentForPackage(query.trim())
        if (direct != null) {
            direct.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            startActivity(direct)
            return true
        }
        val mainIntent = Intent(Intent.ACTION_MAIN).apply {
            addCategory(Intent.CATEGORY_LAUNCHER)
        }
        val apps = pm.queryIntentActivities(mainIntent, 0)
        val match = apps.firstOrNull {
            it.loadLabel(pm).toString().trim().lowercase() == clean
        } ?: apps.firstOrNull {
            it.loadLabel(pm).toString().trim().lowercase().contains(clean)
        }
        val pkg = match?.activityInfo?.packageName ?: return false
        val launch = pm.getLaunchIntentForPackage(pkg) ?: return false
        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        startActivity(launch)
        return true
    }

    private fun openOverlaySettings() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return
        if (Settings.canDrawOverlays(this)) return
        try {
            val intent = Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:$packageName"),
            )
            startActivity(intent)
        } catch (_: Exception) {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION))
        }
    }

    private fun openAppInfoSettings() {
        try {
            val intent = Intent(
                Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.parse("package:$packageName"),
            ).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            startActivity(intent)
        } catch (_: Exception) {
            startActivity(Intent(Settings.ACTION_SETTINGS))
        }
    }

    private fun requestStorageAccess() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            requestPermissions(
                arrayOf(
                    Manifest.permission.READ_MEDIA_IMAGES,
                    Manifest.permission.READ_MEDIA_VIDEO,
                    Manifest.permission.READ_MEDIA_AUDIO,
                ),
                STORAGE_PERMISSION_REQUEST,
            )
        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            val perms = mutableListOf(Manifest.permission.READ_EXTERNAL_STORAGE)
            if (Build.VERSION.SDK_INT <= Build.VERSION_CODES.Q) {
                perms.add(Manifest.permission.WRITE_EXTERNAL_STORAGE)
            }
            requestPermissions(perms.toTypedArray(), STORAGE_PERMISSION_REQUEST)
        }
    }

    private fun requestMicAndNotifAccess() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return
        val perms = mutableListOf<String>()
        if (!hasMicPermission()) perms.add(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !hasNotificationPermission()) {
            perms.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        if (perms.isNotEmpty()) {
            requestPermissions(perms.toTypedArray(), GENERAL_PERMISSION_REQUEST)
        }
    }

    private fun startOverlayServiceIfAllowed() {
        if (!hasOverlayPermission() || NovaPillOverlayService.isRunning) return
        val intent = Intent(this, NovaPillOverlayService::class.java)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(intent)
            } else {
                startService(intent)
            }
        } catch (_: Exception) {
        }
    }

    private fun stopOverlayService() {
        try {
            stopService(Intent(this, NovaPillOverlayService::class.java))
        } catch (_: Exception) {
        }
    }

    // ------------------------------------------------------------------ Voice (`nova/voice`)
    private fun startListening(result: MethodChannel.Result) {
        if (pendingVoiceResult != null) {
            result.error("busy", "Mikrofon sedang dipakai.", null)
            return
        }
        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            result.error(
                "unavailable",
                "Layanan pengenalan suara di perangkat belum tersedia.",
                null,
            )
            return
        }
        if (!hasMicPermission()) {
            pendingVoiceResult = result
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), MIC_PERMISSION_REQUEST)
            }
            return
        }
        beginRecognition(result)
    }

    private fun beginRecognition(result: MethodChannel.Result) {
        if (pendingVoiceResult != null) {
            result.error("busy", "Mikrofon sedang dipakai.", null)
            return
        }
        val recognizer = speechRecognizer ?: SpeechRecognizer.createSpeechRecognizer(this).also {
            it.setRecognitionListener(createListener())
            speechRecognizer = it
        }
        pendingVoiceResult = result
        cancelled = false
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, "id-ID")
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "id-ID")
            putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, false)
            putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, false)
            putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, packageName)
        }
        try {
            recognizer.startListening(intent)
        } catch (_: Exception) {
            finishWithError("audio", "Mikrofon gagal dimulai.")
        }
    }

    private fun createListener() = object : RecognitionListener {
        override fun onReadyForSpeech(params: Bundle?) {}
        override fun onBeginningOfSpeech() {}
        override fun onRmsChanged(rmsdB: Float) {
            val level = ((rmsdB + 2f) / 12f).coerceIn(0f, 1f).toDouble()
            voiceChannel?.invokeMethod("rms", level)
        }

        override fun onBufferReceived(buffer: ByteArray?) {}
        override fun onEndOfSpeech() {}
        override fun onEvent(eventType: Int, params: Bundle?) {}
        override fun onPartialResults(partialResults: Bundle?) {}

        override fun onResults(results: Bundle?) {
            val texts = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
            finishWithSuccess(texts?.firstOrNull())
        }

        override fun onError(error: Int) {
            if (pendingVoiceResult == null) return
            if (cancelled) {
                finishWithSuccess(null)
                return
            }
            when (error) {
                SpeechRecognizer.ERROR_NO_MATCH,
                SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> finishWithSuccess(null)
                SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS ->
                    finishWithError("permission", "Izin mikrofon belum diberikan.")
                SpeechRecognizer.ERROR_NETWORK,
                SpeechRecognizer.ERROR_NETWORK_TIMEOUT ->
                    finishWithError("network", "Pengenalan suara membutuhkan koneksi internet.")
                SpeechRecognizer.ERROR_AUDIO ->
                    finishWithError("audio", "Mikrofon tidak dapat diakses.")
                SpeechRecognizer.ERROR_RECOGNIZER_BUSY ->
                    finishWithError("busy", "Pengenal suara sedang sibuk.")
                else -> finishWithError("recognizer", "Pengenalan suara gagal (kode $error).")
            }
        }
    }

    private fun finishWithSuccess(text: String?) {
        val result = pendingVoiceResult ?: return
        pendingVoiceResult = null
        cancelled = false
        voiceChannel?.invokeMethod("rms", 0.0)
        result.success(text)
    }

    private fun finishWithError(code: String, message: String) {
        val result = pendingVoiceResult ?: return
        pendingVoiceResult = null
        cancelled = false
        voiceChannel?.invokeMethod("rms", 0.0)
        result.error(code, message, null)
    }

    private fun cancelRecognition() {
        val result = pendingVoiceResult
        pendingVoiceResult = null
        cancelled = false
        try {
            speechRecognizer?.cancel()
        } catch (_: Exception) {
        }
        voiceChannel?.invokeMethod("rms", 0.0)
        result?.success(null)
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray,
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == MIC_PERMISSION_REQUEST) {
            val result = pendingVoiceResult ?: return
            pendingVoiceResult = null
            val granted = grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED
            if (granted) {
                beginRecognition(result)
            } else {
                result.error("permission", "Izin mikrofon ditolak.", null)
            }
            return
        }
        systemChannel?.invokeMethod("permissionsChanged", permissionSnapshot())
    }

    override fun onDestroy() {
        pendingVoiceResult?.success(null)
        pendingVoiceResult = null
        speechRecognizer?.destroy()
        speechRecognizer = null
        voiceChannel?.setMethodCallHandler(null)
        voiceChannel = null
        systemChannel?.setMethodCallHandler(null)
        systemChannel = null
        super.onDestroy()
    }

    companion object {
        private const val MIC_PERMISSION_REQUEST = 4102
        private const val STORAGE_PERMISSION_REQUEST = 4103
        private const val GENERAL_PERMISSION_REQUEST = 4104
    }
}
