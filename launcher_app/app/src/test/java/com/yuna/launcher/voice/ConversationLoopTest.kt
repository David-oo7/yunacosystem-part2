package com.yuna.launcher.voice

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * [ConversationLoop] toza JVM testi - qo'lsiz suhbat halqasining
 * to'xtatish/davom ettirish qarorlari. Ekranni ochmasdan turib ham
 * "to'xta" demo halqani yopish, uzun gapni esa noto'g'ri to'xtatmaslik.
 */
class ConversationLoopTest {

    @Test
    fun `short stop phrases are recognized`() {
        assertTrue(ConversationLoop.isStopCommand("to'xta"))
        assertTrue(ConversationLoop.isStopCommand("toxta"))
        assertTrue(ConversationLoop.isStopCommand("to'xtat"))
        assertTrue(ConversationLoop.isStopCommand("TO'XTATING"))
        assertTrue(ConversationLoop.isStopCommand("stop"))
        assertTrue(ConversationLoop.isStopCommand("exit"))
        assertTrue(ConversationLoop.isStopCommand("bekor"))
    }

    @Test
    fun `stop phrase with punctuation and spacing normalized`() {
        assertTrue(ConversationLoop.isStopCommand("  to'xta! "))
        assertTrue(ConversationLoop.isStopCommand("to’xta.")) // curly apostrof
    }

    @Test
    fun `long utterance containing stop word is not a stop command`() {
        // 3 so'zdan uzun - halqani noto'g'ri yopmasligi kerak.
        assertFalse(ConversationLoop.isStopCommand("meni ertaga yettiga to'xtatma eslatmasi qo'y"))
    }

    @Test
    fun `normal question is not a stop command`() {
        assertFalse(ConversationLoop.isStopCommand("bugun ob havo qanday"))
        assertFalse(ConversationLoop.isStopCommand(""))
        assertFalse(ConversationLoop.isStopCommand("   "))
    }

    @Test
    fun `continue when active and heard something meaningful`() {
        assertTrue(ConversationLoop.shouldContinue("bugun ob havo", handsFreeActive = true))
    }

    @Test
    fun `does not continue when nothing heard`() {
        assertFalse(ConversationLoop.shouldContinue(null, handsFreeActive = true))
        assertFalse(ConversationLoop.shouldContinue("", handsFreeActive = true))
        assertFalse(ConversationLoop.shouldContinue("   ", handsFreeActive = true))
    }

    @Test
    fun `does not continue on stop command`() {
        assertFalse(ConversationLoop.shouldContinue("to'xta", handsFreeActive = true))
    }

    @Test
    fun `does not continue when loop inactive`() {
        assertFalse(ConversationLoop.shouldContinue("salom", handsFreeActive = false))
    }
}
