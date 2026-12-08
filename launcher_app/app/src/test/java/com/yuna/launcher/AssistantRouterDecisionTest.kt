package com.yuna.launcher

import com.yuna.launcher.assistant.AssistantRouter
import com.yuna.launcher.assistant.CommandRouter
import com.yuna.launcher.assistant.RequestMode
import com.yuna.launcher.assistant.RouteRequest
import com.yuna.launcher.assistant.YunaMemory
import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.domain.model.AssistantSettings
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * AssistantRouter qarorlari: tarmoq bor bo'lsa umumiy savol onlayn AI'ga,
 * tarmoq yo'q bo'lsa halol "javob yo'q" ga ketadi (uydirma javob bermaydi).
 */
class AssistantRouterDecisionTest {

    private fun router(offline: OfflineAssistant): AssistantRouter {
        val chat = FakeChatRepository()
        val settingsRepo = FakeSettingsRepository()
        val memory = YunaMemory(chat, settingsRepo, FakeAppRepository(emptyList()))
        return AssistantRouter(CommandRouter(), offline, memory)
    }

    private val settings = AssistantSettings(
        aiProvider = "groq",
        aiFailoverEnabled = true,
    )

    private fun request(online: Boolean) = RouteRequest(
        text = "Kriptobirja narxi qancha bo'ldi?",
        apps = emptyList(),
        settings = settings,
        history = emptyList(),
        isOnline = online,
        apiKey = "sk-x",
    )

    @Test
    fun `general chat goes to online ai`() = runTest {
        val offline = OfflineAssistant(clock = { 1_700_000_000_000L })
        val decision = router(offline).decide(request(online = true), RequestMode.AUTO)
        assertTrue(
            "Onlayn AI kutilgandi: $decision",
            decision is AssistantRouter.Decision.AskOnline,
        )
    }

    @Test
    fun `no network gives honest no-answer`() = runTest {
        val offline = OfflineAssistant(clock = { 1_700_000_000_000L })
        val decision = router(offline).decide(request(online = false), RequestMode.AUTO)
        assertTrue(decision is AssistantRouter.Decision.NoAnswer)
    }
}
