package com.yuna.launcher.hub

import android.content.Context
import android.provider.Settings
import com.yuna.launcher.assistant.HubGateway
import com.yuna.launcher.assistant.HubResult
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * [HubGateway] ning haqiqiy (socket) implementatsiyasi. Blokllovchi TCP IO'ni
 * Dispatchers.IO'ga joylaydi va natijani halol [HubResult] ga aylantiradi.
 */
class SocketHubGateway(private val client: HubClient) : HubGateway {
    override suspend fun pushMemories(
        host: String,
        port: Int,
        token: String,
        userId: String,
        memories: List<Map<String, Any?>>,
        timeoutMs: Int,
    ): HubResult = withContext(Dispatchers.IO) {
        client.pushMemoriesCached(
            host = host,
            port = port,
            token = token,
            userId = userId,
            memories = memories,
            timeoutMs = timeoutMs,
        ).fold(
            onSuccess = { HubResult.Synced(it) },
            onFailure = { HubResult.Failed(it.message ?: it.javaClass.simpleName) },
        )
    }

    companion object {
        /**
         * Barqaror qurilma identifikatori: ANDROID_ID (har qurilmaga xos,
         * reset'dan keyin ham bir xil). Bo'sh bo'lsa fallback.
         */
        fun deviceId(context: Context): String =
            runCatching {
                Settings.Secure.getString(context.contentResolver, Settings.Secure.ANDROID_ID)
            }.getOrNull()?.takeIf { it.isNotBlank() } ?: "yuna-unknown"

        fun create(context: Context): SocketHubGateway {
            val name = runCatching { android.os.Build.MODEL }.getOrNull() ?: "Yuna telefon"
            return SocketHubGateway(HubClient(deviceId(context), name))
        }
    }
}
